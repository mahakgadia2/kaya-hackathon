"""Equipment classes Equiva can screen. OWNER: Udityt0989.

Adding a class = subclass EquipmentClass (base.py) with its spec fields, scenarios, deterministic checks, repair
library and UNKNOWN list, then register it here. Anything not registered is OUT_OF_SCOPE (handed to a human).
"""
from __future__ import annotations

from equiva.engineering.equipment.base import EquipmentClass
from equiva.engineering.equipment.pump import CentrifugalPump
from equiva.engineering.equipment.switchgear import SWITCHGEAR

CLASSES: dict[str, EquipmentClass] = {c.id: c for c in (CentrifugalPump(), SWITCHGEAR)}


def get_class(class_id: str) -> EquipmentClass:
    try:
        return CLASSES[class_id]
    except KeyError:
        raise ValueError(f"unknown equipment class {class_id!r}; known: {sorted(CLASSES)}") from None


__all__ = ["CLASSES", "EquipmentClass", "get_class"]
