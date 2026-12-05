"""Goods-receipt check (board L23). OWNER: Mahak.

Compares what was actually delivered (nameplate fields: read from a photo by `agents/nameplate.py`, or typed by a
person) with the configuration revision the released purchase order was approved for. Deterministic and pure.

Practitioner pain this addresses (docs research, 5 Dec): substitutions discovered only at delivery or closeout
("We didn't know about the substitution until they furnished a final equipment list"). Kaya tracks deliveries but,
per its public material, does not check what arrived against what was approved.
"""
from __future__ import annotations

import re
from typing import Any, Optional

# nameplate field -> (configuration field, relative tolerance or None for exact text match, critical)
RULES = [
    ("manufacturer", "manufacturer", None, True),
    ("model", "model", None, True),
    ("motor_kw", "motor_kw", 0.005, True),
    ("voltage_v", "voltage_v", 0.01, True),
    ("frequency_hz", "frequency_hz", 0.0, True),
    ("phases", "phases", 0.0, True),
    ("speed_rpm", "speed_rpm", 0.03, False),            # plate shows rated speed; small slip differences allowed
    ("full_load_current_a", "full_load_current_a", 0.05, False),
]
SNAPSHOT_FIELDS = sorted({c for _, c, _, _ in RULES} | {"configuration_code"})


def _num(v: Any) -> Optional[float]:
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"-?\d+(?:\.\d+)?", str(v).replace(",", ""))
    return float(m.group(0)) if m else None


def _norm(v: Any) -> str:
    s = re.sub(r"\[[^\]]*\]", "", str(v or ""))          # drop labels such as [SYNTHETIC]
    return re.sub(r"[\s_\-/.]+", "", s).lower()


def check(approved: dict, delivered: dict) -> dict:
    """approved: configuration fields of the approved revision; delivered: nameplate fields (strings or numbers).
    Returns {"result": CONFORMS | NONCONFORMING | INCOMPLETE, "lines": [...]}"""
    lines = []
    for plate_f, cfg_f, tol, critical in RULES:
        want, got = approved.get(cfg_f), delivered.get(plate_f)
        if want is None:
            status, note = "UNKNOWN", "approved value not recorded"
        elif got in (None, ""):
            status, note = "UNKNOWN", "not read from the delivered unit - confirm on site"
        elif tol is None:
            a, b = _norm(want), _norm(got)
            if a and a == b:
                status, note = "PASS", "matches"
            elif a and b and (a in b or b in a):
                # partial or truncated read ('F 80/1' vs 'F 80/160A'): never a pass, never a silent fail
                status, note = "UNKNOWN", "partial read - confirm the full value on site"
            else:
                status, note = "FAIL", "different from the approved configuration"
        else:
            w, g = _num(want), _num(got)
            if w is None or g is None:
                status, note = "UNKNOWN", "value not numeric"
            else:
                ok = abs(g - w) <= tol * abs(w) + 1e-9
                status = "PASS" if ok else "FAIL"
                note = "matches" + (f" (within ±{tol:.0%})" if tol else "") if ok else \
                    f"delivered {g:g}, approved {w:g}" + (f" (beyond ±{tol:.0%})" if tol else "")
        lines.append({"field": plate_f, "approved": want, "delivered": got, "status": status, "critical": critical,
                      "note": note})
    if any(l["status"] == "FAIL" for l in lines):
        result = "NONCONFORMING"
    elif any(l["status"] == "UNKNOWN" and l["critical"] for l in lines):
        result = "INCOMPLETE"
    else:
        result = "CONFORMS"
    return {"result": result, "lines": lines}
