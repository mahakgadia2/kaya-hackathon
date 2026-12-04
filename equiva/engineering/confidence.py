"""Evidence-quality score per docs/EVIDENCE_RUBRIC.md. NOT a probability that the equipment will work."""
from __future__ import annotations

from dataclasses import dataclass, field

from equiva.schemas import DataProvenance

WEIGHTS = {
    "source_authority": 0.20,
    "completeness": 0.25,
    "extraction_verification": 0.15,
    "configuration_consistency": 0.15,
    "model_applicability": 0.15,
    "known_uncertainty": 0.10,
}


@dataclass
class EvidenceQuality:
    factors: dict[str, float]
    score: float
    requires_human_review: bool
    reasons: list[str] = field(default_factory=list)


def score(factors: dict[str, float], *, mandatory: bool = True, provenance: DataProvenance | None = None,
          near_threshold: bool = False) -> EvidenceQuality:
    f = {k: float(min(1.0, max(0.0, factors.get(k, 0.0)))) for k in WEIGHTS}
    reasons: list[str] = []
    if provenance == DataProvenance.SYNTHETIC_DEMO and f["source_authority"] > 0.5:
        f["source_authority"] = 0.5
        reasons.append("synthetic demo data: source authority capped at 0.5")
    s = round(sum(WEIGHTS[k] * f[k] for k in WEIGHTS), 3)
    review = False
    zeros = [k for k, v in f.items() if v == 0.0]
    if mandatory and zeros:
        review = True
        reasons.append("factor(s) at 0 on a mandatory result: " + ", ".join(zeros))
    if near_threshold:
        review = True
        reasons.append("result within 2% of a mandatory threshold")
    return EvidenceQuality(factors=f, score=s, requires_human_review=review, reasons=reasons)


def near(value: float, threshold: float, rel: float = 0.02) -> bool:
    return threshold != 0 and abs(value - threshold) / abs(threshold) < rel
