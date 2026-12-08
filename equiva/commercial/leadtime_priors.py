"""Market lead-time priors by equipment category (T6), from cited public reports in data/leadtime_priors.json.

A prior gives P10/P50/P90 delivery weeks from order and the chance of delivery within a target. Each number carries
its provenance:
- REAL_SOURCE: the one figure quoted word for word from the cited page (an average read as a median, or an
  "up to" figure read as P90; the file says which).
- ENGINEERING_ASSUMPTION: the other two percentiles, from an assumed lognormal spread (P90/P50 = P50/P10 = 1.4).
A category with no cited source has no prior (available = False). Its lead time stays unknown, never guessed.
OWNER: Udityt0989.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Optional

import numpy as np

PRIORS_PATH = Path(__file__).resolve().parents[2] / "data" / "leadtime_priors.json"
Z90 = 1.2815515655446004      # standard normal 90th percentile
REAL = "REAL_SOURCE"
ASSUMED = "ENGINEERING_ASSUMPTION"


class PriorError(ValueError):
    pass


def load_priors(path: Optional[str] = None) -> dict:
    return json.loads(Path(path or PRIORS_PATH).read_text(encoding="utf-8"))


def categories(priors: Optional[dict] = None) -> list[str]:
    return sorted((priors or load_priors())["categories"])


def resolve_category(category: str, priors: dict) -> tuple[str, dict]:
    """The category's key and entry. `category` may be a key or an equipment class id it applies to."""
    key = (category or "").strip().lower()
    cats = priors["categories"]
    if key in cats:
        return key, cats[key]
    for k, v in cats.items():
        if key in (v.get("applies_to") or []):
            return k, v
    raise PriorError(f"no lead-time prior category {category!r}; known: {', '.join(sorted(cats))}")


def _sigma(priors: dict) -> float:
    return math.log(float(priors["spread"]["p90_over_p50"])) / Z90


def percentiles(category: str, priors: Optional[dict] = None) -> dict:
    """P10/P50/P90 weeks with per-percentile provenance, the source and the exact quote."""
    priors = priors or load_priors()
    key, e = resolve_category(category, priors)
    r = float(priors["spread"]["p90_over_p50"])
    out = {"category": key, "label": e.get("label", key), "available": False,
           "p10_weeks": None, "p50_weeks": None, "p90_weeks": None, "provenance": {},
           "source": None, "quote": e.get("quote"), "applicability": e.get("applicability"),
           "spread": priors["spread"], "retrieved": priors.get("retrieved"), "fallback": e.get("fallback")}
    if e.get("source"):
        out["source"] = {"id": e["source"], **priors["sources"][e["source"]]}
    if e.get("p50_weeks") is not None:
        p50 = float(e["p50_weeks"])
        out.update(p50_weeks=p50, p10_weeks=round(p50 / r, 1), p90_weeks=round(p50 * r, 1), available=True,
                   provenance={"p50": e.get("p50_provenance", ASSUMED), "p10": ASSUMED, "p90": ASSUMED})
    elif e.get("p90_weeks") is not None:
        p90 = float(e["p90_weeks"])
        p50 = p90 / r
        out.update(p90_weeks=p90, p50_weeks=round(p50, 1), p10_weeks=round(p50 / r, 1), available=True,
                   provenance={"p90": e.get("p90_provenance", ASSUMED), "p50": ASSUMED, "p10": ASSUMED})
    return out


def _median(pct: dict) -> float:
    # The unrounded median: P50 as given, or P90 / ratio when only P90 is sourced.
    r = float(pct["spread"]["p90_over_p50"])
    return pct["p50_weeks"] if pct["provenance"].get("p50") == REAL else pct["p90_weeks"] / r


def prob_within(weeks: float, pct: dict) -> Optional[float]:
    """P(delivery <= weeks) under the prior's lognormal spread (an ENGINEERING_ASSUMPTION)."""
    if not pct.get("available") or weeks is None:
        return None
    if weeks <= 0:
        return 0.0
    sigma = math.log(float(pct["spread"]["p90_over_p50"])) / Z90
    z = (math.log(weeks) - math.log(_median(pct))) / sigma
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def sample_days(pct: dict, rng: np.random.Generator, n: int) -> np.ndarray:
    """Delivery days from order, drawn from the prior (lognormal)."""
    if not pct.get("available"):
        raise PriorError(f"no lead-time prior for {pct.get('category')}: {pct.get('fallback') or 'no source'}")
    sigma = math.log(float(pct["spread"]["p90_over_p50"])) / Z90
    return rng.lognormal(math.log(_median(pct) * 7.0), sigma, n)


def has_real_figure(pct: dict) -> bool:
    return REAL in (pct.get("provenance") or {}).values()


def describe(pct: dict) -> str:
    """One plain line naming the source and which number is sourced and which is assumed."""
    if not pct.get("available"):
        return f"No market lead-time prior for {pct['label']}: {pct.get('fallback') or 'no cited source'}"
    src = pct.get("source") or {}
    sourced = [k.upper() for k, v in pct["provenance"].items() if v == REAL]
    return (f"Market prior for {pct['label']}: P10/P50/P90 {pct['p10_weeks']:g}/{pct['p50_weeks']:g}/"
            f"{pct['p90_weeks']:g} weeks from order. {', '.join(sourced) or 'None'} from {src.get('publisher', '?')} "
            f"({src.get('published', '?')}, {src.get('url', '')}); the rest is an ENGINEERING_ASSUMPTION spread.")


def check_quote(quote_weeks_max: Optional[float], pct: dict) -> Optional[str]:
    """A quote shorter than the cited market's P10 is worth checking (stock, a factory slot, or an error).
    Only raised when the prior rests on a real figure; never changes the forecast or a verdict."""
    if quote_weeks_max is None or not pct.get("available") or not has_real_figure(pct):
        return None
    if quote_weeks_max < pct["p10_weeks"]:
        return (f"Quoted lead time (at most {quote_weeks_max:.1f} weeks) is shorter than the market P10 for "
                f"{pct['label']} ({pct['p10_weeks']:g} weeks). Ask the supplier to confirm stock or a factory slot "
                "in writing (a hold) before relying on it.")
    return None
