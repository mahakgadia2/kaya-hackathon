"""Which model does each language agent use, how many tokens does it spend, and how long does it take? Measured.

Runs the synthetic demo (spec §15) headless through the REST API, the same way the 21-step integration test does,
but WITHOUT force_fixture, so every language agent tries its model: spec extraction, nameplate reading, submittal
review, supplier-reply parsing and clarification wording. Every call to equiva.llm.generate_json is recorded (it is
wrapped here; no agent code is changed).

Two modes:
  replay (default)  no API calls. GEMINI_API_KEY is blanked; calls are served from the committed .llm_cache/ for the
                    chosen model. Token counts are the ones measured when each entry was recorded live. Latency is not
                    in the cache, so it is reported as "not measured". A cache miss is shown as such (the agent then
                    falls back to its rule / fixture path, as in the app).
  --live            real calls with the key in .env, cache bypassed (a temporary cache directory), so latency and tokens
                    are measured now. Each call uses one request of the free tier's per-model daily quota; the replay
                    mode prints how many calls one pass costs.

    python scripts/agent_profile.py [--model gemini-2.5-flash] [--live] [--reps 1] [--out docs/AGENT_PROFILE.md]

All inputs are SYNTHETIC demo documents. Numbers are what this run measured; nothing is estimated.
"""
from __future__ import annotations

import argparse
import datetime as dt
import platform
import statistics
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from equiva import config, db, llm  # noqa: E402

CALLS: list[dict] = []


def _wrap() -> None:
    real = llm.generate_json

    def recorded(prompt, schema, *a, agent="llm", tool="generate_json", **kw):
        t0 = time.perf_counter()
        row = {"agent": agent, "tool": tool, "model": config.GEMINI_MODEL}
        try:
            obj, meta = real(prompt, schema, *a, agent=agent, tool=tool, **kw)
        except llm.LLMUnavailable as e:
            msg = str(e)
            row.update(outcome="cache miss" if "not configured" in msg else
                       ("quota (429)" if "429" in msg or "RESOURCE_EXHAUSTED" in msg else "error"),
                       wall_ms=round((time.perf_counter() - t0) * 1000, 1), detail=msg[:160])
            CALLS.append(row)
            raise
        row.update(outcome="cached" if meta.cached else "live", model=meta.model, latency_ms=meta.latency_ms,
                   wall_ms=round((time.perf_counter() - t0) * 1000, 1),
                   input_tokens=meta.input_tokens, output_tokens=meta.output_tokens)
        CALLS.append(row)
        return obj, meta

    llm.generate_json = recorded


def _h(role: str) -> dict:
    return {"X-Demo-Role": role, "X-Demo-User": f"profile-{role.lower()}"}


def run_demo() -> None:
    """The §15 walk up to the supplier motor change: every step that involves a language agent."""
    from fastapi.testclient import TestClient
    from equiva.api.main import app
    db.set_engine(db.get_engine("sqlite://"))
    cl = TestClient(app)
    b = cl.post("/api/demo/reset").json()
    cid = b["case_id"]
    C = f"{cid}_cfg_C"
    cl.post(f"/api/cases/{cid}/extract", json={"document_id": b["spec_document_id"]})
    if b.get("nameplate_document_id"):
        cl.post(f"/api/cases/{cid}/nameplate", json={"document_id": b["nameplate_document_id"]})
    cl.post(f"/api/cases/{cid}/discover")
    cl.post(f"/api/cases/{cid}/submittals")
    cl.post(f"/api/cases/{cid}/verify")
    for rid in cl.post(f"/api/cases/{cid}/rfqs/draft").json()["rfq_ids"]:
        cl.post(f"/api/rfqs/{rid}/approve-send", headers=_h("PROCUREMENT"))
    cl.post(f"/api/cases/{cid}/sim/advance", json={"days": 2})
    cl.post(f"/api/cases/{cid}/candidates/{C}/modification/apply", json={}, headers=_h("ENGINEER"))
    clr = cl.post(f"/api/cases/{cid}/candidates/{C}/clarification", headers=_h("ENGINEER")).json()
    if clr.get("rfq_id"):
        cl.post(f"/api/rfqs/{clr['rfq_id']}/approve-send", headers=_h("ENGINEER"))
        cl.post(f"/api/cases/{cid}/sim/advance", json={"days": 1})


