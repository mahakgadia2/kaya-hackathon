"""Installed cost (spec §11): price + freight + taxes + engineering + modification + installation/commissioning
+ leveling plugs for excluded required scope. No double counting; unknown mandatory components stay unknown."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from equiva.schemas import CostBreakdown, ModificationPlan, QuoteRevision, ScopeInclusion

DEMO_DIR = Path(__file__).resolve().parents[2] / "data" / "demo"

GST_ASSUMPTION = ("Prices treated exclusive of GST; GST assumed recoverable as input tax credit and excluded from "
                  "installed cost (ENGINEERING_ASSUMPTION — confirm with finance)")


def load_plugs(path: Optional[str] = None) -> dict:
    p = Path(path) if path else DEMO_DIR / "scope_plugs.json"
    return json.loads(p.read_text(encoding="utf-8"))


def scope_status(quote: QuoteRevision, item: str) -> tuple[ScopeInclusion, Optional[int], Optional[str]]:
    """(inclusion, priced amount, condition text) for one scope item. Freight also reads quote.freight_inr."""
    line = next((s for s in quote.scope if s.item == item), None)
    if line is not None:
        return line.inclusion, line.amount_inr, line.condition_text
    if item == "freight" and quote.freight_inr is not None:
        return ScopeInclusion.INCLUDED, quote.freight_inr or None, None
    return ScopeInclusion.NOT_MENTIONED, None, None


def scope_costs(quote: QuoteRevision, plugs: dict) -> tuple[int, int, list[dict], list[str]]:
    """Returns (priced_extras, plug_total, plug_lines, assumptions) over the required scope.
    priced_extras = separately priced scope amounts (e.g. freight quoted as INR 5,000) — counted once."""
    priced, plug_total, lines, assumptions = 0, 0, [], []
    for item in plugs.get("required_scope", []):
        inc, amount, _ = scope_status(quote, item)
        if inc in (ScopeInclusion.INCLUDED, ScopeInclusion.QUALIFIED):
            priced += amount or 0
        else:
            plug = plugs["plugs"].get(item, {})
            amt = plug.get("amount_inr")
            if amt is None:
                assumptions.append(f"{item} {inc.value.lower()} and no plug value available")
                continue
            plug_total += amt
            lines.append({"item": item, "inclusion": inc.value, "plug_inr": amt, "basis": plug.get("basis", ""),
                          "provenance": "ENGINEERING_ASSUMPTION"})
            assumptions.append(f"{item} {inc.value.lower()} by vendor: plug INR {amt:,} added "
                               f"({plug.get('basis', 'assumption')}) — ENGINEERING_ASSUMPTION")
    return priced, plug_total, lines, assumptions


def installed_cost(quote: QuoteRevision, modification: Optional[ModificationPlan] = None,
                   installation_and_commissioning_inr: Optional[int] = None,
                   engineering_inr: Optional[int] = None, plugs: Optional[dict] = None) -> CostBreakdown:
    plugs = plugs if plugs is not None else load_plugs()
    assumptions: list[str] = []
    unknown: list[str] = []
    qty = quote.quantity
    if qty is None:
        qty = 1
        assumptions.append("Quantity not stated in the quote; 1 unit assumed")
    equipment = None if quote.unit_price_inr is None else quote.unit_price_inr * qty
    if equipment is None:
        unknown.append("equipment price")
    if quote.currency.upper() != "INR":
        unknown.append(f"currency conversion ({quote.currency} -> INR; no FX rate/source supplied)")
        equipment = None

    priced, plug_total, plug_lines, a = scope_costs(quote, plugs)
    assumptions += a
    freight = priced  # separately priced freight/scope amounts (0 when included in the price)

    tb = (quote.tax_basis or "").lower()
    if not tb:
        taxes = None
        unknown.append("tax basis (inclusive/exclusive of GST not stated)")
    elif "exclusive" in tb or "inclusive" in tb:
        taxes = 0
        assumptions.append(GST_ASSUMPTION if "exclusive" in tb else
                           "Price stated inclusive of GST; no separate tax added")
    else:
        taxes = None
        unknown.append(f"tax basis '{quote.tax_basis}' not interpretable")

    mod = None
    if modification is not None:
        mod = modification.cost_inr
        if mod is None:
            unknown.append("modification cost")
    if installation_and_commissioning_inr is None:
        unknown.append("installation and commissioning cost")
    if engineering_inr is None:
        assumptions.append("No separate engineering cost supplied; not included")

    parts = [equipment, freight, taxes, engineering_inr or 0, mod if modification else 0,
             installation_and_commissioning_inr, plug_total]
    total = None if unknown else int(sum(p for p in parts if p is not None))
    return CostBreakdown(candidate_id=quote.candidate_id, equipment_inr=equipment, freight_inr=freight,
                         taxes_inr=taxes, engineering_inr=engineering_inr, modification_inr=mod,
                         installation_inr=installation_and_commissioning_inr, commissioning_inr=None,
                         plugs_inr=plug_total, installed_total_inr=total, unknown_components=unknown,
                         assumptions=assumptions + ([f"Plug lines: {plug_lines}"] if plug_lines else []))
