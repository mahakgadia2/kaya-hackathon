"""E7 — Amber stand-in (scripted mode, no LLM key, no DB) drives the real MCP server end to end."""
import json
import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

from equiva.engineering.fixtures import demo_clarified_config, demo_spool_plan
from equiva.mcp_server import TOOLS
from equiva.services import engineering_svc as svc

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    out = tmp_path_factory.mktemp("standin") / "run.json"
    # An explicitly empty key wins over .env (python-dotenv never overrides a set variable): no live model calls.
    env = {**os.environ, "GEMINI_API_KEY": ""}
    p = subprocess.run([sys.executable, str(ROOT / "scripts" / "amber_standin.py"), "--scripted", "--no-db",
                        "--json", str(out)], cwd=ROOT, capture_output=True, text=True, timeout=300, env=env)
    assert p.returncode == 0, p.stderr[-2000:]
    return json.loads(out.read_text(encoding="utf-8")), p.stdout


def test_standin_is_labelled_and_calls_engineering_tools(run):
    data, stdout = run
    assert "STAND-IN" in stdout and "not Kaya's Amber" in stdout
    assert data["mode"] == "scripted"
    tools = [c["tool"] for c in data["calls"]]
    for t in ("verify_candidate", "evaluate_modification", "level_bids", "calculate_installed_cost",
              "forecast_readiness", "rank_substitutions", "check_release"):
        assert t in tools, t
    assert tools.count("verify_candidate") == 4
    # deterministic tools (engineering / commercial / governance) never use a model
    deterministic = {f.__name__ for f in TOOLS if f.__module__.split(".")[-1] in
                     ("engineering_svc", "commercial_svc", "governance_svc")}
    det = [c for c in data["calls"] if c["tool"] in deterministic]
    assert len(det) >= 10 and all(c["tool_model_used"] is None for c in det)


def test_standin_outcome_is_honest(run):
    data, _ = run
    answer = data["answer"]
    assert "Nothing was approved, sent or ordered" in answer
    assert "cfg_B: INCOMPATIBLE" in answer and "cfg_D: INCOMPATIBLE" in answer
    # after the SIMULATED NPSHr reply, C + spool is conditional and ranks first (spec §15 story)
    assert "cfg_C (+ discharge spool): CONDITIONAL_EQUIVALENT" in answer
    assert "Top-ranked viable option: cfg_C" in answer
    # release stays blocked: unsupported analyses are UNKNOWN until an engineer records clearance
    rel = [c for c in data["calls"] if c["tool"] == "check_release"]
    assert rel and "nozzle_loads" in json.dumps(rel[-1])


def test_clarified_c_with_spool_matches_closed_form(cat, system):
    """Revision 2 of cfg_C (SIMULATED vendor NPSHr) + spool: flows from Q = sqrt(65/(0.003+K+0.0001))."""
    c2 = demo_clarified_config("cfg_C")
    assert c2.revision == cat["cfg_C"].revision + 1
    assert any(cv.kind == "npshr" for cv in c2.curves)
    r = svc.evaluate_modification(c2, system, demo_spool_plan())
    after = r.result["after"]
    qs = {op["scenario"]: op["q_m3h"] for op in after["operating_points"]}
    for name, k in (("Low resistance", 0.0025), ("Nominal", 0.0035), ("High resistance", 0.0045)):
        assert qs[name] == pytest.approx(math.sqrt(65 / (0.003 + k + 0.0001)), abs=0.01)
    assert after["classification"] == "CONDITIONAL_EQUIVALENT"


def test_gemini_mode_builds_a_declaration_for_every_tool():
    """Offline: the Gemini mode's function declarations build from the MCP SDK v2 tool listing (no model call)."""
    import asyncio
    from google.genai import types
    sys.path.insert(0, str(ROOT / "scripts"))
    import amber_standin
    from equiva.mcp_server import server
    tools = asyncio.run(server.list_tools())
    decls = [types.FunctionDeclaration(**amber_standin._decl(t)) for t in tools
             if t.name not in amber_standin._EXCLUDE_FROM_LLM]
    assert len(decls) >= 20
    vt = next(d for d in decls if d.name == "verify_candidate")
    assert set(vt.parameters.required) >= {"configuration", "system"}