def _fmt(xs: list, unit: str = "") -> str:
    xs = [x for x in xs if x is not None]
    if not xs:
        return "not measured"
    if len(xs) == 1:
        return f"{xs[0]:,.0f}{unit}"
    return f"{statistics.fmean(xs):,.0f}{unit} (min {min(xs):,.0f}, max {max(xs):,.0f})"


def report(mode: str, model: str, reps: int, wall: float) -> str:
    groups = defaultdict(list)
    for c in CALLS:
        groups[(c["agent"], c["tool"])].append(c)
    L = [f"## Agent profile — {mode}, `{model}`\n",
         f"- Command: `python scripts/agent_profile.py --model {model}{' --live' if mode == 'live' else ''}"
         f"{f' --reps {reps}' if reps > 1 else ''}`",
         f"- Run: {dt.datetime.now().strftime('%Y-%m-%d %H:%M')} local, Python {platform.python_version()}; "
         f"{reps} pass(es) of the SYNTHETIC §15 demo; {len(CALLS)} model calls; wall time {wall:.1f} s\n",
         "| Agent | Tool | Calls | Outcome | Model | Input tokens | Output tokens (incl. thinking) | Latency |",
         "|---|---|---|---|---|---|---|---|"]
    for (agent, tool), cs in sorted(groups.items()):
        outcomes = ", ".join(f"{n}× {o}" for o, n in sorted(_count(c["outcome"] for c in cs).items()))
        models = ", ".join(sorted({str(c.get("model")) for c in cs}))
        lat = [c.get("latency_ms") for c in cs if c["outcome"] == "live"]
        L.append(f"| {agent} | {tool} | {len(cs)} | {outcomes} | {models} | "
                 f"{_fmt([c.get('input_tokens') for c in cs])} | {_fmt([c.get('output_tokens') for c in cs])} | "
                 f"{_fmt(lat, ' ms') if lat else 'not measured (no live call)'} |")
    tin = sum(c.get("input_tokens") or 0 for c in CALLS)
    tout = sum(c.get("output_tokens") or 0 for c in CALLS)
    L.append(f"\nTotal over the run: {tin:,} input + {tout:,} output tokens recorded"
             f" ({sum(1 for c in CALLS if c.get('input_tokens') is not None)} calls with token counts).")
    errs = [c for c in CALLS if c["outcome"] not in ("live", "cached")]
    if errs:
        L.append("\nCalls that did not reach a model answer (the agent fell back to its rule / fixture path):\n")
        L += [f"- {c['agent']}/{c['tool']}: {c['outcome']} — {c.get('detail', '')}" for c in errs]
    return "\n".join(L) + "\n\n"


def _count(it) -> dict:
    d: dict = defaultdict(int)
    for x in it:
        d[x] += 1
    return d


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--model", default=None, help="Gemini model name (default: GEMINI_MODEL from .env)")
    ap.add_argument("--live", action="store_true", help="make real calls (uses free-tier quota)")
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--out", default=None, help="append the section to this markdown file")
    a = ap.parse_args()
    if a.model:
        config.GEMINI_MODEL = a.model
    model = config.GEMINI_MODEL
    if a.live:
        if not config.GEMINI_API_KEY:
            sys.exit("--live needs GEMINI_API_KEY in .env")
        llm.CACHE_DIR = Path(tempfile.mkdtemp(prefix="equiva_profile_"))   # bypass and never pollute .llm_cache/
    else:
        config.GEMINI_API_KEY = ""                                       # replay only: no network at all
    _wrap()
    t = time.perf_counter()
    for _ in range(a.reps):
        run_demo()
    text = report("live" if a.live else "replay", model, a.reps, time.perf_counter() - t)
    print(text)
    if a.out:
        p = ROOT / a.out if not Path(a.out).is_absolute() else Path(a.out)
        p.write_text((p.read_text(encoding="utf-8") if p.exists() else "") + text, encoding="utf-8")


if __name__ == "__main__":
    main()
