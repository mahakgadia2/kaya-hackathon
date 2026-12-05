"""Hard rules (CLAUDE.md) checked on every result of many generated cases, borderline ones included.

The named spec §20 tests show each rule once. This sweep checks that no generated case breaks them:
  1. DIRECT_EQUIVALENT only when every mandatory check (other than the always-UNKNOWN unsupported analyses) PASSes.
  2. A mandatory FAIL that no permitted modification can resolve makes the pump INCOMPATIBLE.
  3. UNKNOWN is never PASS: a mandatory UNKNOWN never yields DIRECT_EQUIVALENT, and no PASS lacks an observed value.
  4. No extrapolation: every reported operating flow lies inside the head curve's verified domain.
  5. Screening is not authorisation: every result asks for human review; confidence lies in [0, 1].
Cases: SYNTHETIC, scripts/gen_cases.py with the benchmark's borderline filter off (guard = 0), seed unused elsewhere.
"""
import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from gen_cases import generate  # noqa: E402
from equiva.services import engineering_svc  # noqa: E402

CASES = generate(120, seed=777, guard=0.0, npsh_guard=0.0)


def _v(x):
    return getattr(x, "value", x)


@pytest.fixture(scope="module")
def results():
    return [(c, engineering_svc.verify_candidate(c.config, c.system)) for c in CASES]


def test_sweep_is_not_vacuous(results):
    seen = Counter(_v(r.result["classification"]) for _, r in results)
    assert seen["DIRECT_EQUIVALENT"] >= 10 and seen["INCOMPATIBLE"] >= 10 and seen["INSUFFICIENT_EVIDENCE"] >= 10, seen


def test_hard_rules_hold_on_every_generated_case(results):
    broken = []
    for c, r in results:
        res = r.result
        cl = _v(res["classification"])
        mand = [k for k in res["checks"] if k["mandatory"] and k["category"] != "unsupported"]
        status = {id(k): _v(k["status"]) for k in res["checks"]}
        if cl == "DIRECT_EQUIVALENT" and any(status[id(k)] != "PASS" for k in mand):
            broken.append((c.id, "rule 1: DIRECT with a mandatory check not PASS"))
        if any(status[id(k)] == "FAIL" and not k["resolvable_by_modification"] for k in mand) and cl != "INCOMPATIBLE":
            broken.append((c.id, f"rule 2: unresolvable mandatory FAIL but {cl}"))
        if any(status[id(k)] == "UNKNOWN" for k in mand) and cl == "DIRECT_EQUIVALENT":
            broken.append((c.id, "rule 3: mandatory UNKNOWN but DIRECT"))
        if any(status[id(k)] == "PASS" and k["observed"] in (None, "") for k in res["checks"]):
            broken.append((c.id, "rule 3: PASS without an observed value"))
        head = next(cv for cv in c.config.curves if cv.kind == "head")
        for op in res["operating_points"]:
            q = op["q_m3h"]
            if q is not None and not head.q_min_valid - 1e-9 <= q <= head.q_max_valid + 1e-9:
                broken.append((c.id, f"rule 4: {op['scenario']} q={q} outside {head.q_min_valid}-{head.q_max_valid}"))
        if not r.requires_human_review or not 0.0 <= r.confidence_score <= 1.0:
            broken.append((c.id, "rule 5: no human review, or confidence outside [0, 1]"))
    assert not broken, broken[:10]
