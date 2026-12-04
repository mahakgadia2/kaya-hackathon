# Contracts (human-readable companion to `equiva/schemas.py`)

`equiva/schemas.py` is the source of truth. This page explains how the pieces connect.

## The envelope
Every service in `equiva/services/` (and therefore every MCP tool and REST action that runs a specialist) returns
`ToolResponse`:

| field | meaning |
|---|---|
| `tool_name`, `request_id` | which tool, unique call id |
| `candidate_id`, `configuration_revision` | what was evaluated (revision-pinned) |
| `status` | OK · PARTIAL (usable, has UNKNOWNs) · NEEDS_HUMAN · ERROR · STUB |
| `result` | tool-specific payload (a schema model dumped to JSON — see each service docstring) |
| `findings[]` | `{severity, message, business_message, evidence[]}` — business_message is for the manager view |
| `calculated_values` | flat numbers for tables/charts |
| `evidence[]` | `EvidenceReference` (doc/page/excerpt/revision/method/verification/provenance) |
| `confidence_score` | evidence-quality score 0–1 per `EVIDENCE_RUBRIC.md` — **not** a probability |
| `assumptions[]`, `missing_information[]` | always explicit |
| `requires_human_review` | true whenever a decision should not be automated |
| `execution_time_ms`, `model_used`, `estimated_model_cost` | for the model/cost/latency disclosure |
| `errors[]` | |

## Data flow between specialists
```
extract_requirements(pdf) ──► Requirement[] + ProjectSystemModel
read_nameplate(png) ───────► OriginalEquipment
discover_candidates(reqs) ─► PumpConfiguration[] (+ distributors)
review_submittal(reqs, datasheet) ─► Check[] (compliance, spec_evidence + submittal_evidence) + extracted values → PumpConfiguration
verify_candidate(config, system[, modification]) ─► EngineeringResult (OperatingPoint[], Check[], Classification)
evaluate_modification(config, system, plan) ─► before/after EngineeringResult + new_failures
generate_rfq / process_supplier_reply ─► QuoteRevision (ScopeLine[], availability, lead range, validity)
generate_technical_clarification(EngineeringResult) ─► outbound EmailMessage
level_bids(QuoteRevision[], {candidate: Classification}) ─► scope matrix, plugs, flags, award
calculate_installed_cost / forecast_readiness / rank_substitutions ─► CostBreakdown, LeadTimeForecast, ranking
governance.release_gates.check(...) ─► ReleaseGateResult(allowed, blocking_reasons)
generate_substitution_dossier(case, candidate) ─► dossier JSON + HTML
```

## Canonical requirement keys
`duty_flow, duty_head, voltage, frequency, phases, motor_max_kw, discharge_size_dn, discharge_orientation,
flange_standard, flange_pressure_class, fluid_temp, static_pressure, npsh_margin, max_footprint, casing_material,
existing_pump_flow` — add new keys here when you add them in code.

## Units
See the docstring at the top of `schemas.py`. K (system resistance) is always paired with `k_flow_unit`.

## Revisions
Configuration, quote, requirement and modification records carry `revision`. Never mutate a stored revision; write
a new one. Approvals store the revisions they approved; `governance.invalidation` voids them when a material field
changes.
