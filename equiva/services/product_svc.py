"""Spec, submittal, nameplate, discovery, sourcing and dossier tools (Agents 1, 2, 4 + reports).
OWNER: Mahak. Split into more modules freely; keep these names/signatures (MCP + REST depend on them).
"""
from __future__ import annotations

from typing import Optional

from equiva.schemas import EngineeringResult, Requirement, ToolResponse
from equiva.services._common import stub


# ---- Agent 1: Specification intelligence ----------------------------------------------------------
def extract_requirements(document_path: str, document_revision: Optional[str] = None) -> ToolResponse:
    """PDF -> result = {"requirements": [Requirement...], "ambiguities": [...], "conflicts": [...]}.
    Every requirement carries EvidenceReference(page, excerpt). Ambiguities are flagged, never resolved."""
    return stub("extract_requirements")


def review_submittal(requirements: list[Requirement], datasheet_path: str,
                     configuration_id: Optional[str] = None,
                     declared_deviations: Optional[list[str]] = None) -> ToolResponse:
    """Line-by-line COMPLIES / DEVIATES / MISSING with spec_evidence AND submittal_evidence.
    result = {"lines": [Check...], "extracted_values": {key: value}}"""
    return stub("review_submittal", candidate_id=configuration_id)


def read_nameplate(image_path: str, equipment_tag: Optional[str] = None) -> ToolResponse:
    """Photo -> result = OriginalEquipment (per-field confidence; low confidence -> needs_review)."""
    return stub("read_nameplate")


# ---- Agent 2: Equipment discovery -----------------------------------------------------------------
def discover_candidates(requirements: list[Requirement], catalogue_path: Optional[str] = None) -> ToolResponse:
    """result = {"candidates": [{configuration: PumpConfiguration, match_reasons: [...],
    shortfalls: [...], distributors: [...]}], "rejected": [...]}"""
    return stub("discover_candidates")


# ---- Agent 4: Sourcing (stateful: uses the DB) -----------------------------------------------------
def discover_vendors(configuration_ids: list[str]) -> ToolResponse:
    """Suppliers able to supply the given configurations, distinguishing manufacturer / distributor / supplier.
    Never guesses contact details; synthetic vendors are labelled. result = {"vendors": [Vendor...]}"""
    return stub("discover_vendors")


def generate_rfq(case_id: str, vendor_id: str, candidate_id: str) -> ToolResponse:
    """Creates an RFQ in DRAFT (needs human approval before sending). result = {"rfq_id", "subject", "body"}"""
    return stub("generate_rfq", candidate_id=candidate_id)


def process_supplier_reply(message_id: str) -> ToolResponse:
    """Parse an inbound message (untrusted) -> QuoteRevision; detects missing fields, contradictions,
    duplicates and injection attempts. Triggers reverification if configuration changed."""
    return stub("process_supplier_reply")


def generate_technical_clarification(case_id: str, candidate_id: str,
                                     engineering_result: EngineeringResult) -> ToolResponse:
    """Targeted questions from FAIL/UNKNOWN checks (e.g. NPSHr missing, orientation deviation)."""
    return stub("generate_technical_clarification", candidate_id=candidate_id)


# ---- Reports --------------------------------------------------------------------------------------
def generate_substitution_dossier(case_id: str, candidate_id: str) -> ToolResponse:
    """result = full dossier JSON; HTML available at /api/cases/{case_id}/dossier.html"""
    return stub("generate_substitution_dossier", candidate_id=candidate_id)
