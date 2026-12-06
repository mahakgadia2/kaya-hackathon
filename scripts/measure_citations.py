"""Count how many quoted excerpts Equiva verified against the cited page (spec and datasheet evidence).

    .venv\\Scripts\\python scripts\\measure_citations.py            # prints the table and writes docs/CITATIONS.md

Never calls a live model: the key is blanked before anything is imported. Language steps either replay the
recorded model outputs in .llm_cache/ (selected by model name) or fall back to the rule-based FIXTURE reader.
A quote counts as verified when equiva.agents.docs.excerpt_on_page finds it in the document's own text: long quotes
anywhere in the document (whitespace-normalised), short ones (under 6 characters) only on the cited page and only
as a whole match.
"""
import os
import sys
from pathlib import Path

os.environ["GEMINI_API_KEY"] = ""                       # never a live call
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from equiva import config  # noqa: E402

config.GEMINI_API_KEY = ""
from equiva.schemas import Requirement, VerificationStatus  # noqa: E402
from equiva.agents import submittal_review  # noqa: E402
from equiva.services import product_svc  # noqa: E402

DEMO = ("data/demo/spec_alpha.pdf", [f"data/demo/datasheets/{n}.pdf" for n in
                                     ("DMA-ES100-250", "BRV-CW100", "CHL-HS100-260", "CHL-HS100-260_GA_rev2")])
BLIND = ("data/blind/beta/spec_beta.pdf", [f"data/blind/beta/P{i}_datasheet.pdf" for i in range(1, 5)])
RUNS = [  # (label, documents, model whose recorded outputs replay; "" = rule-based reader only)
    ("Demo case (spec + 4 datasheets), rule-based reader, no model", DEMO, ""),
    ("Demo case, recorded gemini-2.5-flash outputs (the demo recording the hosted demo replays)", DEMO, "gemini-2.5-flash"),
    ("Blind hold-out (spec + 4 datasheets, never seen while building), recorded gemini-3.8-flash run", BLIND, "gemini-3.8-flash"),
]
OK = (VerificationStatus.CROSS_CHECKED, VerificationStatus.HUMAN_VERIFIED)


def run(docs_, model):
    config.GEMINI_MODEL = model
    spec, sheets = docs_
    r = product_svc.extract_requirements(spec)
    reqs = [Requirement.model_validate(x) for x in r.result["requirements"]]
    quotes = [("spec", e) for e in r.evidence if e.excerpt]
    modes = {r.result["extraction_mode"]}
    refused = [w for w in r.missing_information if "not in its own quote" in w]
    for s in sheets:
        rr = product_svc.review_submittal(reqs, s)
        quotes += [("datasheet", e) for e in rr.evidence if e.excerpt]
        modes.add(rr.result["extraction_mode"])
        refused += [f"{Path(s).name}: {w}" for w in submittal_review.review(reqs, [s])["warnings"]
                    if "not in its own quote" in w]
    by = {k: (sum(e.verification_status in OK for kk, e in quotes if kk == k), sum(kk == k for kk, _ in quotes))
          for k in ("spec", "datasheet")}
    bad = [f"{Path(e.file_or_url).name} p{e.page}: {e.excerpt[:70]!r}" for _, e in quotes if e.verification_status not in OK]
    return by, sorted(modes), bad, refused


def main() -> None:
    lines = ["# Citation verification", "",
             "Produced by `scripts/measure_citations.py` (no live model: recorded outputs or the rule-based reader).",
             "Every requirement and datasheet value carries a verbatim excerpt and a page. A quote is **verified** when",
             "it is found in the document's own text (long quotes anywhere after whitespace normalisation; quotes under",
             "6 characters, such as `460 V`, only on the cited page and only as a whole match). An unverified quote",
             "stays labelled UNVERIFIED and lowers the evidence-quality confidence score; it is never shown as checked.", "",
             "| Run | Extraction mode | Spec quotes verified | Datasheet quotes verified | Numbers refused: not in their own quote |",
             "|---|---|---|---|---|"]
    notes, refusals = [], []
    for label, d, model in RUNS:
        by, modes, bad, refused = run(d, model)
        s, ds = by["spec"], by["datasheet"]
        lines.append(f"| {label} | {', '.join(modes)} | {s[0]} of {s[1]} | {ds[0]} of {ds[1]} | {len(refused)} |")
        refusals += [f"- {label}: {w}" for w in refused]
        print(f"{label}: modes {modes}; spec {s[0]}/{s[1]}; datasheet {ds[0]}/{ds[1]}")
        notes += [f"- {label}: {b}" for b in bad]
    lines += ["", "Quotes not verified:" if notes else "Every quote was verified."] + notes
    lines += ["", "**Value-in-quote check (added 6 Dec 2026, after Track 03 entries ProcuraCast and TDSI showed it).** A",
              "number extracted from a quote must appear in that quote, as written or as the same quantity in another",
              "unit (\"16 bar\" supports 1600 kPa, within 0.5 %). A datasheet number that fails is labelled UNVERIFIED",
              "and not used, so the configuration keeps its catalogue value; a spec requirement that fails is labelled",
              "UNVERIFIED and kept, with a warning, because dropping it could hide a check.",
              "Datasheet numbers outside the compliance lines (such as casing pressure) are not in the quote counts above."]
    lines += ["", "Numbers refused:" if refusals else "No number was refused."] + refusals
    if refusals:
        lines += ["", "\"1600 bar\" means the model returned 1600 with the unit bar for a page that says 16 bar. Before the",
                  "check, that entered the pump configuration as 160,000 kPa; the casing-pressure check still passed,",
                  "but showed the wrong limit. Now the configuration keeps the catalogue's 1600 kPa."]
    lines += ["", "**Disclosure.** The short-quote rule was added on 6 Dec 2026, after inspecting this blind run: before",
              "it, 36 of 48 blind datasheet quotes verified. The 12 others were `460 V`, `60 Hz` and `3 ph` (on each",
              "page as \"Motor: 20 hp, TEFC, 460 V, 60 Hz, 3 ph\"), refused only for being under 6 characters. So the",
              "blind datasheet row is no longer a hold-out measurement of the verifier. The verdicts in",
              "docs/BLIND_RESULTS.md are unchanged: verification status labels evidence; it does not decide a check."]
    lines += ["", "A planted fabricated quote (\"Design flow: 250 m3/h at 60 m\") is rejected:",
              "`tests/product/test_product.py::test_fabricated_citation_is_detected`. So is a real quote with one",
              "number changed (\"65 kA\" made \"100 kA\"), even past its first 40 characters, where the verifier",
              "tolerates a trimmed or reworded tail only if every number still matches in order. Short-quote and",
              "changed-number rules: `tests/engineering/test_citation_short_quotes.py`.", ""]
    (ROOT / "docs" / "CITATIONS.md").write_text("\n".join(lines), encoding="utf-8")
    print("wrote docs/CITATIONS.md")


if __name__ == "__main__":
    main()
