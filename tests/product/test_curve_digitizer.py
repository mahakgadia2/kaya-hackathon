"""M3: curve digitisation. The deterministic checks are tested on hand-made readings; the recorded vision result
for the synthetic demo chart (cached, no network) is checked against the closed-form curve H = 65 - 0.003 Q^2."""
import math

import pytest

from equiva.agents import curve_digitizer as cd
from equiva.schemas import CheckStatus


def chart(head_pts, flow_unit="m3/h", head_unit="m", **kw):
    return cd.XChart(flow_axis=cd.XAxis(label="Flow", unit=flow_unit, min=80, max=120),
                     curves=[cd.XCurve(kind="head", axis_unit=head_unit, axis_min=0, axis_max=50,
                                       points=[cd.XPoint(q=q, y=y) for q, y in head_pts], legibility=0.9)], **kw)


GOOD = [(q, 65 - 0.003 * q * q) for q in range(80, 121, 5)]


def status(v, key):
    return next(c.status for c in v["checks"] if c.requirement_key == key)


def test_good_reading_is_usable_and_matches_rated_point():
    v = cd.validate(chart(GOOD), rated_flow=100, rated_head=35, shutoff_head=65)
    assert v["usable"] and status(v, "rated_point") == CheckStatus.PASS


def test_bare_gpm_axis_is_refused():
    v = cd.validate(chart(GOOD, flow_unit="GPM"))
    assert status(v, "flow_axis_unit") == CheckStatus.FAIL and not v["usable"]


def test_rising_head_is_rejected():
    pts = GOOD.copy()
    pts[4] = (100, 44.0)                     # misread: higher than at 95 m3/h
    v = cd.validate(chart(pts))
    assert status(v, "head_falls_with_flow") == CheckStatus.FAIL and not v["usable"]


def test_reading_outside_axes_is_rejected():
    v = cd.validate(chart(GOOD + [(130, 14.3)]))
    assert status(v, "points_inside_axes") == CheckStatus.FAIL and not v["usable"]


def test_rated_point_disagreement_blocks_use():
    v = cd.validate(chart(GOOD), rated_flow=100, rated_head=40)          # datasheet says 40 m, curve 35 m
    assert status(v, "rated_point") == CheckStatus.FAIL and not v["usable"]


def test_curve_table_csv_uses_unit_columns():
    x = chart(GOOD, flow_unit="US gpm", head_unit="ft")
    csv = cd.to_curve_table(x)
    assert csv.splitlines()[1] == "q_gpm_us,head_ft"


def test_recorded_demo_chart_reads_within_tolerance():
    """Replays the recorded gemini-2.5-flash reading of data/demo/datasheets/CHL-HS100-260_curves.png."""
    r = cd.digitize("data/demo/datasheets/CHL-HS100-260_curves.png", rated_flow=100, rated_head=35, shutoff_head=65)
    if r["mode"] == "UNAVAILABLE":
        pytest.skip("no recorded reading in .llm_cache and no model available")
    assert r["usable"] and r["curve_table_csv"].splitlines()[1] == "q_m3h,head_m,efficiency_pct,npshr_m"
    head = next(c for c in r["chart"].curves if c.kind == "head")
    worst = max(abs(p.y - (65 - 0.003 * p.q ** 2)) for p in head.points)
    assert worst <= 0.5                        # metres; chart gridlines are 5 m apart
    assert len(head.points) >= 5 and math.isclose(min(p.q for p in head.points), 80)
