# Amber stand-in in Gemini function-calling mode (U5): one measured live run

**Stand-in, not Kaya's Amber.** `scripts/amber_standin.py` connects to the Equiva MCP server like any MCP client.
In this mode a Gemini model chooses which tools to call from the 27 the server lists. It passes objects by
`$ref:` handles, so it never retypes numbers. Every engineering and commercial number in its answer comes from a
deterministic tool (`model_used=None`). All case data is SYNTHETIC.

- Command: `GEMINI_MODEL=gemini-3.8-flash python scripts/amber_standin.py --no-db --max-steps 10 --json ...`
- Run: 2026-12-05 ~15:45 IST, code at `ca4f360` plus the `input_schema` fix in this commit. The mode had never run
  before; it crashed on the MCP SDK v2 field name before any model call.
- Free tier: 7 model turns, $0. Wall time 54.1 s in total.

| Turn | Model latency | Tokens in / out | Tools the model chose (MCP latency) |
|---|---|---|---|
| 1 | 6.8 s | 4,494 / 120 | verify_candidate × 4: A, B, C, D (229, 94, 111, 114 ms) |
| 2 | 2.8 s | 8,015 / 83 | screen_speed_or_impeller_change(B) 2,228 ms; evaluate_modification(C + spool) 192 ms |
| 3 | 5.3 s | 9,560 / 64 | level_bids 31 ms |
| 4 | 3.6 s | 10,637 / 168 | forecast_readiness × 3: A, B, C (41, 16, 18 ms) |
| 5 | 2.7 s | 11,589 / 75 | calculate_installed_cost × 3 (28, 4, 3 ms) |
| 6 | 4.7 s | 12,309 / 270 | rank_substitutions |
| 7 | 19.7 s | 13,495 / 1,717 | none: final answer |

**What it concluded.** Pump A is the only candidate proven to work (DIRECT_EQUIVALENT), and it misses the day-21
target (P50 day 48, 0 % by day 21). B is INCOMPATIBLE; the model passed on the affinity screen's
1458.8–1464.5 rpm window as an unverified estimate. C is INSUFFICIENT_EVIDENCE (missing NPSHr, undeclared
orientation; the spool fixes the orientation only). D is INCOMPATIBLE (460 V / 60 Hz). Before ordering: engineering
sign-off on the unsupported analyses, acceptance of the schedule variance, and commercial authorisation. As a faster
alternative it suggested clarifications to C (certified NPSHr) and B (curves at the reduced speed).

**Why this differs from the scripted mode (which ends at C).** The scripted sequence also feeds in the supplier's
clarification reply (`demo_clarified_config`: NPSHr + GA rev 2), which makes C CONDITIONAL_EQUIVALENT and ready by
day 18. In this run the model had no reply to work with, because there was no clarification round, so C stayed
unproven. It recommended the proven option and named the clarification as the path to C. That is the behaviour
Equiva is meant to produce: no data, no acceptance.

Faults seen in the run, reported as is:
- It did not call `generate_technical_clarification` itself; it described the clarification in prose.
- "Pareto front" in its ranking line is its own word: with one viable candidate, the front is trivially that
  candidate.

## Full console output (unedited)

