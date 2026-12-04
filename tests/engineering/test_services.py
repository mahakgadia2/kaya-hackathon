"""E7 — engineering services return a complete ToolResponse; MCP invocation over stdio works."""
import asyncio
import json
import math
import sys
from pathlib import Path

import pytest

from equiva.engineering.fixtures import demo_spool_plan
from equiva.schemas import ModificationPlan, ToolStatus
from equiva.services import engineering_svc as svc

ROOT = Path(__file__).resolve().parents[2]


def test_verify_operating_envelope_envelope_and_plot(cat, system):
    r = svc.verify_operating_envelope(cat["cfg_B"], system)
    assert r.tool_name == "verify_operating_envelope" and r.model_used is None
    assert r.execution_time_ms is not None and 0 <= r.confidence_score <= 1
    assert r.calculated_values["q_m3h[High resistance]"] == pytest.approx(math.sqrt(45 / 0.0055), abs=1e-3)
    plot = r.result
    assert len(plot["curve_plot"]["q"]) == 81 and plot["curve_plot"]["q"][0] == 80
    assert set(plot["system_curves"]) == {"Low resistance", "Nominal", "High resistance"}
    blocking = [f for f in r.findings if f.severity == "blocking"]
    assert blocking and "90.45" in blocking[0].business_message and "91-105" in blocking[0].business_message
    assert r.requires_human_review


def test_verify_candidate_returns_engineering_result(cat, system):
    r = svc.verify_candidate(cat["cfg_C"], system)
    assert r.result["classification"] == "INSUFFICIENT_EVIDENCE"
    assert r.status == ToolStatus.PARTIAL
    assert any("NPSHr curve" in m for m in r.missing_information)


def test_evaluate_modification_before_after(cat, system):
    r = svc.evaluate_modification(cat["cfg_C"], system, demo_spool_plan())
    d = r.result["delta"]
    assert d["Nominal"]["q_after"] == pytest.approx(math.sqrt(65 / 0.0066), abs=0.01)
    assert d["High resistance"]["dq"] < 0
    assert r.result["new_failures"] == []
    assert r.calculated_values["modification_cost_inr"] == 40000
    assert r.result["required_approvals"]


def test_non_implemented_modification_needs_human(cat, system):
    r = svc.evaluate_modification(cat["cfg_C"], system,
                                  ModificationPlan(candidate_id="cfg_C", type_id="alt_motor"))
    assert r.status == ToolStatus.NEEDS_HUMAN and r.requires_human_review and r.errors


def test_list_modification_types():
    r = svc.list_modification_types()
    assert len(r.result) == 5


def test_mcp_stdio_invocation():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    sys.path.insert(0, str(ROOT / "scripts"))
    from mcp_demo_client import _payload, demo_args

    async def run():
        params = StdioServerParameters(command=sys.executable, args=["-m", "equiva.mcp_server"], cwd=str(ROOT))
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as s:
                await s.initialize()
                names = {t.name for t in (await s.list_tools()).tools}
                assert {"verify_operating_envelope", "evaluate_modification"} <= names
                res = await s.call_tool("verify_operating_envelope", demo_args("verify_operating_envelope", "cfg_B"))
                return _payload(res)

    out = asyncio.run(run())
    assert out["calculated_values"]["q_m3h[High resistance]"] == pytest.approx(90.4534, abs=1e-3)
    json.dumps(out)
