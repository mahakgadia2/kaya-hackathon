"""SHARED persistence layer (SQLite via SQLModel).

Design: each table keeps the columns we filter/join on, plus `payload` = the full Pydantic model from
equiva/schemas.py dumped to JSON. Read with `Model.model_validate(row.payload)`.
Revisions are explicit ints; quotes/requirements/configs are never edited in place — insert a new
revision and mark the old one `current=False`.

Ownership: shared. Additive changes only, via small PRs (see CLAUDE.md).
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator, Optional

from sqlalchemy import JSON, Column
from sqlmodel import Field, Session, SQLModel, create_engine

from equiva.schemas import new_id, utcnow

REPO_ROOT = Path(__file__).resolve().parent.parent


def _json_col() -> Any:
    return Field(default_factory=dict, sa_column=Column(JSON))


class Project(SQLModel, table=True):
    id: str = Field(default_factory=lambda: new_id("prj_"), primary_key=True)
    name: str
    description: str = ""
    sim_day: int = 0                       # simulated project clock (explicit /api/sim/advance)
    synthetic: bool = True
    created_at: datetime = Field(default_factory=utcnow)


class ProcurementCase(SQLModel, table=True):
    """EquipmentRequest — one equipment tag needing procurement/substitution."""
    id: str = Field(default_factory=lambda: new_id("case_"), primary_key=True)
    project_id: str = Field(foreign_key="project.id", index=True)
    equipment_tag: str
    title: str = ""
    reason: str = ""
    budget_inr: Optional[int] = None
    target_ready_day: Optional[int] = None
    state: str = "DRAFT"                   # schemas.WorkflowState
    requirements_revision: int = 0
    selected_candidate_id: Optional[str] = None
    original_equipment: dict = _json_col()  # schemas.OriginalEquipment
    system_model: dict = _json_col()        # schemas.ProjectSystemModel
    extras: dict = _json_col()              # project inputs: commercial_inputs, schedule, modification_inputs
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class Document(SQLModel, table=True):
    id: str = Field(default_factory=lambda: new_id("doc_"), primary_key=True)
    case_id: Optional[str] = Field(default=None, foreign_key="procurementcase.id", index=True)
    title: str
    kind: str = "spec"                     # spec | datasheet | drawing | schedule | nameplate | quote_attachment
    path: str                              # relative to repo root
    revision: str = "A"
    sha256: str = ""
    pages: int = 0
    provenance: str = "SYNTHETIC_DEMO"
    candidate_id: Optional[str] = None
    created_at: datetime = Field(default_factory=utcnow)


class RequirementRow(SQLModel, table=True):
    id: str = Field(primary_key=True)
    case_id: str = Field(foreign_key="procurementcase.id", index=True)
    key: str
    revision: int = 1
    current: bool = True
    payload: dict = _json_col()            # schemas.Requirement


class Candidate(SQLModel, table=True):
    id: str = Field(default_factory=lambda: new_id("cand_"), primary_key=True)
    case_id: str = Field(foreign_key="procurementcase.id", index=True)
    configuration_id: str
    configuration_revision: int = 1
    label: str = ""                        # "A (original)", "B", "C"
    is_original: bool = False
    classification: Optional[str] = None   # latest schemas.Classification
    payload: dict = _json_col()            # schemas.PumpConfiguration (current revision)
    history: list = Field(default_factory=list, sa_column=Column(JSON))  # previous config revisions
    extras: dict = _json_col()             # submittal review, distributors, datasheet paths, commercial results


class EngineeringResultRow(SQLModel, table=True):
    id: str = Field(default_factory=lambda: new_id("eng_"), primary_key=True)
    case_id: str = Field(foreign_key="procurementcase.id", index=True)
    candidate_id: str = Field(index=True)
    configuration_revision: int
    requirements_revision: int = 1
    modification_id: Optional[str] = None
    valid: bool = True
    invalidated_reason: Optional[str] = None
    payload: dict = _json_col()            # schemas.EngineeringResult
    created_at: datetime = Field(default_factory=utcnow)


class ModificationRow(SQLModel, table=True):
    id: str = Field(primary_key=True)
    case_id: str = Field(foreign_key="procurementcase.id", index=True)
    candidate_id: str
    type_id: str
    revision: int = 1
    applied: bool = False
    payload: dict = _json_col()            # schemas.ModificationPlan


class VendorRow(SQLModel, table=True):
    id: str = Field(primary_key=True)
    name: str
    payload: dict = _json_col()            # schemas.Vendor


class RFQ(SQLModel, table=True):
    id: str = Field(primary_key=True)      # human-readable, e.g. "RFQ-CHWP001-V2-001"
    case_id: str = Field(foreign_key="procurementcase.id", index=True)
    vendor_id: str
    candidate_id: Optional[str] = None
    kind: str = "rfq"                      # rfq | clarification | followup
    parent_rfq_id: Optional[str] = None
    status: str = "DRAFT"                  # schemas.RFQStatus
    deadline_day: Optional[int] = None
    followups_sent: int = 0
    max_followups: int = 2
    idempotency_key: str = ""
    payload: dict = _json_col()            # draft subject/body/questions
    created_at: datetime = Field(default_factory=utcnow)


class Message(SQLModel, table=True):
    id: str = Field(primary_key=True)
    rfq_id: Optional[str] = Field(default=None, index=True)
    direction: str                         # outbound | inbound
    processed: bool = False
    content_hash: str = ""                 # duplicate-reply detection
    payload: dict = _json_col()            # schemas.EmailMessage
    created_at: datetime = Field(default_factory=utcnow)


class QuoteRow(SQLModel, table=True):
    id: str = Field(primary_key=True)      # = QuoteRevision.id
    quote_id: str = Field(index=True)
    revision: int = 1
    current: bool = True
    case_id: str = Field(foreign_key="procurementcase.id", index=True)
    candidate_id: str
    vendor_id: str
    payload: dict = _json_col()            # schemas.QuoteRevision


class ApprovalRow(SQLModel, table=True):
    id: str = Field(primary_key=True)
    case_id: str = Field(foreign_key="procurementcase.id", index=True)
    kind: str
    decision: str
    candidate_id: Optional[str] = None
    payload: dict = _json_col()            # schemas.ApprovalRecord
    created_at: datetime = Field(default_factory=utcnow)


class PurchaseOrder(SQLModel, table=True):
    id: str = Field(default_factory=lambda: new_id("PO-SIM-"), primary_key=True)
    case_id: str = Field(foreign_key="procurementcase.id", index=True)
    candidate_id: str
    quote_revision_id: str
    status: str = "DRAFT"                  # DRAFT | RELEASED_SIMULATED | VOIDED
    payload: dict = _json_col()
    created_at: datetime = Field(default_factory=utcnow)


class AgentExecutionLog(SQLModel, table=True):
    id: str = Field(default_factory=lambda: new_id("log_"), primary_key=True)
    case_id: Optional[str] = Field(default=None, index=True)
    agent: str                             # spec_intel | discovery | engineering | sourcing | commercial | amber_standin
    tool: str
    model_used: Optional[str] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    latency_ms: Optional[float] = None
    cost_note: Optional[str] = None
    status: str = "OK"
    summary: str = ""
    detail: dict = _json_col()
    created_at: datetime = Field(default_factory=utcnow)


class AuditEvent(SQLModel, table=True):
    id: str = Field(default_factory=lambda: new_id("aud_"), primary_key=True)
    case_id: Optional[str] = Field(default=None, index=True)
    actor: str
    role: str
    action: str
    detail: dict = _json_col()
    created_at: datetime = Field(default_factory=utcnow)


class Notification(SQLModel, table=True):
    id: str = Field(default_factory=lambda: new_id("ntf_"), primary_key=True)
    case_id: Optional[str] = Field(default=None, index=True)
    role: str                              # who should see it
    message: str
    read: bool = False
    created_at: datetime = Field(default_factory=utcnow)


# --------------------------------------------------------------------------- engine

def db_path() -> Path:
    return REPO_ROOT / os.environ.get("EQUIVA_DB", "equiva.db")


_engine = None


def get_engine(url: Optional[str] = None):
    """Pass url="sqlite://" in tests for an in-memory DB."""
    global _engine
    if url is not None:
        from sqlalchemy.pool import StaticPool
        eng = create_engine(url, connect_args={"check_same_thread": False}, poolclass=StaticPool)
        SQLModel.metadata.create_all(eng)
        return eng
    if _engine is None:
        _engine = create_engine(f"sqlite:///{db_path()}", connect_args={"check_same_thread": False})
        SQLModel.metadata.create_all(_engine)
    return _engine


def set_engine(engine) -> None:
    """Tests use this to point the whole app at an in-memory DB."""
    global _engine
    _engine = engine


@contextmanager
def session() -> Iterator[Session]:
    with Session(get_engine(), expire_on_commit=False) as s:
        yield s


def audit(s: Session, action: str, actor: str = "system", role: str = "AGENT",
          case_id: Optional[str] = None, **detail: Any) -> None:
    s.add(AuditEvent(case_id=case_id, actor=actor, role=role, action=action, detail=detail))
