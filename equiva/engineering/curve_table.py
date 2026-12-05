"""Read a pump performance table (CSV) into locked PerformanceCurves — deterministic, no model.

Format (one header row; the unit is part of each column name; blank cells allowed; '#' lines are comments):

    q_m3h,head_m,efficiency,npshr_m,shaft_power_kw
    80,38.6,0.70,3.28,
    100,35.0,0.78,4.00,12.2

Flow column: exactly one of q_m3h | q_l_s | q_gpm_us | q_gpm_imp.  Bare "q_gpm" is refused: US and Imperial gallons
differ by 20 % and ambiguity is flagged, never resolved silently (CLAUDE.md rule 7).
Value columns: head_m | head_ft, efficiency (fraction 0-1) | efficiency_pct, npshr_m | npshr_ft, shaft_power_kw.

Each curve's verified domain is the flow range of its own non-blank rows: nothing is ever extrapolated beyond the
points the manufacturer published. Implausible tables are refused (an error), doubtful ones get a warning.
"""
from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Optional

from equiva.schemas import DataProvenance, EvidenceReference, ExtractionMethod, PerformanceCurve

FT = 0.3048
FLOW = {"q_m3h": 1.0, "q_l_s": 3.6, "q_gpm_us": 0.227124707, "q_gpm_imp": 0.272765454}
VALUES = {"head_m": ("head", 1.0), "head_ft": ("head", FT), "efficiency": ("efficiency", 1.0),
          "efficiency_pct": ("efficiency", 0.01), "npshr_m": ("npshr", 1.0), "npshr_ft": ("npshr", FT),
          "shaft_power_kw": ("shaft_power", 1.0)}
AMBIGUOUS = {"q_gpm": "US or Imperial gallons? Use q_gpm_us or q_gpm_imp", "q": "flow unit missing (e.g. q_m3h)",
             "head": "head unit missing (head_m or head_ft)", "npshr": "NPSHr unit missing (npshr_m or npshr_ft)",
             "power": "power unit missing (shaft_power_kw)", "shaft_power": "power unit missing (shaft_power_kw)"}
MIN_POINTS = 3


class CurveTableError(ValueError):
    """The table cannot be used as evidence; the message says why."""


def parse(text: str, configuration_id: str, source: str = "curve table",
          provenance: DataProvenance = DataProvenance.USER_PROVIDED) -> tuple[list[PerformanceCurve], list[str]]:
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    if len(lines) < 2:
        raise CurveTableError("no header and data rows found")
    rows = list(csv.reader(io.StringIO("\n".join(lines))))
    header = [h.strip().lower() for h in rows[0]]
    bad = [f"'{h}': {AMBIGUOUS[h]}" for h in header if h in AMBIGUOUS]
    unknown = [h for h in header if h not in FLOW and h not in VALUES and h not in AMBIGUOUS]
    if bad or unknown:
        raise CurveTableError("; ".join(bad + [f"unknown column '{h}' (allowed: {', '.join([*FLOW, *VALUES])})"
                                               for h in unknown]))
    flows = [h for h in header if h in FLOW]
    if len(flows) != 1:
        raise CurveTableError("exactly one flow column is required (q_m3h, q_l_s, q_gpm_us or q_gpm_imp)")
    fcol = header.index(flows[0])
    kinds = [VALUES[h][0] for h in header if h in VALUES]
    if len(kinds) != len(set(kinds)):
        raise CurveTableError("the same quantity appears in two columns (e.g. head_m and head_ft)")

    def num(cell: str, r: int, col: str) -> Optional[float]:
        cell = cell.strip()
        if not cell:
            return None
        try:
            return float(cell)
        except ValueError:
            raise CurveTableError(f"row {r}: '{cell}' in column '{col}' is not a number") from None

    q_all: list[float] = []
    cols: dict[str, list[tuple[float, float]]] = {h: [] for h in header if h in VALUES}
    for r, row in enumerate(rows[1:], start=2):
        row = row + [""] * (len(header) - len(row))
        q = num(row[fcol], r, flows[0])
        if q is None:
            raise CurveTableError(f"row {r}: flow is blank")
        q *= FLOW[flows[0]]
        q_all.append(q)
        for h in cols:
            v = num(row[header.index(h)], r, h)
            if v is not None:
                cols[h].append((q, v * VALUES[h][1]))
    if any(b <= a for a, b in zip(q_all, q_all[1:])):
        raise CurveTableError("flow values must strictly increase down the table")

    curves: list[PerformanceCurve] = []
    warnings: list[str] = []
    for h, pts in cols.items():
        kind = VALUES[h][0]
        if not pts:
            continue
        if len(pts) < MIN_POINTS:
            raise CurveTableError(f"{kind}: {len(pts)} point(s); at least {MIN_POINTS} are needed")
        qs, ys = [p[0] for p in pts], [p[1] for p in pts]
        if kind == "efficiency" and not all(0 < y <= 1 for y in ys):
            raise CurveTableError("efficiency must be a fraction in (0, 1]; use efficiency_pct for percent")
        if kind in ("head", "npshr", "shaft_power") and not all(y > 0 for y in ys):
            raise CurveTableError(f"{kind} values must be positive")
        if kind == "head" and any(b > a for a, b in zip(ys, ys[1:])):
            warnings.append("head rises with flow somewhere in the table (unstable region?) — check the source")
        if kind == "npshr" and any(b < a for a, b in zip(ys, ys[1:])):
            warnings.append("NPSHr falls with flow somewhere in the table — unusual; check the source")
        ev = EvidenceReference(source_type="user_input", document_title=Path(source).name, file_or_url=source,
                               excerpt=f"column {h}: {len(pts)} points, Q {qs[0]:g}–{qs[-1]:g} m3/h",
                               extraction_method=ExtractionMethod.DETERMINISTIC, provenance=provenance)
        curves.append(PerformanceCurve(configuration_id=configuration_id, kind=kind, q_points=qs, y_points=ys,
                                       q_min_valid=qs[0], q_max_valid=qs[-1], evidence=[ev]))
    if not any(c.kind == "head" for c in curves):
        raise CurveTableError("a head column is required")
    return curves, warnings


def load(path: str, configuration_id: str,
         provenance: DataProvenance = DataProvenance.USER_PROVIDED) -> tuple[list[PerformanceCurve], list[str]]:
    p = _resolve_csv(path)   # same folder confinement as every other document
    return parse(p.read_text(encoding="utf-8-sig"), configuration_id, source=path, provenance=provenance)


def _resolve_csv(path: str) -> Path:
    """docs.resolve allows document types only; apply the same folder rule to a .csv table."""
    from equiva.agents.docs import DocumentAccessDenied, REPO_ROOT, allowed_roots

    p = Path(path)
    p = (p if p.is_absolute() else REPO_ROOT / p).resolve()
    if p.suffix.lower() != ".csv":
        raise DocumentAccessDenied("curve table must be a .csv file")
    if not any(p.is_relative_to(r) for r in allowed_roots()):
        raise DocumentAccessDenied("curve table is outside the allowed folders (data/, uploads/, EQUIVA_DOC_ROOTS)")
    return p
