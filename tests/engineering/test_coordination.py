"""L10 — coordination impact: what other trades must change or confirm, traced to checks and calculations.
Expected flows after the spool are closed form, Q = sqrt(H0 / (a + K + dK)), C = 65 - 0.003 Q^2, dK = 0.0001."""
import math

import pytest

from equiva.engineering.coordination import coordination_impact
from equiva.engineering.fixtures import demo_spool_plan
from equiva.engineering.verify import verify
from equiva.services import engineering_svc


def _rows(rows, trade=None, item=None):
    return [r for r in rows if (trade is None or r["trade"] == trade) and (item is None or r["item"] == item)]


def test_every_row_has_a_source_and_unsupported_analyses_go_to_their_trade(cat, system):
    rows = coordination_impact(cat["cfg_A"], verify(cat["cfg_A"], system).result)
    assert all(r["trade"] and r["item"] and r["action"] and r["source"] for r in rows)
    assert _rows(rows, "Mechanical (piping stress)", "nozzle_loads")
    assert _rows(rows, "Electrical", "protection_coordination")
    assert _rows(rows, "Civil / structural", "foundation_structural")


def test_motor_row_states_the_installed_motor_and_never_invents_the_current(cat, system):
    a = cat["cfg_A"]
    row = _rows(coordination_impact(a, verify(a, system).result), "Electrical",
                "motor feeder, starter/VFD, protection")[0]
    assert f"{a.motor_kw:g} kW" in row["substitute"]
    no_fla = a.model_copy(update={"full_load_current_a": None})
    row = _rows(coordination_impact(no_fla, verify(no_fla, system).result), "Electrical",
                "motor feeder, starter/VFD, protection")[0]
    assert "full-load current not stated: to be confirmed" in row["action"]


def test_missing_weight_is_to_be_confirmed_not_assumed(cat, system):
    a = cat["cfg_A"].model_copy(update={"weight_kg": None})
    row = _rows(coordination_impact(a, verify(a, system).result), "Civil / structural", "plinth and anchor bolts")[0]
    assert row["substitute"] is None and row["action"].startswith("to be confirmed") and "weight" in row["action"]


def test_wrong_supply_frequency_is_a_required_electrical_change(cat, system):
    d = cat["cfg_D"]     # 60 Hz / 460 V candidate (spec §20 case 6)
    rows = coordination_impact(d, verify(d, system).result)
    freq = _rows(rows, "Electrical", "frequency")
    assert freq and freq[0]["action"].startswith("change required") and "60" in freq[0]["substitute"]


def test_spool_bridges_the_orientation_and_resets_flow_targets(cat, system):
    plan = demo_spool_plan()
    r = engineering_svc.verify_candidate(cat["cfg_C"], system, plan)
    rows = r.result["calculated_values"]["coordination_impact"]
    assert r.calculated_values["coordination_impact"] == rows
    orient = _rows(rows, "Mechanical (piping)", "discharge_orientation")[0]
    assert orient["original"] == "top-vertical" and orient["substitute"] == "side-horizontal"
    assert _rows(rows, "Mechanical (piping)", "discharge_spool")
    flows = _rows(rows, "Mechanical (hydronic balancing / commissioning)", "flow targets after modification")[0]
    for name, k in {"Low resistance": 0.0025, "Nominal": 0.0035, "High resistance": 0.0045}.items():
        q = math.sqrt(65 / (0.003 + k + plan.delta_k))
        assert f"{name} {q:.2f} m³/h" in flows["substitute"]


def test_plain_verification_also_carries_the_list(cat, system):
    r = engineering_svc.verify_candidate(cat["cfg_B"], system)
    assert r.result["calculated_values"]["coordination_impact"] == r.calculated_values["coordination_impact"]
    assert not _rows(r.calculated_values["coordination_impact"], item="flow targets after modification")
