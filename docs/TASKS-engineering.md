# Engineering core — task list (owner: Udityt0989)

Read `CLAUDE.md` first. Work on `eng/*` branches. Your code is **pure and deterministic** (no DB, no LLM) except
the services/MCP layer. Tests derive expected values independently (closed form / hand calc). Do tasks in order;
each has acceptance criteria. Spec sections are in `docs/MASTER_SPEC.md`.

Inputs you will use: `equiva/schemas.py` (PumpConfiguration, PerformanceCurve, ProjectSystemModel,
OperatingScenario, SuctionConditions, Requirement, Check, OperatingPoint, EngineeringResult, ModificationType,
ModificationPlan, SpoolGeometry, QuoteRevision, ScopeLine, ScheduleActivity, LeadTimeForecast, CostBreakdown,
ApprovalRecord, ReleaseGateResult, ToolResponse) and demo fixtures in `data/demo/`.

---

## E1 — Curves & operating-point solver (spec §8.1)  → CP1
Files: `equiva/engineering/curves.py`, `solver.py`, `units.py`
- `CurveModel` built from a `PerformanceCurve`: analytic (`poly_coeffs`) or tabulated (`q_points/y_points`, PCHIP via `scipy.interpolate.PchipInterpolator`). `evaluate(q)` **raises/returns None outside `[q_min_valid, q_max_valid]`** — never extrapolate.
- `system_head(q, scenario)` = `h_static_m + k_system * q**2`, converting q into `k_flow_unit` with Pint (`units.py`) so K is always paired with its unit.
- `solve_operating_point(head_curve, scenario) -> OperatingPoint`: scan the valid domain for sign changes of f(Q)=H_pump−H_sys, `scipy.optimize.brentq` in each bracket. 0 roots → status UNKNOWN "no intersection within verified curve range"; >1 root → UNKNOWN "multiple intersections — stability analysis required". Report q, h, n_intersections.
- **Accept:** `tests/engineering/test_solver.py` reproduces every number in the CLAUDE.md table to ±0.01 m³/h using `math.sqrt(H0/(a+K))` as the expected value; out-of-domain evaluation is refused; a tabulated curve (e.g. 6 points sampled from pump A) gives the same OP within ±0.3; a curve that never meets the system curve gives UNKNOWN (test case 9).

## E2 — Scenarios & classification (spec §8.2, §8.6)  → CP1
Files: `scenarios.py`, `classify.py`
- `evaluate_envelope(config, system, delta_k=0) -> list[OperatingPoint] + list[Check]` — one hydraulic Check per scenario: PASS if q in [q_min,q_max], FAIL if outside, UNKNOWN if no OP. `required="91–105 m³/h"`, `observed="90.45 m³/h"`, margin = distance to nearest bound (negative when failing), `calc_evidence` with an EvidenceReference(source_type="calculation", excerpt describing the equation & inputs).
- `classify(checks, modification_applied: bool, unresolved_deviations) -> Classification`:
  any mandatory FAIL not resolvable → INCOMPATIBLE; any mandatory UNKNOWN on a *critical* check (hydraulic, suction, motor, electrical supply) → INSUFFICIENT_EVIDENCE; modification applied or deviation resolvable by modification → CONDITIONAL_EQUIVALENT; else DIRECT_EQUIVALENT. Unsupported-analysis UNKNOWNs don't change the classification but always block release (governance).
- **Accept:** test cases 1 (nominal match), 2 (B fails high resistance → INCOMPATIBLE), 3 (a clean candidate → DIRECT_EQUIVALENT), and "passes nominal but fails off-design is never DIRECT".

