"""T2, real public documents: run the switchgear reader once on 10 publicly posted PDFs and score it against the
hand-transcribed truth in data/real_public/t2_switchgear/manifest.json (committed before this script first ran).

    .venv/Scripts/python scripts/run_real_t2.py [--out PATH]

Each PDF is downloaded from its URL into uploads/real_t2/ (git-ignored; the PDFs are not redistributed) and used only
if its SHA-256 matches the manifest. No language model is used: the switchgear reader is rule-based.
Scores, with Wilson 95 % intervals:
- field accuracy: a field is right when the reader gives the stated value, or leaves it empty when the document
  states no single value (options, placeholders, ranges);
- false extractions: a value where the document states none, or a different value;
- citation validity: every extracted value's quote is found again on the cited page and contains the number.
Writes docs/REAL_T2_RESULTS.json and docs/REAL_T2.md; refuses to overwrite the recorded run (use --out for another).
OWNER: Udityt0989.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from equiva.agents import docs  # noqa: E402
from equiva.engineering.equipment import switchgear_reader as rd  # noqa: E402

MANIFEST = ROOT / "data" / "real_public" / "t2_switchgear" / "manifest.json"
CACHE = ROOT / "uploads" / "real_t2"
OUT_JSON = ROOT / "docs" / "REAL_T2_RESULTS.json"
OUT_MD = ROOT / "docs" / "REAL_T2.md"
Z = 1.959963984540054
UNITS = {"nominal_voltage_v": "V", "voltage_to_ground_v": "V", "rated_voltage_v": "V", "frequency_hz": "Hz",
         "required_bus_a": "A", "bus_rating_a": "A", "main_breaker_a": "A", "required_sccr_ka": "kA",
         "short_circuit_rating_ka": "kA", "main_interrupting_ka": "kA", "feeder_interrupting_ka": "kA",
         "width_mm": "mm", "depth_mm": "mm", "weight_kg": "kg", "pull_section_width_mm": "mm",
         "pull_section_weight_kg": "kg"}
EV_KEY = {"required_bus_a": "bus_rating_a", "required_sccr_ka": "short_circuit_rating_ka",
          "enclosure_required": "enclosure"}


def wilson(k: int, n: int) -> list:
    if n == 0:
        return [None, None]
    p = k / n
    d = 1 + Z * Z / n
    c = (p + Z * Z / (2 * n)) / d
    h = Z * ((p * (1 - p) / n + Z * Z / (4 * n * n)) ** 0.5) / d
    return [round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)]


def fetch(doc: dict) -> Path:
    p = CACHE / f"{doc['id']}.pdf"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(doc["url"], headers={"User-Agent": "Mozilla/5.0 (equiva-real-t2)"})
        with urllib.request.urlopen(req, timeout=120) as r:
            p.write_bytes(r.read())
    h = hashlib.sha256(p.read_bytes()).hexdigest()
    if h != doc["sha256"]:
        raise ValueError(f"{doc['id']}: SHA-256 {h[:16]}... does not match the manifest; the document changed")
    return p


def norm(v):
    if isinstance(v, str):
        return v.upper().replace(" ", "").replace("NEMA", "").replace("TYPE", "")
    return v


def same(a, b) -> bool:
    if a is None or b is None:
        return a is b
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= 0.005 * max(abs(a), abs(b), 1e-9)
    return norm(a) == norm(b)


def read(doc: dict, path: Path) -> tuple[dict, dict, list[str]]:
    """-> (extracted values, evidence per field, warnings). Only fields with a recorded quote count as extracted."""
    if doc["kind"] == "spec":
        values, reqs, warnings = rd.read_spec(str(path))
        _, evidence, _ = rd._scan(str(path), rd._SYSTEM + rd._SPEC_ONLY, "document", path.name, rd._provenance(str(path)))
        ev = {k: evidence[EV_KEY.get(k, k)] for k in values if EV_KEY.get(k, k) in evidence}
        return {k: v for k, v in values.items() if k in ev}, ev, warnings
    cfg, warnings = rd.read_datasheet(str(path))
    ev = {k: e for k, e in (cfg.field_evidence or {}).items() if k != "pull_section"}
    return {k: getattr(cfg, k, None) for k in ev}, ev, warnings


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT_JSON))
    a = ap.parse_args()
    out = Path(a.out)
    if out.resolve() == OUT_JSON.resolve() and out.exists():
        sys.exit(f"{out} exists: the first run is recorded once. Use --out for a labelled re-run.")
    man = json.loads(MANIFEST.read_text(encoding="utf-8"))
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    rows, cites, per_doc = [], [], []
    for doc in man["documents"]:
        path = fetch(doc)
        fields = man["spec_fields"] if doc["kind"] == "spec" else man["datasheet_fields"]
        values, ev, warnings = read(doc, path)
        pages = docs.page_texts(str(path))
        drows = []
        for f in fields:
            if f in doc.get("ambiguous", []):
                drows.append({"doc": doc["id"], "field": f, "outcome": "not_scored_ambiguous", "truth": None,
                              "read": values.get(f)})
                continue
            t, r = doc["truth"].get(f), values.get(f)
            outcome = ("correct_value" if t is not None and same(t, r) else
                       "correct_blank" if t is None and r is None else
                       "missed" if r is None else
                       "false_extraction" if t is None else "wrong_value")
            drows.append({"doc": doc["id"], "field": f, "outcome": outcome, "truth": t, "read": r,
                          "quote": ev[f].excerpt if f in ev else None, "page": ev[f].page if f in ev else None})
        for f, e in ev.items():
            on_page, found = docs.excerpt_on_page(e.excerpt, pages, e.page)
            v = values.get(f)
            num_ok = docs.value_in_quote(v, UNITS.get(f), e.excerpt) if isinstance(v, (int, float)) \
                and not isinstance(v, bool) else True
            cites.append({"doc": doc["id"], "field": f, "page": e.page, "quote": e.excerpt, "on_cited_page":
                          bool(on_page and found == e.page), "value_in_quote": num_ok})
        is_swgr = rd.looks_like_switchgear(str(path)) if doc["kind"] == "spec" else None
        per_doc.append({"id": doc["id"], "kind": doc["kind"], "publisher": doc["publisher"], "url": doc["url"],
                        "looks_like_switchgear": is_swgr, "warnings": warnings,
                        "outcomes": {o: sum(1 for x in drows if x["outcome"] == o) for o in
                                     ("correct_value", "correct_blank", "missed", "wrong_value", "false_extraction",
                                      "not_scored_ambiguous")}})
        rows += drows
        print(doc["id"], per_doc[-1]["outcomes"], "warnings", len(warnings), flush=True)
    scored = [x for x in rows if x["outcome"] != "not_scored_ambiguous"]
    right = [x for x in scored if x["outcome"] in ("correct_value", "correct_blank")]
    stated = [x for x in scored if x["truth"] is not None]
    unstated = [x for x in scored if x["truth"] is None]
    extracted = [x for x in scored if x["read"] is not None]
    bad_extr = [x for x in extracted if x["outcome"] in ("false_extraction", "wrong_value")]
    cite_ok = [c for c in cites if c["on_cited_page"] and c["value_in_quote"]]
    specs = [d for d in per_doc if d["kind"] == "spec"]

    def m(k, n):
        return {"k": k, "n": n, "rate": None if n == 0 else round(k / n, 4), "wilson95": wilson(k, n)}

    summary = {"field_accuracy": m(len(right), len(scored)),
               "stated_values_found": m(sum(1 for x in stated if x["outcome"] == "correct_value"), len(stated)),
               "blank_kept_blank": m(sum(1 for x in unstated if x["outcome"] == "correct_blank"), len(unstated)),
               "extracted_values_wrong": m(len(bad_extr), len(extracted)),
               "citation_validity": m(len(cite_ok), len(cites)),
               "specs_recognised_as_switchgear": m(sum(1 for d in specs if d["looks_like_switchgear"]), len(specs)),
               "not_scored_ambiguous": sum(1 for x in rows if x["outcome"] == "not_scored_ambiguous")}
    rec = {"commit": commit, "run": dt.datetime.now().isoformat(timespec="seconds"), "model_calls": 0,
           "manifest": str(MANIFEST.relative_to(ROOT)), "summary": summary, "documents": per_doc,
           "fields": rows, "citations": cites}
    out.write_text(json.dumps(rec, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    if out.resolve() == OUT_JSON.resolve():
        write_md(rec)


def _pct(x: dict) -> str:
    if not x["n"]:
        return "n/a"
    lo, hi = x["wilson95"]
    return f"{x['k']}/{x['n']} ({x['rate']:.0%}; 95 % CI {lo:.0%}–{hi:.0%})"


def write_md(rec: dict) -> None:
    s = rec["summary"]
    lines = [
        "# T2 real public documents: switchgear reader on 10 published PDFs (first run, unedited)", "",
        f"Run {rec['run']} IST on commit `{rec['commit']}` by `scripts/run_real_t2.py`. No language model "
        "(the switchgear reader is rule-based). Truth: `data/real_public/t2_switchgear/manifest.json`, transcribed by "
        "hand and committed (9bba1ef) before the reader ran on any of these documents. The same agent wrote the "
        "reader and the truth. The PDFs are not in the repository; the script downloads each from its URL and checks "
        "its SHA-256.", "",
        "**What these documents are.** Eight are owner or agency master specifications for switchboards and two are "
        "manufacturer product sheets. Master specs mostly leave ratings to the drawings or offer bracketed options, "
        "and product sheets give ranges. So most fields have no single stated value, and the right answer is to "
        "leave them empty (UNKNOWN). This set mainly tests whether the reader invents values; only 7 fields state "
        "one value.", "",
        "| Measure | Result |", "|---|---|",
        f"| Field accuracy (stated value found, or empty kept empty) | {_pct(s['field_accuracy'])} |",
        f"| Stated values found | {_pct(s['stated_values_found'])} |",
        f"| Fields with no single value left empty | {_pct(s['blank_kept_blank'])} |",
        f"| Extracted values that are wrong (invented or different) | {_pct(s['extracted_values_wrong'])} |",
        f"| Citation validity (quote on the cited page and contains the value) | {_pct(s['citation_validity'])} |",
        f"| Specs recognised as switchgear | {_pct(s['specs_recognised_as_switchgear'])} |",
        f"| Fields not scored (ambiguous in the document) | {s['not_scored_ambiguous']} |", "",
        "## Every miss", "", "| Document | Field | Outcome | Truth | Read | Quote (page) |", "|---|---|---|---|---|---|"]
    misses = [x for x in rec["fields"] if x["outcome"] in ("missed", "wrong_value", "false_extraction")]
    for x in misses:
        q = (x.get("quote") or "").replace("|", "/")
        lines.append(f"| {x['doc']} | {x['field']} | {x['outcome']} | {x['truth']} | {x['read']} | "
                     f"{q[:90]}{' (p' + str(x['page']) + ')' if x.get('page') else ''} |")
    if not misses:
        lines.append("| (none) | | | | | |")
    lines += ["", "## Per document", "", "| Document | Publisher | Right | Missed | Wrong / invented | Warnings |",
              "|---|---|---|---|---|---|"]
    for d in rec["documents"]:
        o = d["outcomes"]
        lines.append(f"| [{d['id']}]({d['url']}) ({d['kind']}) | {d['publisher']} | "
                     f"{o['correct_value'] + o['correct_blank']} | {o['missed']} | "
                     f"{o['wrong_value'] + o['false_extraction']} | {len(d['warnings'])} |")
    lines += ["", "Each field outcome, quote and page is in `docs/REAL_T2_RESULTS.json`. Misses are published as "
              "misses and are not fixed under this run's name.", ""]
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
