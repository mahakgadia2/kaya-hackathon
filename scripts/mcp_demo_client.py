"""Minimal MCP client: launches the Equiva MCP server over stdio, lists tools, optionally calls one.

  python scripts/mcp_demo_client.py                                  # list tools
  python scripts/mcp_demo_client.py verify_operating_envelope [cfg]  # call with the demo case (default cfg_C)
  python scripts/mcp_demo_client.py evaluate_modification            # C + discharge spool (ΔK 0.0001)
  python scripts/mcp_demo_client.py table                            # A/B/C envelope + C+spool, via MCP

Proves genuine MCP tool discovery + invocation without needing Node / MCP Inspector.
All demo data is SYNTHETIC_DEMO.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from equiva.mcp_server import stdio_server_params  # noqa: E402

from equiva.engineering.fixtures import (DEMO_RELEASE_DAY, demo_activities, demo_quotes, demo_spool_plan, load_catalogue,  # noqa: E402
                                         load_system)


def demo_args(tool: str, cfg_id: str = "cfg_C") -> dict:
    cfg = load_catalogue()[cfg_id].model_dump(mode="json")
    system = load_system().model_dump(mode="json")
    if tool in ("verify_operating_envelope", "check_equipment_interfaces", "verify_candidate"):
        return {"configuration": cfg, "system": system}
    if tool == "evaluate_modification":
        return {"configuration": cfg, "system": system,
                "modification": demo_spool_plan(cfg_id).model_dump(mode="json")}
    quotes = demo_quotes()
    tech = {"cfg_A": "DIRECT_EQUIVALENT", "cfg_B": "INCOMPATIBLE", "cfg_C": "CONDITIONAL_EQUIVALENT"}
    q = quotes.get(cfg_id, quotes["cfg_C"])
    acts = [a.model_dump(mode="json") for a in demo_activities(q.candidate_id, q, release_day=DEMO_RELEASE_DAY)]
    if tool in ("level_bids", "compare_quotations"):
        return {"quotes": [x.model_dump(mode="json") for x in quotes.values()], "technical_status": tech,
                "current_day": 3}
    if tool == "calculate_installed_cost":
        return {"quote": q.model_dump(mode="json"), "installation_and_commissioning_inr": 20000,
                "modification": demo_spool_plan().model_dump(mode="json") if q.candidate_id == "cfg_C" else None}
    if tool == "calculate_commissioning_readiness":
        return {"candidate_id": q.candidate_id, "activities": acts, "target_day": 21}
    if tool == "forecast_readiness":
        return {"candidate_id": q.candidate_id, "activities": acts, "quote": q.model_dump(mode="json"),
                "target_day": 21}
    if tool == "leadtime_prior":
        return {"category": "lv_switchgear", "target_weeks": 40}
    return {}


def _payload(res) -> dict:
    if getattr(res, "structured_content", None):
        return res.structured_content
    for c in res.content:
        txt = getattr(c, "text", None)
        if txt:
            try:
                return json.loads(txt)
            except json.JSONDecodeError:
                return {"text": txt}
    return {}


async def table(session: ClientSession) -> None:
    rows = {}
    for cid in ("cfg_A", "cfg_B", "cfg_C"):
        r = _payload(await session.call_tool("verify_operating_envelope", demo_args("verify_operating_envelope", cid)))
        rows[cid] = {c["scenario"]: (c["observed"], c["status"]) for c in r["result"]["checks"]}
    m = _payload(await session.call_tool("evaluate_modification", demo_args("evaluate_modification")))
    rows["cfg_C + spool"] = {c["scenario"]: (c["observed"], c["status"])
                             for c in m["result"]["after"]["checks"] if c["requirement_key"] == "operating_flow"}
    scen = ["Low resistance", "Nominal", "High resistance"]
    print(f"\n{'candidate':<15}" + "".join(f"{s:>22}" for s in scen))
    for cid, r in rows.items():
        print(f"{cid:<15}" + "".join(f"{(r[s][0] + ' ' + r[s][1]):>22}" for s in scen))
    print(f"\nC + spool classification: {m['result']['after']['classification']} | "
          f"new failures: {m['result']['new_failures'] or 'none'} | confidence {m['confidence_score']}")


async def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    params = stdio_server_params()
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            print(f"Equiva MCP server exposes {len(tools.tools)} tools:")
            for t in tools.tools:
                desc = (t.description or '').strip().splitlines() or ['']
                print(f"  - {t.name}: {desc[0][:90]}")
            if len(sys.argv) > 1:
                name = sys.argv[1]
                if name == "table":
                    await table(session)
                    return
                cfg = sys.argv[2] if len(sys.argv) > 2 else "cfg_C"
                out = _payload(await session.call_tool(name, demo_args(name, cfg)))
                print(f"\ncall {name} ->")
                print(json.dumps(out, indent=2, default=str)[:4000])


if __name__ == "__main__":
    asyncio.run(main())
