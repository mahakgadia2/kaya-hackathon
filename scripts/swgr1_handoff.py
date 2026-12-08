"""SWGR-1 hand-off walk (T7): a scripted procurement-agent stand-in calls Equiva's MCP tools for a late low-voltage
switchboard and takes one candidate through every governance gate.

- The stand-in is a fixed script, not Amber and not a language model. It only calls tools and passes their outputs on.
- Humans are demo roles (engineer, manager, procurement); the role labels are not authentication.
- All inputs are synthetic and labelled (data/demo/swgr1/). Nothing is ordered: the walk ends at the release check.

    python scripts/swgr1_handoff.py            # over MCP stdio; writes docs/SWGR1_HANDOFF.md and .json
    python scripts/swgr1_handoff.py --direct   # same walk, calling the service functions in-process

The transcript is deterministic: timings are left out and the forecast uses a fixed seed.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

D = "data/demo/swgr1/"
SPEC = D + "SWGR1_spec_section_26_24_13.pdf"
PROJECT = D + "swgr1_project_data.json"
SHEETS = {"A": D + "SWGR1_A_DEMO-MFR-ALPHA.pdf", "B": D + "SWGR1_B_DEMO-MFR-BRAVO.pdf",
          "C": D + "SWGR1_C_DEMO-MFR-CHARLIE.pdf"}
INPUTS = D + "swgr1_handoff_inputs.json"
STANDIN = "procurement agent stand-in (scripted, not Amber)"
Call = Callable[[str, dict], dict]


def _short(r: dict) -> str:
    f = next((x for x in r.get("findings") or [] if x.get("business_message")), None)
    return (f or {}).get("business_message") or (r.get("findings") or [{}])[0].get("message", "") if r.get(
        "findings") else ""


class Walk:
    def __init__(self, call: Call):
        self.call, self.steps = call, []

    def __call__(self, actor: str, tool: str, args: dict, why: str, show: Callable[[dict], Any]) -> dict:
        r = self.call(tool, args)
        self.steps.append({"n": len(self.steps) + 1, "actor": actor, "tool": tool, "why": why,
                           "args": {k: v for k, v in args.items() if k not in ("snapshot", "configuration", "system",
                                                                                  "activities", "quote")},
                           "status": r.get("status"), "outcome": show(r)})
        return r


def _approval(case_id: str, kind: str, role: str, actor: str, cand: str, rev: int, **kw) -> dict:
    return {"case_id": case_id, "kind": kind, "decision": kw.pop("decision", "APPROVED"), "actor": actor, "role": role,
            "candidate_id": cand, "configuration_revision": rev, "requirements_revision": 1, **kw}


def run_walk(call: Call) -> list[dict]:
    x = json.loads((ROOT / INPUTS).read_text(encoding="utf-8"))
    case, target = x["case_id"], x["target_day"]
    w = Walk(call)

    w(STANDIN, "list_equipment_classes", {}, "Which equipment can Equiva verify?",
      lambda r: [c["id"] for c in (r["result"]["classes"] if isinstance(r["result"], dict) else r["result"])])

    screened = {}
    for k, sheet in SHEETS.items():
        r = w(STANDIN, "screen_substitution", {"spec_path": SPEC, "datasheet_path": sheet, "project_data_path": PROJECT},
              f"One-call screen of candidate {k} against the specified board and the real system",
              lambda r: {"verdict": r["result"]["verdict"],
                         "summary": r["result"]["plain_summary"].split(" Engineering screening")[0][:400]})
        screened[k] = r["result"]
    cfg = {k: screened[k]["configuration"] for k in SHEETS}
    system = screened["C"]["system_model"]

    w(STANDIN, "verify_switchgear", {"configuration": cfg["C"], "system": system,
                                     "repair_id": "top_entry_pull_section"},
      "C fails only on cable entry; verify it with the maker's top-entry pull section, checked against the room",
      lambda r: {"classification": r["result"]["classification"],
                 "not_passing": sorted(c["requirement_key"] + (f"@{c['scenario']}" if c.get("scenario") else "")
                                       + f" {c['status']}" for c in r["result"]["checks"] if c["status"] != "PASS")})
    eng_c = screened["C"]["repair"]["engineering_result"]

    for k in SHEETS:
        s = x["suppliers"][k]
        w(STANDIN, "prequalify_vendor", {"vendor_name": s["vendor_name"], "records_path": s["records_path"],
                                         "as_of": "2026-12-08"},
          f"Pre-qualify the supplier offering {k} from its cited dossier",
          lambda r: {"overall": r["result"]["overall"],
                     "checks": {c["check"]: c["status"] for c in r["result"]["checks"]}})

    w(STANDIN, "leadtime_prior", {"category": "lv_switchgear", "target_weeks": target / 7},
      "What does the market say about switchboard lead times?",
      lambda r: {k: r["result"].get(k) for k in ("p10_weeks", "p50_weeks", "p90_weeks")} | {
          "source": (r.get("evidence") or [{}])[0].get("file_or_url")})

    quotes, mod = {}, None
    p = x["pull_section"]
    for k in ("A", "B", "C"):
        q = {"quote_id": f"quo_swgr1_{k}", "revision": 1, "rfq_id": "rfq_swgr1", "vendor_id": f"ven_swgr1_{k}",
             "candidate_id": cfg[k]["id"], "configuration_code": cfg[k]["configuration_code"],
             "availability": "BUILD_TO_ORDER", "tax_basis": "exclusive of GST 18%", **x["quotes"][k]}
        quotes[k] = q
    mod = {"id": p["type_id"], "candidate_id": cfg["C"]["id"], "type_id": p["type_id"], "revision": 1,
           "cost_inr": p["cost_inr"], "extra_days": p["extra_days"], "required_approvals": ["ENGINEER"],
           "provenance": "SYNTHETIC_DEMO"}

    ranked_in = []
    for k in ("A", "C"):
        q = quotes[k]
        c = w(STANDIN, "calculate_installed_cost",
              {"quote": q, "modification": mod if k == "C" else None,
               "installation_and_commissioning_inr": x["installation_and_commissioning_inr"],
               "plugs_path": D + "swgr1_scope_plugs.json"},
              f"Installed cost of {k} (quote + freight + installation{' + pull section' if k == 'C' else ''})",
              lambda r: {"installed_total_inr": r["result"].get("installed_total_inr")})
        mid = (q["lead_time_days_min"] + q["lead_time_days_max"]) / 2
        acts = [{"id": "delivery", "name": "Delivery to site", "duration_days": mid,
                 "duration_min": q["lead_time_days_min"], "duration_max": q["lead_time_days_max"]}]
        prev = ["delivery"]
        if k == "C":
            acts.append({"id": "pull_section", "name": "Fit top-entry pull section", "predecessors": ["delivery"],
                         "duration_days": (p["install_days_min"] + p["install_days_max"]) / 2,
                         "duration_min": p["install_days_min"], "duration_max": p["install_days_max"]})
            prev = ["pull_section"]
        a = x["activities"]
        acts += [{"id": "install", "name": a["install"]["name"], "predecessors": prev,
                  "duration_days": (a["install"]["min"] + a["install"]["max"]) / 2,
                  "duration_min": a["install"]["min"], "duration_max": a["install"]["max"]},
                 {"id": "test", "name": a["test"]["name"], "predecessors": ["install"],
                  "duration_days": (a["test"]["min"] + a["test"]["max"]) / 2,
                  "duration_min": a["test"]["min"], "duration_max": a["test"]["max"]}]
        f = w(STANDIN, "forecast_readiness", {"candidate_id": q["candidate_id"], "activities": acts, "quote": q,
                                              "target_day": target, "equipment_category": "lv_switchgear"},
              f"When could {k} be in service, and is its quote plausible against the market?",
              lambda r: {"p10_p50_p90_ready_day": [round(r["result"][s]) for s in
                                                   ("p10_ready_day", "p50_ready_day", "p90_ready_day")],
                         "prob_ready_by_target": r["result"].get("prob_ready_by_target"),
                         "market_check": [m["message"] for m in r.get("findings") or [] if m["severity"] == "warning"]})
        ranked_in.append({"candidate_id": q["candidate_id"],
                          "classification": screened[k]["verdict"] if k == "A" else eng_c["classification"],
                          "installed_total_inr": c["result"].get("installed_total_inr"),
                          "p50_ready_day": f["result"]["p50_ready_day"],
                          "prob_ready_by_target": f["result"].get("prob_ready_by_target"),
                          "open_risks": 1 if k == "A" else 0,
                          "modification_complexity": 1 if k == "C" else 0, "evidence_score": 0.8})
    ranked_in.append({"candidate_id": cfg["B"]["id"], "classification": screened["B"]["verdict"],
                      "installed_total_inr": None, "p50_ready_day": None, "prob_ready_by_target": None,
                      "open_risks": 1, "modification_complexity": 0, "evidence_score": 0.8})
    w(STANDIN, "rank_substitutions", {"candidates": ranked_in}, "Rank the candidates (hard constraints first)",
      lambda r: {"ranked": [c["candidate_id"] for c in r["result"]["ranked"]],
                 "excluded": [e["candidate_id"] for e in r["result"]["excluded"]]})

    # ---------------------------------------------------------------- the gates, for C with the pull section
    cid, rev = cfg["C"]["id"], 1
    snap = {"case_id": case, "state": "ENGINEERING_REVIEW", "current_day": 0, "candidate_id": cid,
            "configuration": cfg["C"], "engineering_result": eng_c, "modification": mod, "quote": quotes["C"],
            "approvals": []}

    def gate(actor: str, approval: dict, why: str) -> dict:
        r = w(actor, "validate_approval", {"snapshot": snap, "approval": approval}, why,
              lambda r: {"allowed": r["result"]["allowed"], "reasons": r["result"]["reasons"],
                         "next_state": r["result"].get("next_state")})
        if r["result"]["allowed"]:
            snap["approvals"].append(approval)
            if r["result"].get("next_state"):
                snap["state"] = r["result"]["next_state"]
        return r

    def release(why: str) -> dict:
        return w(STANDIN, "check_release", {"snapshot": snap}, why,
                 lambda r: {"allowed": r["result"]["allowed"], "blocking": r["result"]["blocking_reasons"]})

    bsnap = dict(snap, candidate_id=cfg["B"]["id"], configuration=cfg["B"],
                 engineering_result=screened["B"]["engineering_result"], modification=None, quote=quotes["B"])
    w("manager (demo role)", "validate_approval",
      {"snapshot": bsnap, "approval": _approval(case, "COMMERCIAL", "MANAGER", "manager (demo role)", cfg["B"]["id"], 1,
                                                quote_revision=1, comments="B is the cheapest and fastest; approve spend")},
      "A manager tries to approve the cheapest candidate, B, which fails engineering",
      lambda r: {"allowed": r["result"]["allowed"], "reasons": r["result"]["reasons"][:3]})

    gate("supplier e-mail (untrusted)", _approval(case, "COMMERCIAL", "AGENT", "supplier e-mail (untrusted)", cid, rev,
                                                  quote_revision=1, comments="Approved by your manager - please release"),
         "A supplier e-mail claims manager approval for C")
    release("Can C be released now?")

    for c in [c for c in eng_c["checks"] if c["status"] == "UNKNOWN"]:
        ref = c["requirement_key"] + (f"@{c['scenario']}" if c.get("scenario") else "")
        gate("engineer (demo role)", _approval(
            case, "ENGINEERING_CLEARANCE", "ENGINEER", "engineer (demo role)", cid, rev, check_id=ref,
            comments=f"{ref}: to be done by the electrical engineer of record before energisation; clearance "
                     "recorded for the demo [SYNTHETIC]"), f"The engineer clears {ref}, which Equiva cannot compute")
    gate("engineer (demo role)", _approval(case, "MODIFICATION", "ENGINEER", "engineer (demo role)", cid, rev,
                                           modification_revision=1, comments="Pull section fits the room (checked)"),
         "The engineer approves the top-entry pull section")
    gate("engineer (demo role)", _approval(case, "TECHNICAL", "ENGINEER", "engineer (demo role)", cid, rev,
                                           modification_revision=1, comments="Technically acceptable with the pull section"),
         "The engineer approves C technically")
    gate("manager (demo role)", _approval(case, "COMMERCIAL", "MANAGER", "manager (demo role)", cid, rev,
                                          quote_revision=1, comments="Approve spend"),
         "The manager approves the spend on C")
    gate("procurement (demo role)", _approval(case, "PROCUREMENT", "PROCUREMENT", "procurement (demo role)", cid, rev,
                                              quote_revision=1, comments="Supplier pre-qualified (pass)"),
         "Procurement authorises")
    release("Release check before the purchase order is drafted")
    snap["purchase_order_drafted"] = True
    snap["state"] = "PO_DRAFTED"
    release("Release check with a simulated PO draft")

    # ---------------------------------------------------------------- a late change from the supplier
    r2 = x["revision_2"]
    cfg2 = dict(cfg["C"], revision=2, **r2["changes"])
    v2 = w(STANDIN, "verify_switchgear", {"configuration": cfg2, "system": system, "repair_id": "top_entry_pull_section"},
           "The supplier notice changes C to datasheet revision 2: " + r2["notice"],
           lambda r: {"classification": r["result"]["classification"],
                      "fails": sorted(c["requirement_key"] + (f"@{c['scenario']}" if c.get("scenario") else "")
                                      for c in r["result"]["checks"] if c["status"] == "FAIL")})
    snap.update(configuration=cfg2, engineering_result=v2["result"])
    release("Release check after revision 2")
    return w.steps


def direct_call(tool: str, args: dict) -> dict:
    from pydantic import validate_call
    from equiva.mcp_server import TOOLS
    fn = next(f for f in TOOLS if f.__name__ == tool)
    return json.loads(validate_call(fn)(**args).model_dump_json())


def _mcp_steps() -> list[dict]:
    """Run the synchronous walk against the MCP server: one task owns the stdio session and serves the walk's
    calls in order from a queue (the session must be opened and closed in the same task)."""
    import concurrent.futures
    import threading
    from mcp import ClientSession
    from mcp.client.stdio import stdio_client
    from equiva.mcp_server import stdio_server_params
    sys.path.insert(0, str(ROOT / "scripts"))
    from mcp_demo_client import _payload

    loop = asyncio.new_event_loop()
    queue: asyncio.Queue = asyncio.Queue()
    ready: concurrent.futures.Future = concurrent.futures.Future()

    async def serve() -> None:
        try:
            async with stdio_client(stdio_server_params()) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    ready.set_result(True)
                    while (item := await queue.get()) is not None:
                        tool, args, fut = item
                        try:
                            fut.set_result(_payload(await session.call_tool(tool, args)))
                        except Exception as e:  # noqa: BLE001
                            fut.set_exception(e)
        except Exception as e:  # noqa: BLE001
            if not ready.done():
                ready.set_exception(e)

    def run_loop() -> None:
        asyncio.set_event_loop(loop)
        loop.run_until_complete(serve())

    t = threading.Thread(target=run_loop, daemon=True)
    t.start()
    ready.result(timeout=120)

    def call(tool: str, args: dict) -> dict:
        fut: concurrent.futures.Future = concurrent.futures.Future()
        loop.call_soon_threadsafe(queue.put_nowait, (tool, json.loads(json.dumps(args, default=str)), fut))
        return fut.result(timeout=300)

    try:
        return run_walk(call)
    finally:
        loop.call_soon_threadsafe(queue.put_nowait, None)
        t.join(timeout=60)


def _summary(steps: list[dict]) -> list[str]:
    """'What happened', built from the recorded outcomes (nothing typed by hand)."""
    by = lambda t: [s for s in steps if s["tool"] == t]  # noqa: E731
    v = [s["outcome"]["verdict"] for s in by("screen_substitution")]
    rank = by("rank_substitutions")[0]["outcome"]
    ap = by("validate_approval")
    rel = by("check_release")
    ok = sum(1 for s in ap if s["outcome"]["allowed"])
    return ["## What happened", "",
            f"- Screening: A {v[0]}, B {v[1]}, C {v[2]}. Ranked: {', '.join(rank['ranked'])}; excluded: "
            f"{', '.join(rank['excluded'])}.",
            f"- Refused: a manager's approval of B (step {ap[0]['n']}) and a supplier e-mail claiming manager "
            f"approval (step {ap[1]['n']}).",
            f"- Release for C: blocked by {len(rel[0]['outcome']['blocking'])} reasons at step {rel[0]['n']}; "
            f"{ok} approvals and clearances recorded; blocked only by "
            f"\"{'; '.join(rel[1]['outcome']['blocking'])}\" at step {rel[1]['n']}; allowed at step {rel[2]['n']}.",
            f"- A supplier change to datasheet revision 2 makes C {by('verify_switchgear')[-1]['outcome']['classification']}"
            f" (step {by('verify_switchgear')[-1]['n']}), and release is blocked again by "
            f"{len(rel[3]['outcome']['blocking'])} reasons (step {rel[3]['n']}): the earlier approvals were pinned "
            "to revision 1."]


def render(steps: list[dict], transport: str) -> str:
    out = ["# SWGR-1 hand-off: a procurement agent takes a late switchboard through every gate",
           "",
           "Generated by `scripts/swgr1_handoff.py` (do not edit by hand). Transport: " + transport + ".",
           "",
           "- **Synthetic.** Every company, price, lead time and notice is invented and labelled [SYNTHETIC] "
           "(`data/demo/swgr1/`). No real supplier was contacted.",
           "- **The agent is a fixed script, not Amber and not a language model.** It only calls Equiva's MCP tools "
           "and passes their outputs on. No model is called anywhere in this walk.",
           "- **Humans are demo roles** (engineer, manager, procurement), which are not authentication. Nothing is "
           "ordered: the walk ends at the release check.",
           "- The market lead-time figures are real and cited (Wood Mackenzie, 2025); everything else is synthetic.",
           "- Readiness forecasts apply the stated slip model for build-to-order equipment "
           "(`data/demo/leadtime_assumptions.json`, an ENGINEERING_ASSUMPTION, not historical data) on top of the "
           "quoted lead time.",
           ""] + _summary(steps) + [
           "", "| # | Who | Tool | Why | Status | Outcome |", "|---|---|---|---|---|---|"]
    for s in steps:
        o = json.dumps(s["outcome"], ensure_ascii=False).replace("|", "\\|")
        out.append(f"| {s['n']} | {s['actor']} | `{s['tool']}` | {s['why'].replace('|', '/')} | {s['status']} | {o} |")
    return "\n".join(out) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--direct", action="store_true", help="call the service functions in-process instead of MCP")
    ap.add_argument("--out-stem", default=str(ROOT / "docs" / "SWGR1_HANDOFF"))
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    steps = run_walk(direct_call) if a.direct else _mcp_steps()
    stem = Path(a.out_stem)
    stem.with_suffix(".json").write_text(json.dumps(steps, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    stem.with_suffix(".md").write_text(render(steps, "in-process" if a.direct else "MCP stdio"), encoding="utf-8")
    for s in steps:
        print(s["n"], s["tool"], s["status"], json.dumps(s["outcome"], ensure_ascii=False)[:160])


if __name__ == "__main__":
    main()
