"""Equiva MCP server — exposes every specialist service as an MCP tool.

OWNER: engineering teammate (Udityt0989). Uses the official MCP Python SDK v2 (`MCPServer`, formerly FastMCP).
Every tool returns the shared ToolResponse envelope (equiva/schemas.py) as structured JSON.

Run:
  python -m equiva.mcp_server                      # stdio (Claude Code / Claude Desktop / any MCP client)
  python -m equiva.mcp_server --http --port 8765   # streamable-http

This is an MCP-compatible specialist suite. It is NOT connected to Kaya's Amber; Amber could connect to it
the same way any MCP client does.
"""
from __future__ import annotations

import argparse
import functools
import os
import sys
from typing import Callable

from mcp.server.mcpserver import MCPServer

from equiva.schemas import ToolResponse, ToolStatus
from equiva.services import commercial_svc, engineering_svc, governance_svc, product_svc, screening_svc

server = MCPServer(
    name="equiva",
    title="Equiva - Proof Before Procurement",
    instructions=(
        "Specialist agents for engineering-aware equipment substitution (centrifugal chilled-water pumps and "
        "low-voltage switchgear). "
        "All tools return a ToolResponse envelope with evidence, confidence_score (evidence quality, not a "
        "probability) and requires_human_review. Engineering numbers are deterministic. Demo data is synthetic."
    ),
)

TOOLS: list[Callable] = [
    # One call: documents in, verdict out (runs the specialists below in order)
    screening_svc.screen_substitution,
    # Agent 1 — specification intelligence (+ submittal compliance, nameplate)
    product_svc.extract_requirements,
    product_svc.review_submittal,
    product_svc.read_nameplate,
    product_svc.digitize_pump_curve,
    product_svc.check_delivered_equipment,
    # Agent 2 — discovery
    product_svc.discover_candidates,
    # Agent 3 — engineering verification & modification
    engineering_svc.verify_operating_envelope,
    engineering_svc.check_equipment_interfaces,
    engineering_svc.verify_candidate,
    engineering_svc.evaluate_modification,
    engineering_svc.screen_speed_or_impeller_change,
    engineering_svc.list_modification_types,
    engineering_svc.list_equipment_classes,
    engineering_svc.verify_switchgear,
    # Agent 4 — sourcing
    product_svc.discover_vendors,
    product_svc.generate_rfq,
    product_svc.process_supplier_reply,
    product_svc.generate_technical_clarification,
    # Agent 5 — commercial & schedule
    commercial_svc.level_bids,
    commercial_svc.compare_quotations,
    commercial_svc.calculate_installed_cost,
    commercial_svc.calculate_commissioning_readiness,
    commercial_svc.forecast_readiness,
    commercial_svc.leadtime_prior,
    commercial_svc.rank_substitutions,
    # Vendor prequalification (scorecard from supplied or cited evidence only)
    commercial_svc.prequalify_vendor,
    # Governance (read-only checks; nothing here can release a PO)
    governance_svc.check_release,
    governance_svc.validate_approval,
    governance_svc.diff_configuration,
    governance_svc.diff_quote,
    # Reports
    product_svc.generate_substitution_dossier,
    # Handoff to the buying agent: what exactly to order, or why not yet (board L35; never places an order)
    product_svc.prepare_order_handoff,
]

def _safe(fn: Callable) -> Callable:
    """Any exception (unreadable file, a path outside the allowed document folders, bad input) comes back as a
    ToolResponse with status ERROR and requires_human_review, never as a crash or a stack trace."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception as e:
            return ToolResponse(tool_name=fn.__name__, status=ToolStatus.ERROR, errors=[f"{type(e).__name__}: {e}"],
                                requires_human_review=True)
    return wrapper


for fn in TOOLS:
    server.tool()(_safe(fn))


def stdio_server_params():
    """How a local MCP client (the stand-in, the demo client, tests) starts this server over stdio.

    The MCP SDK gives a stdio child process only a minimal default environment, so a parent's GEMINI_*/EQUIVA_*
    settings would be dropped and the child would read .env on its own. That is how a test that blanked the key
    could still reach a live model. They are passed through explicitly: what the parent decided, the server uses.
    """
    from mcp import StdioServerParameters
    from mcp.client.stdio import get_default_environment

    from equiva.config import REPO_ROOT
    env = get_default_environment() | {k: v for k, v in os.environ.items() if k.startswith(("GEMINI_", "EQUIVA_"))}
    # The child imports what the parent imports. Where packages are reachable only through the parent's sys.path
    # (Vercel's Python runtime), the minimal environment alone would leave the child without `mcp`.
    env["PYTHONPATH"] = os.pathsep.join(p for p in sys.path if p)
    return StdioServerParameters(command=sys.executable, args=["-m", "equiva.mcp_server"], cwd=str(REPO_ROOT), env=env)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--http", action="store_true")
    ap.add_argument("--host", default="127.0.0.1",
                    help="HTTP bind address. Default loopback only; there is no authentication, so do not expose it.")
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    if a.http:
        server.run(transport="streamable-http", host=a.host, port=a.port)
    else:
        server.run(transport="stdio")


if __name__ == "__main__":
    main()
