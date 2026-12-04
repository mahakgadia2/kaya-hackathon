"""Minimal MCP client: launches the Equiva MCP server over stdio, lists tools, optionally calls one.

  python scripts/mcp_demo_client.py                       # list tools
  python scripts/mcp_demo_client.py verify_operating_envelope   # call with the demo case (cfg_C)

Proves genuine MCP tool discovery + invocation without needing Node / MCP Inspector.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent


def demo_args(tool: str) -> dict:
    cat = json.loads((ROOT / "data/demo/catalogue.json").read_text())
    proj = json.loads((ROOT / "data/demo/project_alpha.json").read_text())
    cfg = next(c for c in cat["configurations"] if c["id"] == "cfg_C")
    cfg = dict(cfg)
    cfg["curves"] = [dict(c, configuration_id=cfg["id"]) for c in cfg["curves"]]
    cfg = {k: v for k, v in cfg.items() if not k.startswith("_") and k not in ("datasheet", "distributors")}
    system = proj["system_model"]
    system = {k: v for k, v in system.items() if not k.startswith("_")}
    if tool in ("verify_operating_envelope", "check_equipment_interfaces", "verify_candidate"):
        return {"configuration": cfg, "system": system}
    if tool == "evaluate_modification":
        return {"configuration": cfg, "system": system,
                "modification": {"candidate_id": "cfg_C", "type_id": "discharge_spool", "delta_k": 0.0001}}
    return {}


async def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    params = StdioServerParameters(command=sys.executable, args=["-m", "equiva.mcp_server"], cwd=str(ROOT))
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
                res = await session.call_tool(name, demo_args(name))
                out = res.structured_content if getattr(res, "structured_content", None) else \
                    [getattr(c, "text", c) for c in res.content]
                print(f"\ncall {name} ->")
                print(json.dumps(out, indent=2, default=str)[:4000])


if __name__ == "__main__":
    asyncio.run(main())
