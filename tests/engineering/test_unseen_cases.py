"""Spec §20 case 20 — unseen pump curves & scenarios. Labels and flows come from closed form in
scripts/gen_cases.py (never from equiva.engineering)."""
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from gen_cases import KINDS, generate  # noqa: E402

from equiva.engineering.verify import verify  # noqa: E402

CASES = generate(70, seed=20261206)


def test_generator_covers_every_trap_and_label():
    assert Counter(c.kind for c in CASES) == {k: 10 for k in KINDS}
    assert {c.truth.classification for c in CASES} == {"DIRECT_EQUIVALENT", "INCOMPATIBLE", "INSUFFICIENT_EVIDENCE"}
    assert {c.head_form for c in CASES} == {"polynomial", "tabulated"}


@pytest.mark.parametrize("case", CASES, ids=[f"{c.id}-{c.kind}" for c in CASES])
def test_case_20_unseen_pump_curve_and_scenario(case):
    r = verify(case.config, case.system).result
    assert r.classification.value == case.truth.classification, case.truth.reasons
    tol = 0.01 if case.head_form == "polynomial" else 0.05      # PCHIP on 9 tabulated points
    for op in r.operating_points:
        t = case.truth.q_m3h[op.scenario]
        if t is None:
            assert op.q_m3h is None and op.status.value == "UNKNOWN"   # never extrapolated
        else:
            assert op.q_m3h == pytest.approx(t, abs=tol)


def test_nominal_match_but_off_design_fail_is_never_direct():
    traps = [c for c in CASES if c.kind == "off_design_fail"]
    for c in traps:
        assert verify(c.config, c.system).result.classification.value != "DIRECT_EQUIVALENT"