## E3 — NPSH, power/motor, interfaces, hydraulics (spec §8.3–8.5)  → CP1/CP2
Files: `npsh.py`, `power.py`, `interfaces.py`, `hydraulics.py`
- NPSHa = (p_abs − p_v)·1000/(ρg) + v²/2g (v from suction pipe ID and Q). Margin vs NPSHr **at each scenario's OP**. Criterion from `SuctionConditions.required_npsh_margin_m`/`_ratio` — if absent, or NPSHr curve absent (pump C before clarification), → UNKNOWN with `missing_information`. Note "positive margin does not guarantee cavitation-free operation".
- Power: P_hyd = ρ g (Q/3600) H; P_shaft = P_hyd/η(Q) from the efficiency curve (UNKNOWN if no curve); motor check uses **shaft power** at every scenario OP (and the max over the valid range between OPs) vs `motor_kw × service_factor`. P_elec only for energy.
- Interfaces: compare `PumpConfiguration` fields with `ProjectSystemModel.requirements` keys: voltage, frequency, phases, motor_max_kw, discharge_size_dn, discharge_orientation, flange_standard, flange_pressure_class, casing pressure (static gauge + shutoff head·ρg/1000 ≤ max_casing_pressure_kpa), fluid temp in range, casing material, footprint (non-mandatory). Each Check carries `spec_evidence` (requirement's evidence) and `submittal_evidence` (config's evidence). A mismatch on `discharge_orientation` / `discharge_size_dn` sets `resolvable_by_modification="discharge_spool"`.
- Always append UNKNOWN `category="unsupported"` checks: nozzle loads, pipe stress, foundation/structural, hydraulic transients, electrical protection coordination ("not implemented in this prototype — requires specialist review").
- Darcy–Weisbach (`hydraulics.py`): Swamee–Jain friction factor; `spool_delta_k(geometry, k_flow_unit) -> float` (ΔH = (fL/D + ΣK)·v²/2g expressed as K·Q²; state the Q at which f was evaluated) and `velocity(Q, id_mm)`.
- **Accept:** test cases 4 (inadequate suction margin — build a fixture with low p_abs), 5 (excessive motor load — small motor), 6 (60 Hz/460 V pump D → FAIL), 7 (missing curve → INSUFFICIENT_EVIDENCE); hand-computed NPSHa and shaft power for pump A nominal (≈ 9.54 kW hydraulic, ≈ 12.2 kW shaft at η=0.78).

## E4 — Modification engine (spec §9) → CP1
File: `modifications.py`
- `LIBRARY: list[ModificationType]` with all five types (discharge_spool implemented=True; adapter_reducer, mounting, alt_impeller, alt_motor implemented=False with their fields filled).
- `apply_discharge_spool(config, system, plan) -> (EngineeringResult before, EngineeringResult after, new_failures)`: ΔK from `plan.delta_k` or derived from `plan.geometry`; add to every scenario's K; re-run envelope + all checks; check spool velocity (flag > 3 m/s as warning — state it's an assumption); cost/days/approvals from plan; the orientation check becomes PASS-with-condition ("resolved by spool, subject to approvals") and classification CONDITIONAL_EQUIVALENT; unsupported analyses (nozzle loads, supports) remain UNKNOWN.
- Evaluating a non-implemented type returns status NEEDS_HUMAN "modification type not implemented" — never a guess.
- **Accept:** test 11 (C + ΔK 0.0001 → 107.74 / 99.24 / 92.48, still PASS) and test 12 (a larger ΔK, e.g. 0.0012, pushes nominal below 99 → new FAIL reported in `new_failures`).

## E5 — Commercial: installed, lifecycle, schedule, leveling, forecast, ranking (spec §11, §23.2–3) → CP2
Files: `equiva/commercial/installed.py`, `lifecycle.py`, `schedule.py`, `leveling.py`, `forecast.py`, `ranking.py`
- Installed cost = price + freight (0 if INCLUDED, plug if EXCLUDED) + taxes (per `gst_treatment` assumption) + engineering + modification + installation/commissioning (`project_alpha.json: commercial_inputs`). Unknown mandatory component → `installed_total_inr=None` + `unknown_components`. Demo: A 280,000; C 290,000.
- Lifecycle: annual kWh = Σ P_elec(scenario OP) × annual_hours; undiscounted and NPV (rate, years from inputs) reported separately.
- Schedule: NetworkX DAG of ScheduleActivity; ready day = longest path; critical path & float. Demo: A 38, C 18.
- **level_bids:** scope matrix over `scope_plugs.json:required_scope`; EXCLUDED/NOT_MENTIONED → plug (ENGINEERING_ASSUMPTION, shown); condition flags (validity expired or < 7 days left, "subject to", escalation, advance payment > 50%, lead-time trigger ≠ "from PO", tax basis missing, currency ≠ INR); leveled totals; award = cheapest leveled among **technically viable** (DIRECT/CONDITIONAL) with reasons; excluded list with reasons (B: INCOMPATIBLE at high resistance — "cheapest quoted but not viable"). Demo: B's hidden freight/unloading/commissioning/test-cert exclusions caught.
- **forecast_readiness:** delivery ~ triangular(min·min_factor, mode, max·max_factor + extra) per `leadtime_assumptions.json` by availability kind, + trigger offset; activity durations triangular(min, mode, max); seeded Monte Carlo through the DAG → P10/P50/P90, P(ready ≤ target), driver (activity most often on the critical path). Always include the assumption "quoted lead time is a supplier assertion, not a guarantee".
- Ranking: exclude INCOMPATIBLE / INSUFFICIENT_EVIDENCE first (listed with reason), then Pareto front over (installed, lifecycle, p50_ready, open_risks); tie-break explained.
- **Accept:** tests for installed totals, ready days, test 13 (missing price/lead time → unknown, not zero), test 14 (expired quote flagged), leveling catches a hidden exclusion, forecast percentiles stable for a fixed seed and P(ready) decreases when the target moves earlier.