```
Amber STAND-IN (not Kaya's Amber) — calls Equiva only through MCP. Demo data is SYNTHETIC.
Prompt: CHWP-001 chilled-water pump for Data Centre Alpha is late; find a substitute that will work in the real system and tell me what must happen before ordering.
Mode: gemini
Connected to Equiva MCP server: 27 tools discovered

   model gemini-3.8-flash: 4 tool call(s), 6811 ms, tokens in/out (4494, 120)
[01] verify_candidate(system=$ref:system, configuration=$ref:cfg_A) -> OK in 229 ms
       · DEMO-MFR-ALPHA [SYNTHETIC] DMA-ES 100-250 meets every in-scope mandatory check in all scenarios; still needs engineering sign-off on the unsupported analyses be
[02] verify_candidate(configuration=$ref:cfg_B, system=$ref:system) -> OK in 94 ms
       · DEMO-MFR-BRAVO [SYNTHETIC] BRV-CW 100 fails a mandatory requirement that no implemented modification fixes.
       · DEMO-MFR-BRAVO [SYNTHETIC] BRV-CW 100 would deliver only 90.45 m3/h when system resistance rises (e.g. fouled strainers, partly closed valves) — outside the req
[03] verify_candidate(configuration=$ref:cfg_C, system=$ref:system) -> PARTIAL in 111 ms
       · DEMO-MFR-CHARLIE [SYNTHETIC] CHL-HS 100-260 cannot be assessed yet — critical data is missing.
       · Missing evidence for DEMO-MFR-CHARLIE [SYNTHETIC] CHL-HS 100-260: Low resistance: NPSH margin cannot be verified — missing NPSHr curve (no npshr curve supplied 
       · Missing evidence for DEMO-MFR-CHARLIE [SYNTHETIC] CHL-HS 100-260: Nominal: NPSH margin cannot be verified — missing NPSHr curve (no npshr curve supplied for con
[04] verify_candidate(system=$ref:system, configuration=$ref:cfg_D) -> PARTIAL in 114 ms
       · DEMO-MFR-DELTA [SYNTHETIC] DLT-60 4x3 fails a mandatory requirement that no implemented modification fixes.
       · Missing evidence for DEMO-MFR-DELTA [SYNTHETIC] DLT-60 4x3: Low resistance: NPSH margin cannot be verified — missing NPSHr curve (no npshr curve supplied for co
       · Missing evidence for DEMO-MFR-DELTA [SYNTHETIC] DLT-60 4x3: Nominal: NPSH margin cannot be verified — missing NPSHr curve (no npshr curve supplied for configura
   model gemini-3.8-flash: 2 tool call(s), 2848 ms, tokens in/out (8015, 83)
[05] screen_speed_or_impeller_change(configuration=$ref:cfg_B, system=$ref:system) -> NEEDS_HUMAN in 2228 ms
       · DEMO-MFR-BRAVO [SYNTHETIC] BRV-CW 100 does not work as offered, but would be expected to at 1458.77–1464.5 rpm (drive output 50.3–50.5 Hz) or with a 231.39–232.
[06] evaluate_modification(system=$ref:system, modification=$ref:spool_plan_cfg_C, configuration=$ref:cfg_C) -> PARTIAL in 192 ms
       · DEMO-MFR-CHARLIE [SYNTHETIC] CHL-HS 100-260 cannot be assessed yet — critical data is missing.
       · Missing evidence for DEMO-MFR-CHARLIE [SYNTHETIC] CHL-HS 100-260: Low resistance: NPSH margin cannot be verified — missing NPSHr curve (no npshr curve supplied 
       · Missing evidence for DEMO-MFR-CHARLIE [SYNTHETIC] CHL-HS 100-260: Nominal: NPSH margin cannot be verified — missing NPSHr curve (no npshr curve supplied for con
   model gemini-3.8-flash: 1 tool call(s), 5252 ms, tokens in/out (9560, 64)
[07] level_bids(technical_status={"cfg_A": "DIRECT_EQUIVALENT", "cfg_B": , quotes=$ref:quotes) -> OK in 31 ms
       · cfg_B's quote of INR 180,000 leaves out items worth about INR 32,000 (freight, unloading, commissioning…), so its real cost is INR 212,000.
       · cfg_B: HIGH_ADVANCE — 100% advance payment requested (> 50%)
       · cfg_B: LEAD_TIME_TRIGGER — Lead time counts from drawing approval, not from PO — adds approval time
   model gemini-3.8-flash: 3 tool call(s), 3553 ms, tokens in/out (10637, 168)
[08] forecast_readiness(candidate_id=cfg_A, activities=$ref:activities_cfg_A, quote=$ref:quote_cfg_A, target_day=21) -> OK in 41 ms
       · Likely ready between day 41 and day 60 (middle estimate day 48); about 0% chance of being ready by day 21. Main driver: delivery.
[09] forecast_readiness(target_day=21, quote=$ref:quote_cfg_B, activities=$ref:activities_cfg_B, candidate_id=cfg_B) -> OK in 16 ms
       · Likely ready between day 19 and day 23 (middle estimate day 21); about 56% chance of being ready by day 21. Main driver: delivery.
[10] forecast_readiness(target_day=21, activities=$ref:activities_cfg_C, candidate_id=cfg_C, quote=$ref:quote_cfg_C) -> OK in 18 ms
       · Likely ready between day 18 and day 25 (middle estimate day 20); about 58% chance of being ready by day 21. Main driver: delivery.
   model gemini-3.8-flash: 3 tool call(s), 2660 ms, tokens in/out (11589, 75)
[11] calculate_installed_cost(quote=$ref:quote_cfg_A) -> PARTIAL in 28 ms
       · The full installed cost cannot be stated yet — missing: installation and commissioning cost.
[12] calculate_installed_cost(quote=$ref:quote_cfg_B) -> PARTIAL in 4 ms
       · The full installed cost cannot be stated yet — missing: tax basis (inclusive/exclusive of GST not stated), installation and commissioning cost.
[13] calculate_installed_cost(quote=$ref:quote_cfg_C) -> PARTIAL in 3 ms
       · The full installed cost cannot be stated yet — missing: installation and commissioning cost.
   model gemini-3.8-flash: 1 tool call(s), 4705 ms, tokens in/out (12309, 270)
[14] rank_substitutions(candidates=[
  {
    "candidate_id": "cfg_A",
    ") -> OK in 29 ms
       · Recommended for review: cfg_A (on the Pareto front; unlikely to be ready by the target day; unknown: lifecycle_inr, open_risks).
       · cfg_B excluded: INCOMPATIBLE — not ranked (hard constraint or missing critical evidence)
       · cfg_C excluded: INSUFFICIENT_EVIDENCE — not ranked (hard constraint or missing critical evidence)
   model gemini-3.8-flash: 0 tool call(s), 19681 ms, tokens in/out (13495, 1717)
### Technical & Commercial Evaluation Summary

#### 1. Candidate Technical Verification (`verify_candidate`)
* **Candidate A (`cfg_A` — DEMO-MFR-ALPHA DMA-ES 100-250)**: **`DIRECT_EQUIVALENT`**
  * Fully complies with all mandatory requirements across all scenarios:
    * *Nominal*: $100\text{ m}^3/\text{h}$ @ $35.00\text{ m}$ head, $\text{NPSHa } 41.09\text{ m} > \text{NPSHr } 3.80\text{ m}$, shaft power $12.22\text{ kW}$.
    * *High resistance*: $91.99\text{ m}^3/\text{h}$ @ $38.08\text{ m}$ head, $\text{NPSHa } 41.04\text{ m} > \text{NPSHr } 3.49\text{ m}$, shaft power $12.31\text{ kW}$.
    * *Low resistance*: $110.55\text{ m}^3/\text{h}$ @ $30.56\text{ m}$ head, $\text{NPSHa } 41.14\text{ m} > \text{NPSHr } 4.24\text{ m}$, shaft power $11.93\text{ kW}$.
    * Max shaft power across envelope: $12.312\text{ kW}$.
* **Candidate B (`cfg_B` — DEMO-MFR-BRAVO BRV-CW 100)**: **`INCOMPATIBLE`**
  * Fails high-resistance flow check: delivers only $90.45\text{ m}^3/\text{h}$ (mandatory range: $91\text{–}105\text{ m}^3/\text{h}$).
  * *Screening estimate (`screen_speed_or_impeller_change`)*: Affinity calculations indicate it would work at $1458.77\text{–}1464.5\text{ rpm}$ ($50.3\text{–}50.5\text{ Hz}$ drive output) or with an impeller trimmed/sized to $231.39\text{–}232.3\text{ mm}$. *Note: This is an unverified estimate for vendor inquiry only and does not alter the INCOMPATIBLE classification.*
* **Candidate C (`cfg_C` — DEMO-MFR-CHARLIE CHL-HS 100-260)**: **`INSUFFICIENT_EVIDENCE`**
  * Orientation mismatch (side-horizontal vs required top-vertical) and missing NPSHr curve data across all scenarios.
  * *Modification evaluation (`evaluate_modification` with `$ref:spool_plan_cfg_C`)*: The spool plan (cost: INR $40,000$, $0$ extra days) resolves the nozzle mismatch, but missing NPSHr curves still prevent verification.
* **Candidate D (`cfg_D` — DEMO-MFR-DELTA DLT-60 4x3)**: **`INCOMPATIBLE`**
  * Mandatory electrical mismatch ($460\text{ V} / 60\text{ Hz}$ vs $415\text{ V} / 50\text{ Hz}$), $80\text{ mm}$ discharge connection mismatch, and missing performance curves.

---

#### 2. Commercial Bid Leveling (`level_bids`)
* **`cfg_A`**: Quoted INR $260,000$; leveled total **INR $260,000$**. Awarded as the lowest leveled total among viable bids.
* **`cfg_B`**: Quoted INR $180,000$; leveled to **INR $212,000$** (includes INR $32,000$ plugs for unquoted freight, unloading, and commissioning; flagged for $100\%$ advance payment request and lead time tied to drawing approval). Excluded (technically INCOMPATIBLE).
* **`cfg_C`**: Quoted and leveled total **INR $230,000$**. Excluded (technically INSUFFICIENT_EVIDENCE).

---

#### 3. Commissioning Readiness Forecast (`forecast_readiness`, Target Day 21)
* **`cfg_A`**: $p10 = 40.94\text{ days}$, $p50 = 48.21\text{ days}$, $p90 = 60.24\text{ days}$; **$0\%$ probability** of readiness by Day 21 (primary driver: manufacturing/delivery lead time).
* **`cfg_B`**: $p10 = 18.99\text{ days}$, $p50 = 20.68\text{ days}$, $p90 = 23.46\text{ days}$; $56.44\%$ probability by Day 21.
* **`cfg_C`**: $p10 = 18.47\text{ days}$, $p50 = 20.26\text{ days}$, $p90 = 25.17\text{ days}$; $58.44\%$ probability by Day 21.

---

#### 4. Ranking (`rank_substitutions`)
1. **Rank 1: `cfg_A`** — Classification: `DIRECT_EQUIVALENT`, Leveled Total: INR $260,000$, $p50$ Ready Day: $48.21$ days (Pareto front; only technically viable candidate).
* **Excluded**: `cfg_B` (INCOMPATIBLE), `cfg_C` (INSUFFICIENT_EVIDENCE).

---

### Recommendation & Required Actions

* **Recommended Substitute**: **Candidate A (`cfg_A` / DEMO-MFR-ALPHA DMA-ES 100-250)**.
* **Why**: It is the only candidate proven to be technically viable in the actual system operating envelope (`DIRECT_EQUIVALENT`). All other candidates are either hard-incompatible (`cfg_B`, `cfg_D`) or lack verified NPSHr data (`cfg_C`).
* **Schedule Warning**: `cfg_A` has a $p50$ commissioning readiness of **Day 48.21** (0% chance of meeting Target Day 21).

#### What Must Happen Before Ordering:
1. **Engineering Sign-off**: Responsible engineer must review and formally sign off on unsupported interface analyses noted in `verify_candidate`.
2. **Project Schedule Variance Approval**: The project team must evaluate and formally accept the schedule impact ($p50$ delivery at Day 48.21 vs Target Day 21).
3. **Commercial Authorization**: Procurement and commercial management must authorize issuing a Purchase Order for leveled INR $260,000$ (no order or commitment has been placed).
4. *(Optional Expedited Path)*: If Day 21 is critical and cannot slip, issue immediate technical clarifications to Charlie (`cfg_C`) requesting certified NPSHr curves, and query Bravo (`cfg_B`) for manufacturer-certified curves at $1458.77\text{–}1464.5\text{ rpm}$ or with a $231.39\text{–}232.3\text{ mm}$ impeller.

*(Note: None of the tools returned a STUB).*

14 MCP tool calls, total 54.1 s. Engineering/commercial numbers came from deterministic tools (model_used=None).
```
