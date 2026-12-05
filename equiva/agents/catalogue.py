"""Catalogue + vendor loading (verified/curated records). Turns catalogue JSON into locked PumpConfiguration models."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Optional

from equiva.config import DEMO_DIR
from equiva.schemas import (DataProvenance, EvidenceReference, ExtractionMethod, PerformanceCurve, PumpConfiguration,
                            Vendor, VerificationStatus)


def _strip(d: dict) -> dict:
    return {k: v for k, v in d.items() if not k.startswith("_")}


@lru_cache(maxsize=8)
def _raw(path: str) -> dict:
    from equiva.agents.docs import resolve  # confines reads to the allowed document folders
    return json.loads(resolve(path).read_text(encoding="utf-8"))


def load_catalogue(path: Optional[str] = None) -> list[dict]:
    """Returns raw entries (with 'datasheet' and 'distributors' kept)."""
    return _raw(str(path or DEMO_DIR / "catalogue.json"))["configurations"]


def to_configuration(entry: dict) -> PumpConfiguration:
    e = _strip(dict(entry))
    prov = DataProvenance(e.get("provenance", "SYNTHETIC_DEMO"))
    ev = EvidenceReference(source_type="catalogue", document_title="Equiva demo catalogue (synthetic)",
                           file_or_url="data/demo/catalogue.json", excerpt=f"configurations[id={e['id']}]",
                           extraction_method=ExtractionMethod.DETERMINISTIC,
                           verification_status=VerificationStatus.UNVERIFIED, provenance=prov)
    curves = []
    for i, c in enumerate(e.get("curves", [])):
        curves.append(PerformanceCurve(configuration_id=e["id"], speed_rpm=e.get("speed_rpm"),
                                       impeller_mm=e.get("impeller_mm"), frequency_hz=e.get("frequency_hz"),
                                       evidence=[ev.model_copy(update={"excerpt": f"configurations[id={e['id']}].curves[{i}]"})],
                                       **_strip(c)))
    cfg = {k: v for k, v in e.items() if k not in ("datasheet", "distributors", "curves")}
    if cfg.get("footprint_mm"):
        cfg["footprint_mm"] = tuple(cfg["footprint_mm"])
    return PumpConfiguration(curves=curves, evidence=[ev], **cfg)


def get_entry(config_id: str, path: Optional[str] = None) -> dict:
    for e in load_catalogue(path):
        if e["id"] == config_id:
            return e
    raise KeyError(config_id)


def load_vendors(path: Optional[str] = None) -> list[Vendor]:
    raw = _raw(str(path or DEMO_DIR / "vendors.json"))["vendors"]
    return [Vendor(**_strip(v)) for v in raw]
