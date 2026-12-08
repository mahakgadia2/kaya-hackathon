"""T7: the SWGR-1 hand-off walk (scripts/swgr1_handoff.py) takes a switchboard candidate through every governance
gate, and the gates accept a switchgear configuration without weakening the pump path."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from equiva.schemas import CaseSnapshot, ConfigurationRef, PumpConfiguration, WorkflowState

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("swgr1_handoff", ROOT / "scripts" / "swgr1_handoff.py")
handoff = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(handoff)


@pytest.fixture(scope="module")
def steps():
    return handoff.run_walk(handoff.direct_call)


def _by(steps, tool):
    return [s for s in steps if s["tool"] == tool]


def test_snapshot_takes_switchgear_but_pump_validation_is_unchanged():
    pump = PumpConfiguration(id="p", manufacturer="m", model="x", configuration_code="c")
    assert isinstance(CaseSnapshot(case_id="k", state=WorkflowState.DRAFT, configuration=pump).configuration,
                      PumpConfiguration)
    assert isinstance(CaseSnapshot(case_id="k", state=WorkflowState.DRAFT,
                                   configuration=pump.model_dump()).configuration, PumpConfiguration)
    sw = {"id": "s", "equipment_class": "lv_switchgear", "manufacturer": "m", "model": "x",
          "configuration_code": "SW", "revision": 3}
    ref = CaseSnapshot(case_id="k", state=WorkflowState.DRAFT, configuration=sw).configuration
    assert isinstance(ref, ConfigurationRef) and (ref.revision, ref.configuration_code) == (3, "SW")
    with pytest.raises(ValidationError):                          # malformed, no equipment class: still refused
        CaseSnapshot(case_id="k", state=WorkflowState.DRAFT, configuration={"id": "p", "revision": 1})


def test_screening_cost_and_ranking(steps):
    assert [s["outcome"]["verdict"] for s in _by(steps, "screen_substitution")] == [
        "DIRECT_EQUIVALENT", "INCOMPATIBLE", "CONDITIONAL_EQUIVALENT"]
    # hand sums from data/demo/swgr1/swgr1_handoff_inputs.json: price + freight + installation (+ pull section)
    assert [s["outcome"]["installed_total_inr"] for s in _by(steps, "calculate_installed_cost")] == [
        4_800_000 + 60_000 + 250_000, 4_400_000 + 60_000 + 250_000 + 350_000]
    rank = _by(steps, "rank_substitutions")[0]["outcome"]
    assert rank["ranked"][0] == "ds_SWGR1_C_DEMO_MFR_CHARLIE" and rank["excluded"] == ["ds_SWGR1_B_DEMO_MFR_BRAVO"]
    a_fc, c_fc = _by(steps, "forecast_readiness")
    assert a_fc["outcome"]["p10_p50_p90_ready_day"][0] >= 280                 # never earlier than the quote
    assert c_fc["outcome"]["prob_ready_by_target"] > a_fc["outcome"]["prob_ready_by_target"]


def test_every_gate(steps):
    appr = _by(steps, "validate_approval")
    manager_b, forged = appr[0]["outcome"], appr[1]["outcome"]
    assert not manager_b["allowed"] and any("cannot be overridden" in r for r in manager_b["reasons"])
    assert not forged["allowed"] and any("require role MANAGER" in r for r in forged["reasons"])
    assert all(s["outcome"]["allowed"] for s in appr[2:])                # 5 clearances, modification, T, C, P
    assert [s["outcome"]["next_state"] for s in appr[-3:]] == [
        "TECHNICALLY_APPROVED", "COMMERCIALLY_APPROVED", "PROCUREMENT_REVIEW"]
    first, no_po, ok, after_rev2 = (s["outcome"] for s in _by(steps, "check_release"))
    assert not first["allowed"] and sum("ENGINEERING_CLEARANCE" in r for r in first["blocking"]) == 5
    assert not no_po["allowed"] and no_po["blocking"] == ["purchase order not drafted"]
    assert ok["allowed"] and ok["blocking"] == []
    rev2 = _by(steps, "verify_switchgear")[-1]["outcome"]
    assert rev2["classification"] == "INCOMPATIBLE"
    assert not after_rev2["allowed"]
    assert any("mandatory check FAILS: main_device_continuous_load@partner_side_out" in r
               for r in after_rev2["blocking"])
    assert any("technical) approval not recorded for the current configuration" in r for r in after_rev2["blocking"])


def test_committed_transcript_reproduces(steps):
    committed = json.loads((ROOT / "docs" / "SWGR1_HANDOFF.json").read_text(encoding="utf-8"))
    assert committed == json.loads(json.dumps(steps, ensure_ascii=False))
