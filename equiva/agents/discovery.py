"""Agent 2 — Equipment Discovery. OWNER: Mahak.

Searches the curated catalogue with BROAD filters (it is a shortlist, not a verdict — engineering verifies).
Every candidate comes back with match reasons AND shortfalls; nothing is silently dropped. Manufacturer,
distributor/supplier and the exact configuration are kept distinct; curves stay locked to their configuration.
"""
from __future__ import annotations

from typing import Optional

from equiva.agents.catalogue import load_catalogue, load_vendors, to_configuration
from equiva.schemas import Requirement


def _req(reqs: list[Requirement], key: str):
    for r in reqs:
        if r.key == key:
            return r
    return None


def _head_at(entry: dict, q: float) -> Optional[float]:
    for c in entry.get("curves", []):
        if c["kind"] == "head" and c.get("poly_coeffs") and c["q_min_valid"] <= q <= c["q_max_valid"]:
            return sum(co * q ** i for i, co in enumerate(c["poly_coeffs"]))
    return None


def discover(requirements: list[Requirement], catalogue_path: Optional[str] = None,
             head_tolerance: float = 0.10) -> dict:
    vendors = {v.id: v for v in load_vendors()}
    flow = _req(requirements, "duty_flow")
    head = _req(requirements, "duty_head")
    volt = _req(requirements, "voltage")
    freq = _req(requirements, "frequency")
    out, shortlisted = [], []
    for e in load_catalogue(catalogue_path):
        reasons, shortfalls = [], []
        has_head = any(c["kind"] == "head" for c in e.get("curves", []))
        if not has_head:
            shortfalls.append("No verified head curve - cannot be verified (INSUFFICIENT_EVIDENCE)")
        if flow and isinstance(flow.value, (int, float)) and head and isinstance(head.value, (int, float)):
            h = _head_at(e, float(flow.value))
            if h is None:
                shortfalls.append(f"Design flow {flow.value} m3/h is outside the verified curve range")
            elif abs(h - head.value) / head.value <= head_tolerance:
                reasons.append(f"Nominal duty: {h:.1f} m at {flow.value:g} m3/h vs required {head.value:g} m "
                               f"(within ±{head_tolerance:.0%}; screening only - off-design not yet checked)")
            else:
                shortfalls.append(f"Nominal duty mismatch: {h:.1f} m at {flow.value:g} m3/h vs required {head.value:g} m")
        if freq and isinstance(freq.value, (int, float)) and e.get("frequency_hz") is not None:
            (reasons if e["frequency_hz"] == freq.value else shortfalls).append(
                f"Frequency {e['frequency_hz']:g} Hz vs required {freq.value:g} Hz")
        if volt and isinstance(volt.value, (int, float)) and e.get("voltage_v") is not None:
            (reasons if e["voltage_v"] == volt.value else shortfalls).append(
                f"Voltage {e['voltage_v']:g} V vs required {volt.value:g} V")
        dists = [vendors[d].model_dump(mode="json") for d in e.get("distributors", []) if d in vendors]
        item = {"configuration_id": e["id"], "manufacturer": e["manufacturer"], "model": e["model"],
                "configuration_code": e["configuration_code"], "datasheet": e.get("datasheet"),
                "suppliers": dists, "match_reasons": reasons, "shortfalls": shortfalls,
                "shortlisted": not shortfalls, "provenance": e.get("provenance", "SYNTHETIC_DEMO"),
                "configuration": to_configuration(e).model_dump(mode="json")}
        out.append(item)
        if not shortfalls:
            shortlisted.append(e["id"])
    return {"candidates": out, "shortlisted": shortlisted,
            "note": "Discovery is a broad screen on nominal duty and supply. It does NOT establish engineering "
                    "compatibility - every shortlisted configuration must pass engineering verification."}
