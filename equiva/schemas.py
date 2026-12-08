"""SHARED CONTRACT — Pydantic models every specialist uses for input and output.

Ownership: shared. Change only through small, additive PRs announced to the other teammate
(see CLAUDE.md). Never rename or remove a field without agreement: REST, MCP, DB and UI all
depend on these shapes.

Unit conventions (unless a field name says otherwise):
  flow           m3/h          head        m
  pressure       kPa (absolute when the name ends in _abs_kpa)
  power          kW            speed       rpm
  temperature    degC          length      mm (geometry) / m (pipe runs)
  money          INR (integer rupees unless a currency field says otherwise)
  time           project day numbers (int, relative to Project.day_zero) or ISO datetimes
System resistance coefficient K is ALWAYS paired with `k_flow_unit` (H[m] = K * Q^2, Q in that unit).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


def new_id(prefix: str = "") -> str:
    return f"{prefix}{uuid.uuid4().hex[:12]}"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------- enums

class CheckStatus(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    UNKNOWN = "UNKNOWN"  # missing/contradictory evidence OR analysis not implemented. Never a pass.


class ComplianceStatus(str, Enum):
    """Submittal-vs-spec line status (spec & submittal compliance specialist)."""
    COMPLIES = "COMPLIES"
    DEVIATES = "DEVIATES"
    MISSING = "MISSING"


class Classification(str, Enum):
    DIRECT_EQUIVALENT = "DIRECT_EQUIVALENT"
    CONDITIONAL_EQUIVALENT = "CONDITIONAL_EQUIVALENT"
    INCOMPATIBLE = "INCOMPATIBLE"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class WorkflowState(str, Enum):
    DRAFT = "DRAFT"
    REQUIREMENTS_PENDING = "REQUIREMENTS_PENDING"
    SOURCING = "SOURCING"
    QUOTATIONS_RECEIVED = "QUOTATIONS_RECEIVED"
    ENGINEERING_REVIEW = "ENGINEERING_REVIEW"
    TECHNICAL_CLARIFICATION_REQUIRED = "TECHNICAL_CLARIFICATION_REQUIRED"
    CONDITIONAL_RECOMMENDATION = "CONDITIONAL_RECOMMENDATION"
    TECHNICALLY_APPROVED = "TECHNICALLY_APPROVED"
    MANAGER_APPROVAL_PENDING = "MANAGER_APPROVAL_PENDING"
    COMMERCIALLY_APPROVED = "COMMERCIALLY_APPROVED"
    PROCUREMENT_REVIEW = "PROCUREMENT_REVIEW"
    PO_DRAFTED = "PO_DRAFTED"
    READY_FOR_RELEASE = "READY_FOR_RELEASE"
    ORDERED_SIMULATED = "ORDERED_SIMULATED"
    RETURNED_FOR_REVISION = "RETURNED_FOR_REVISION"
    REJECTED = "REJECTED"


class DataProvenance(str, Enum):
    REAL_SOURCE = "REAL_SOURCE"
    USER_PROVIDED = "USER_PROVIDED"
    ENGINEERING_ASSUMPTION = "ENGINEERING_ASSUMPTION"
    SYNTHETIC_DEMO = "SYNTHETIC_DEMO"


class ExtractionMethod(str, Enum):
    LLM = "LLM"                  # live model call (model name recorded in AgentExecutionLog)
    FIXTURE = "FIXTURE"          # pre-recorded / rule-based fallback — must be labelled in UI
    MANUAL = "MANUAL"            # typed by a user
    DETERMINISTIC = "DETERMINISTIC"  # parsed by code (e.g. JSON catalogue, regex)
    CALCULATED = "CALCULATED"    # produced by an engineering/commercial function


class VerificationStatus(str, Enum):
    UNVERIFIED = "UNVERIFIED"
    HUMAN_VERIFIED = "HUMAN_VERIFIED"
    CROSS_CHECKED = "CROSS_CHECKED"   # e.g. two sources agree
    CONFLICTING = "CONFLICTING"


class AvailabilityKind(str, Enum):
    """Spec §10.6 — never collapse these into one 'delivery date'."""
    CATALOGUE_LISTED = "CATALOGUE_LISTED"
    SUPPLIER_REPORTED_STOCK = "SUPPLIER_REPORTED_STOCK"
    BUILD_TO_ORDER = "BUILD_TO_ORDER"
    QUOTED_LEAD_TIME = "QUOTED_LEAD_TIME"
    CONFIRMED_ORDER_COMMITMENT = "CONFIRMED_ORDER_COMMITMENT"
    ESTIMATED_DELIVERY = "ESTIMATED_DELIVERY"
    ACTUAL_DELIVERY = "ACTUAL_DELIVERY"
    UNKNOWN = "UNKNOWN"


class ScopeInclusion(str, Enum):
    INCLUDED = "INCLUDED"
    EXCLUDED = "EXCLUDED"
    QUALIFIED = "QUALIFIED"   # included "subject to" something
    NOT_MENTIONED = "NOT_MENTIONED"


class ApprovalKind(str, Enum):
    TECHNICAL = "TECHNICAL"
    COMMERCIAL = "COMMERCIAL"
    PROCUREMENT = "PROCUREMENT"
    MODIFICATION = "MODIFICATION"
    ENGINEERING_CLEARANCE = "ENGINEERING_CLEARANCE"  # human sign-off on an UNKNOWN/unsupported check


class ApprovalDecision(str, Enum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    RETURNED_FOR_REVISION = "RETURNED_FOR_REVISION"
    VOIDED = "VOIDED"   # invalidated by a later material change


class Role(str, Enum):
    ENGINEER = "ENGINEER"
    MANAGER = "MANAGER"
    PROCUREMENT = "PROCUREMENT"
    AGENT = "AGENT"


class ToolStatus(str, Enum):
    OK = "OK"
    PARTIAL = "PARTIAL"          # result usable but has UNKNOWNs / missing info
    NEEDS_HUMAN = "NEEDS_HUMAN"  # cannot decide; escalate
    ERROR = "ERROR"
    STUB = "STUB"                # not implemented yet (development only)


# --------------------------------------------------------------------------- evidence

class EvidenceReference(BaseModel):
    """Spec §13. Every extracted parameter and calculated finding points at one or more of these."""
    source_id: str = Field(default_factory=lambda: new_id("ev_"))
    source_type: Literal["document", "datasheet", "email", "image", "catalogue", "url",
                         "calculation", "assumption", "user_input"] = "document"
    document_title: str = ""
    file_or_url: str = ""
    page: Optional[int] = None
    section: Optional[str] = None
    excerpt: Optional[str] = None          # exact quoted text or structured-data path (e.g. "curve.points[3]")
    document_revision: Optional[str] = None
    extraction_method: ExtractionMethod = ExtractionMethod.DETERMINISTIC
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED
    provenance: DataProvenance = DataProvenance.SYNTHETIC_DEMO


# --------------------------------------------------------------------------- requirements

class Requirement(BaseModel):
    id: str = Field(default_factory=lambda: new_id("req_"))
    key: str                                # canonical key, e.g. "duty_flow", "voltage", "flange_standard"
    label: str = ""
    value: Optional[float | str] = None
    unit: Optional[str] = None              # canonical unit after normalisation (see module docstring)
    original_text: Optional[str] = None     # as written in the source, e.g. "440 GPM"
    tolerance_minus: Optional[float] = None
    tolerance_plus: Optional[float] = None
    mandatory: bool = True
    ambiguity: Optional[str] = None         # e.g. "GPM: US or Imperial not stated" -> needs clarification
    conflict: Optional[str] = None          # e.g. "Rev A says 415 V, Rev B says 400 V"
    evidence: list[EvidenceReference] = Field(default_factory=list)
    revision: int = 1


class OperatingScenario(BaseModel):
    id: str = Field(default_factory=lambda: new_id("scn_"))
    name: str                               # "Low resistance" / "Nominal" / "High resistance"
    k_system: float                         # H = h_static + k_system * Q^2
    k_flow_unit: Literal["m3/h", "m3/s", "L/s"] = "m3/h"
    h_static_m: float = 0.0                 # closed loop -> 0
    q_min: float                            # allowed operating flow range (m3/h)
    q_max: float
    annual_hours: Optional[float] = None    # for lifecycle energy
    mandatory: bool = True
    evidence: list[EvidenceReference] = Field(default_factory=list)


class SuctionConditions(BaseModel):
    p_suction_abs_kpa: Optional[float] = None   # at pump suction datum
    fluid_temp_c: Optional[float] = None
    p_vapor_kpa: Optional[float] = None         # if None, engineering may compute from temp (state the method)
    density_kg_m3: Optional[float] = None
    suction_pipe_id_mm: Optional[float] = None
    required_npsh_margin_m: Optional[float] = None      # project or manufacturer criterion; NO universal default
    required_npsh_margin_ratio: Optional[float] = None
    evidence: list[EvidenceReference] = Field(default_factory=list)


class ProjectSystemModel(BaseModel):
    """Everything engineering needs about the installed system."""
    scenarios: list[OperatingScenario]
    suction: SuctionConditions = Field(default_factory=SuctionConditions)
    requirements: list[Requirement] = Field(default_factory=list)   # interface + electrical + mechanical
    static_pressure_kpa: Optional[float] = None   # system pressurisation for casing-pressure check
    discharge_pipe_id_mm: Optional[float] = None


# --------------------------------------------------------------------------- equipment

class PerformanceCurve(BaseModel):
    """Locked to ONE exact configuration (spec §13). Never mix curves across configurations."""
    id: str = Field(default_factory=lambda: new_id("crv_"))
    configuration_id: str
    kind: Literal["head", "efficiency", "npshr", "shaft_power"]
    # Either tabulated points (preferred for real data) or an analytic polynomial for synthetic fixtures.
    q_points: list[float] = Field(default_factory=list)        # m3/h
    y_points: list[float] = Field(default_factory=list)        # m | fraction 0-1 | m | kW
    poly_coeffs: Optional[list[float]] = None                  # y = c0 + c1*Q + c2*Q^2 ... (Q in m3/h)
    q_min_valid: float                                         # verified domain — NEVER extrapolate outside
    q_max_valid: float
    speed_rpm: Optional[float] = None
    impeller_mm: Optional[float] = None
    frequency_hz: Optional[float] = None
    test_fluid: Optional[str] = "water"
    evidence: list[EvidenceReference] = Field(default_factory=list)


class PumpConfiguration(BaseModel):
    id: str
    manufacturer: str                       # who makes it (synthetic names carry "[SYNTHETIC]")
    model: str
    configuration_code: str                 # exact orderable config (impeller/speed/motor/orientation)
    revision: int = 1
    speed_rpm: Optional[float] = None
    impeller_mm: Optional[float] = None
    motor_kw: Optional[float] = None        # rated continuous shaft output
    motor_service_factor: Optional[float] = None
    motor_efficiency: Optional[float] = None
    voltage_v: Optional[float] = None
    frequency_hz: Optional[float] = None
    phases: Optional[int] = None
    full_load_current_a: Optional[float] = None
    suction_size_dn: Optional[int] = None
    discharge_size_dn: Optional[int] = None
    discharge_orientation: Optional[str] = None   # e.g. "top-vertical", "side-horizontal"
    flange_standard: Optional[str] = None
    flange_pressure_class: Optional[str] = None   # e.g. "PN16"
    max_casing_pressure_kpa: Optional[float] = None
    shutoff_head_m: Optional[float] = None
    max_fluid_temp_c: Optional[float] = None
    min_fluid_temp_c: Optional[float] = None
    casing_material: Optional[str] = None
    impeller_material: Optional[str] = None
    footprint_mm: Optional[tuple[float, float]] = None
    weight_kg: Optional[float] = None
    mounting: Optional[str] = None
    curves: list[PerformanceCurve] = Field(default_factory=list)
    provenance: DataProvenance = DataProvenance.SYNTHETIC_DEMO
    evidence: list[EvidenceReference] = Field(default_factory=list)


class OriginalEquipment(BaseModel):
    """What is being replaced — from schedule, spec or a nameplate photo."""
    tag: str
    fields: dict[str, Any] = Field(default_factory=dict)            # manufacturer, model, kW, V, Hz, rpm, FLA...
    field_confidence: dict[str, float] = Field(default_factory=dict)
    needs_review: list[str] = Field(default_factory=list)
    evidence: list[EvidenceReference] = Field(default_factory=list)


# --------------------------------------------------------------------------- engineering results

class Check(BaseModel):
    """One row of the compliance matrix."""
    id: str = Field(default_factory=lambda: new_id("chk_"))
    requirement_key: str
    category: Literal["hydraulic", "suction", "motor", "electrical", "mechanical", "material",
                      "documentation", "unsupported"]
    scenario: Optional[str] = None
    status: CheckStatus
    compliance: Optional[ComplianceStatus] = None    # set by submittal review
    required: Optional[str] = None                   # human-readable requirement, e.g. "91-105 m3/h"
    observed: Optional[str] = None                   # e.g. "90.45 m3/h"
    margin: Optional[float] = None
    mandatory: bool = True
    message: str = ""
    spec_evidence: list[EvidenceReference] = Field(default_factory=list)
    submittal_evidence: list[EvidenceReference] = Field(default_factory=list)
    calc_evidence: list[EvidenceReference] = Field(default_factory=list)
    deviation_declared_by_vendor: Optional[bool] = None
    resolvable_by_modification: Optional[str] = None  # modification type id if one could fix it
    requires_human_review: bool = False


class OperatingPoint(BaseModel):
    scenario: str
    k_system: float
    q_m3h: Optional[float]                 # None when no valid intersection inside the curve domain
    h_m: Optional[float]
    status: CheckStatus
    note: str = ""
    n_intersections: int = 0


class EngineeringResult(BaseModel):
    candidate_id: str
    configuration_revision: int
    requirements_revision: int = 1
    modification_id: Optional[str] = None
    operating_points: list[OperatingPoint] = Field(default_factory=list)
    checks: list[Check] = Field(default_factory=list)
    classification: Classification
    calculated_values: dict[str, Any] = Field(default_factory=dict)
    unsupported_analyses: list[str] = Field(default_factory=list)
    valid: bool = True                      # set False when invalidated by a later change


class ModificationType(BaseModel):
    """Library entry (spec §9). Only implemented types may be evaluated."""
    id: str                                  # e.g. "discharge_spool"
    name: str
    implemented: bool
    applicability: str
    required_evidence: list[str]
    affected_parameters: list[str]
    dependencies: list[str]
    cost_inputs: list[str]
    lead_time_inputs: list[str]
    required_approvals: list[str]
    unsupported_analyses: list[str]


class SpoolGeometry(BaseModel):
    pipe_id_mm: float
    length_m: float
    roughness_mm: float = 0.045
    k_minor_sum: float = 0.0                 # dimensionless minor-loss coefficients (elbows, reducers)


class ModificationPlan(BaseModel):
    id: str = Field(default_factory=lambda: new_id("mod_"))
    candidate_id: str
    type_id: str
    revision: int = 1
    delta_k: Optional[float] = None          # added to every scenario's k_system (same k_flow_unit)
    k_flow_unit: str = "m3/h"
    geometry: Optional[SpoolGeometry] = None # if given, delta_k is DERIVED by Darcy-Weisbach
    cost_inr: Optional[int] = None
    extra_days: Optional[int] = None
    required_approvals: list[str] = Field(default_factory=list)
    unsupported_analyses: list[str] = Field(default_factory=list)
    provenance: DataProvenance = DataProvenance.ENGINEERING_ASSUMPTION
    evidence: list[EvidenceReference] = Field(default_factory=list)


# --------------------------------------------------------------------------- vendors, RFQs, quotes

class Vendor(BaseModel):
    id: str
    name: str
    role: Literal["manufacturer", "distributor", "supplier"]
    website: Optional[str] = None
    source_url: Optional[str] = None
    categories: list[str] = Field(default_factory=list)
    contact_email: Optional[str] = None      # NEVER guessed. Synthetic vendors use @demo.invalid
    service_area: list[str] = Field(default_factory=list)
    authorised_for: list[str] = Field(default_factory=list)   # manufacturer ids, only if evidenced
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED
    last_verified: Optional[str] = None
    provenance: DataProvenance = DataProvenance.SYNTHETIC_DEMO


class ScopeLine(BaseModel):
    """One scope item in a quote, for bid leveling."""
    item: str                                # canonical scope key, e.g. "freight", "commissioning", "baseplate"
    inclusion: ScopeInclusion
    amount_inr: Optional[int] = None
    condition_text: Optional[str] = None     # e.g. "subject to drawing approval"
    evidence: list[EvidenceReference] = Field(default_factory=list)


class Reservation(BaseModel):
    """What the supplier has actually reserved for us (board L29). 'Stock reported' is not a hold: only a written
    hold on the exact configuration, with an expiry, counts as HOLD_CONFIRMED. Unclear text never becomes a hold."""
    status: Literal["NONE", "STOCK_REPORTED", "HOLD_REQUESTED", "HOLD_CONFIRMED", "HOLD_DECLINED", "RELEASED"] = "NONE"
    hold_until_day: Optional[int] = None
    reference: Optional[str] = None
    quantity: Optional[int] = None
    configuration_code: Optional[str] = None
    note: str = ""
    evidence: list[EvidenceReference] = Field(default_factory=list)


class QuoteRevision(BaseModel):
    """Immutable once stored. A change = a new revision."""
    id: str = Field(default_factory=lambda: new_id("q_"))
    quote_id: str                            # stable across revisions
    revision: int = 1
    rfq_id: str
    vendor_id: str
    candidate_id: str
    configuration_code: Optional[str] = None
    unit_price_inr: Optional[int] = None
    quantity: Optional[int] = None
    currency: str = "INR"
    tax_basis: Optional[str] = None          # "inclusive of GST 18%" / "exclusive"
    freight_inr: Optional[int] = None
    incoterm: Optional[str] = None
    availability: AvailabilityKind = AvailabilityKind.UNKNOWN
    lead_time_days_min: Optional[int] = None
    lead_time_days_max: Optional[int] = None
    lead_time_trigger: Optional[str] = None  # "from PO" / "from drawing approval"
    delivery_destination: Optional[str] = None
    validity_until_day: Optional[int] = None
    payment_terms: Optional[str] = None
    warranty: Optional[str] = None
    scope: list[ScopeLine] = Field(default_factory=list)
    reservation: Reservation = Field(default_factory=Reservation)   # board L29, additive
    technical_exceptions: list[str] = Field(default_factory=list)
    attached_documents: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    source_message_id: Optional[str] = None
    evidence: list[EvidenceReference] = Field(default_factory=list)
    provenance: DataProvenance = DataProvenance.SYNTHETIC_DEMO


class RFQStatus(str, Enum):
    DISCOVERED = "DISCOVERED"
    DRAFT = "DRAFT"
    APPROVED = "APPROVED"
    SENT = "SENT"
    WAITING = "WAITING"
    REPLY_RECEIVED = "REPLY_RECEIVED"
    VALIDATED = "VALIDATED"
    REVERIFY = "REVERIFY"
    CLOSED = "CLOSED"
    STALE = "STALE"
    ESCALATED = "ESCALATED"


class EmailMessage(BaseModel):
    id: str = Field(default_factory=lambda: new_id("msg_"))
    rfq_id: Optional[str] = None
    thread_id: Optional[str] = None
    direction: Literal["outbound", "inbound"]
    sender: str
    recipients: list[str]
    subject: str
    body: str
    attachments: list[str] = Field(default_factory=list)
    sim_day: Optional[int] = None
    simulated: bool = True
    idempotency_key: Optional[str] = None
    generated_by: Optional[str] = None      # "LLM:<model>" / "TEMPLATE" / "HUMAN"


# --------------------------------------------------------------------------- commercial & schedule

class ScheduleActivity(BaseModel):
    id: str
    name: str
    duration_days: float
    duration_min: Optional[float] = None     # for forecasting (triangular)
    duration_max: Optional[float] = None
    predecessors: list[str] = Field(default_factory=list)
    fixed_finish_day: Optional[float] = None # e.g. infrastructure already ready by day 15
    provenance: DataProvenance = DataProvenance.SYNTHETIC_DEMO


class LeadTimeForecast(BaseModel):
    candidate_id: str
    p10_ready_day: float
    p50_ready_day: float
    p90_ready_day: float
    point_estimate_ready_day: Optional[float] = None
    target_day: Optional[float] = None
    prob_ready_by_target: Optional[float] = None
    driver_activity: Optional[str] = None
    n_samples: int = 0
    seed: int = 0
    assumptions: list[str] = Field(default_factory=list)
    # What makes the late case late: in the runs at or beyond P90, each activity on the driving chain with the share
    # of those runs it drives and its mean duration there vs in all runs. [{activity, name, share_of_slow_runs,
    # mean_days_slow, mean_days_all}], start-of-chain activities first.
    slow_case_drivers: list[dict] = Field(default_factory=list)
    # T6: the equipment category's market lead-time prior (cited public report + assumed spread), the quote checked
    # against it, and whether delivery was drawn from it because the quote gave no lead time. None = not requested.
    market_prior: Optional[dict] = None


class CostBreakdown(BaseModel):
    candidate_id: str
    equipment_inr: Optional[int] = None
    freight_inr: Optional[int] = None
    taxes_inr: Optional[int] = None
    engineering_inr: Optional[int] = None
    modification_inr: Optional[int] = None
    installation_inr: Optional[int] = None
    commissioning_inr: Optional[int] = None
    plugs_inr: Optional[int] = None          # leveling plugs for excluded scope (assumptions)
    installed_total_inr: Optional[int] = None   # None if any mandatory component unknown
    unknown_components: list[str] = Field(default_factory=list)
    annual_energy_kwh: Optional[float] = None
    lifecycle_undiscounted_inr: Optional[int] = None
    lifecycle_npv_inr: Optional[int] = None
    assumptions: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- governance

class ApprovalRecord(BaseModel):
    id: str = Field(default_factory=lambda: new_id("apr_"))
    case_id: str
    kind: ApprovalKind
    decision: ApprovalDecision
    actor: str                               # demo identity
    role: Role
    candidate_id: Optional[str] = None
    configuration_revision: Optional[int] = None
    requirements_revision: Optional[int] = None
    quote_revision: Optional[int] = None
    modification_revision: Optional[int] = None
    check_id: Optional[str] = None           # for ENGINEERING_CLEARANCE
    comments: str = ""
    outstanding_conditions: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)
    voided_reason: Optional[str] = None


class ReleaseGateResult(BaseModel):
    allowed: bool
    blocking_reasons: list[str] = Field(default_factory=list)


class ConfigurationRef(BaseModel):
    """A non-pump equipment configuration that approvals are pinned to, e.g. a SwitchgearConfiguration as a dict.
    Governance reads only id, configuration_code and revision. equipment_class is required, so a malformed pump
    configuration is still refused rather than accepted as a reference."""
    model_config = {"extra": "allow", "from_attributes": True}
    id: str
    equipment_class: str
    configuration_code: str = ""
    revision: int = 1


class CaseSnapshot(BaseModel):
    """Everything governance needs to judge one candidate in one case (built by the orchestrator from the DB).
    Governance functions are pure over this snapshot."""
    case_id: str
    state: WorkflowState
    current_day: int = 0
    candidate_id: Optional[str] = None
    configuration: Optional[ConfigurationRef | PumpConfiguration] = Field(default=None, union_mode="left_to_right")
    requirements_revision: int = 1
    engineering_result: Optional[EngineeringResult] = None   # latest VALID result for this config revision
    modification: Optional[ModificationPlan] = None          # applied modification, if any
    quote: Optional[QuoteRevision] = None                    # current quote revision for this candidate
    approvals: list[ApprovalRecord] = Field(default_factory=list)   # all non-voided approvals for the case
    purchase_order_drafted: bool = False


class ChangeImpact(BaseModel):
    """Result of diffing two revisions of a configuration or quote."""
    changed_fields: dict[str, list[Any]] = Field(default_factory=dict)   # field -> [old, new]
    material: bool = False
    void_approval_kinds: list[ApprovalKind] = Field(default_factory=list)
    reopen_state: Optional[WorkflowState] = None
    requires_reverification: bool = False
    reasons: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- tool envelope (spec §16)

class Finding(BaseModel):
    severity: Literal["info", "warning", "blocking"] = "info"
    message: str
    business_message: Optional[str] = None   # plain-language version for the manager view
    evidence: list[EvidenceReference] = Field(default_factory=list)


class ToolResponse(BaseModel):
    """Every service / MCP tool returns exactly this envelope."""
    tool_name: str
    request_id: str = Field(default_factory=lambda: new_id("req_"))
    candidate_id: Optional[str] = None
    configuration_revision: Optional[int] = None
    status: ToolStatus = ToolStatus.OK
    result: Any = None                       # tool-specific payload (a model above, dumped to JSON)
    findings: list[Finding] = Field(default_factory=list)
    calculated_values: dict[str, Any] = Field(default_factory=dict)
    evidence: list[EvidenceReference] = Field(default_factory=list)
    confidence_score: Optional[float] = None # evidence-quality score 0-1, NOT a probability (docs/EVIDENCE_RUBRIC.md)
    assumptions: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    requires_human_review: bool = False
    execution_time_ms: Optional[float] = None
    model_used: Optional[str] = None         # None = no LLM used (deterministic)
    estimated_model_cost: Optional[str] = None
    errors: list[str] = Field(default_factory=list)