## E6 — Governance (spec §12) → CP2
Files: `equiva/governance/state_machine.py`, `approvals.py`, `release_gates.py`, `invalidation.py`
- Allowed transitions table for `WorkflowState`; `transition(case, to_state, actor, role)` raises on illegal moves.
- `record_approval(...)` pins revisions; role rules: TECHNICAL/ENGINEERING_CLEARANCE/MODIFICATION need ENGINEER; COMMERCIAL needs MANAGER and **is refused if the candidate has any mandatory FAIL**; PROCUREMENT needs PROCUREMENT.
- `release_gates.check(case_state, latest_engineering_result, approvals, quote, current_day) -> ReleaseGateResult` implementing every condition in spec §12 "Mandatory release conditions" (incl. every UNKNOWN mandatory/unsupported check has an ENGINEERING_CLEARANCE, quote valid on current_day, approved configuration revision == quoted configuration).
- `invalidation.diff_configuration(old, new)` / `diff_quote(old, new)` → changed material fields → which approvals to VOID, which state to reopen to (config/motor/impeller change → ENGINEERING_REVIEW; price/lead change → MANAGER_APPROVAL_PENDING).
- **Accept:** tests 15 (release before approval refused with reasons), 16 (manager approval on a FAIL refused), 17 (motor 15→18.5 kW change voids TECHNICAL+COMMERCIAL+PROCUREMENT approvals and reopens ENGINEERING_REVIEW).
**Integration contract (added by Mahak):** implement the five functions in `equiva/services/governance_svc.py` (`can_transition`, `validate_approval`, `check_release`, `diff_configuration`, `diff_quote`) over `schemas.CaseSnapshot` / `schemas.ChangeImpact`. The orchestrator builds the snapshot from the DB and only calls these service functions; put the logic in `equiva/governance/*` and keep the service signatures. While they return STUB, the orchestrator blocks release (safe default).

## E7 — Services, MCP, Amber stand-in → CP1 (services+MCP), CP2 (stand-in)
- Implement `equiva/services/engineering_svc.py` and `commercial_svc.py` (signatures already there — keep them). Fill the ToolResponse fully: findings (with `business_message` for managers, e.g. "Pump B would deliver only 90 m³/h when strainers foul — below the 91 m³/h minimum"), calculated_values, evidence, confidence via `docs/EVIDENCE_RUBRIC.md`, missing_information, requires_human_review, execution_time_ms, `model_used=None`.
- `verify_operating_envelope` result must include plot data: pump curve points over the valid domain, each scenario's system curve, and the OPs (Mahak's Plotly chart reads it).
- `equiva/mcp_server.py` already registers every tool (stdio + `--http`). Keep the list complete as tools are added; check `python scripts/mcp_demo_client.py verify_operating_envelope` and `evaluate_modification` print the table numbers.
- `scripts/amber_standin.py`: connect to the MCP server as a client, convert `list_tools` schemas into Gemini function declarations (use `equiva/llm.py` once Mahak lands it, or `google-genai` directly), loop: model picks a tool → execute via MCP → feed result back, max ~12 steps, log every call to stdout + `AgentExecutionLog`. Prompt: "CHWP-001 chilled-water pump for Data Centre Alpha is late; find a substitute that will work in the real system and tell me what must happen before ordering." Labelled "stand-in, NOT Amber". No-key mode: a scripted deterministic sequence of the same tool calls.
- **Accept:** stand-in run log shows extract → discover → verify → modification → level/forecast → rank with real tool outputs.

## E8 — Tests, unseen cases, benchmark → CP2 / 6 Dec
- `scripts/gen_cases.py`: random pumps (H0, a, domain), scenarios (K, ranges), suction & motor data with **analytic ground truth** labels (DIRECT/INCOMPATIBLE/INSUFFICIENT); include traps: nominal-match-but-off-design-fail, missing NPSHr, wrong frequency, out-of-domain OP. Test case 20 uses unseen generated cases.
- `scripts/run_benchmark.py`: baseline 2 (deterministic nominal-duty matching), baseline 1 (LLM-only spec comparison — only if a key is available; otherwise report "not run"), Equiva. Metrics: classification accuracy, unsafe acceptance rate (incompatible accepted ÷ truly incompatible), false rejection, abstention, numerical error, latency, model cost. Write `docs/RESULTS.md` with **measured numbers only** and the command used.
