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

---

# Run 2 — with the agent guardrails (L21), one measured live run

**Stand-in, not Kaya's Amber. All case data is SYNTHETIC; the supplier reply is a SIMULATED demo e-mail.**

- Command: `GEMINI_MODEL=gemini-3.8-flash EQUIVA_DB=<temp file> python scripts/amber_standin.py --no-db --max-steps 14 --json ...`
- Run: 2026-12-05 ~20:00 IST, code at `5fcb4b2` plus the retry-on-503 added in the same commit as this record. Same
  model as run 1, so the two are comparable. A throwaway database, so the app's own data was not touched.
- **A first attempt crashed** on HTTP 503 ("model is currently experiencing high demand") at model turn 5, after
  4 successful turns. That is why the retry was added. It had already taken the same route as below (it asked C's
  supplier unprompted and reverified C rev 2 with the spool).
- This run: 8 successful model turns plus 3 retried 503s, 109,400 input / 2,065 output tokens, free tier, $0.
  Wall time 830.9 s, almost all of it model latency under load (49–119 s per turn; run 1 had 3–20 s).

| Turn | Model latency | Tokens in / out | Tools the model chose |
|---|---|---|---|
| 1 | 86.1 s | 4,697 / 120 | verify_candidate × 4: A, B, C, D |
| 2 | 102.8 s | 10,499 / 89 | screen_speed_or_impeller_change(B); **generate_technical_clarification(C)** → mailbox delivers the SIMULATED reply as `$ref:cfg_C_rev2` |
| 3 | 57.4 s | 11,779 / 98 | evaluate_modification(C rev 2 + spool); verify_candidate(C rev 2, modification = spool) |
| 4 | 91.3 s | 14,414 / 74 | level_bids |
| 5 | 97.8 s | 15,542 / 66 | calculate_installed_cost × 2: A, C + spool (both PARTIAL, see faults) |
| 6 | 49.4 s | 16,336 / 108 | forecast_readiness × 2: A, C |
| 7 | 218.8 s incl. 3 retries (20 + 45 + 90 s) | 17,210 / 374 | rank_substitutions |
| 8 | 118.7 s | 18,923 / 1,136 | none: final answer; then the stand-in ran check_release on cfg_C |

**What changed from run 1.** Run 1 stopped at pump A (proven, but P50 ready day 48, 0 % by day 21) because the model
never asked C's supplier. In run 2 the model called `generate_technical_clarification` for C on its own, reverified the
revision the reply supports, and recommended **cfg_C rev 2 with the discharge spool: CONDITIONAL_EQUIVALENT**, P50
ready day 20.26 (P10 18.47, P90 25.17), 58.44 % by day 21, against A's P50 48.21 and 0 %. Flows quoted were the
tool's 107.74 / 99.24 / 92.48 m³/h. The process check had nothing to send back (every required step was done), the
number check found every number in some tool output, and the release check listed 11 blocking conditions led by
nozzle loads and pipe stress. Nothing was approved, sent or ordered.

> **Readiness numbers since board L32.** Runs 1 and 2 used schedule fixtures that release the PO on day 0 (spec §15).
> The app counts from the real release day since L27, so the stand-in's workspace now releases on the demo decision
> day 3 (`fixtures.DEMO_RELEASE_DAY`): A ready day 41, P50 51.21, 0 % by day 21; C + spool ready day 20, P10/P50/P90
> 20.28 / 23.26 / 28.17, **20.2 %** by day 21. The recorded runs above stay as recorded. Replayed through the MCP
> console, the tools now return the day-3 numbers, so the number check sends back the recorded answer's 20.26 / 58 %.

Faults seen in this run, reported as is (the first two are fixed in the same commit, the third later; all tested offline):
- **Installed cost was PARTIAL.** The model had no reference for the project's installation-and-commissioning cost,
  so it left it out and then added the parts itself: "INR 230,000 + INR 40,000 = INR 270,000" for C and "INR 260,000"
  for A. Spec §15's installed totals are ₹2,90,000 and ₹2,80,000. Fix: the cost inputs are now references
  (`$ref:installation_and_commissioning_inr` and the energy inputs), the prompt says to quote tool totals and not to
  add or subtract prices or days, and the process check sends back an answer while a viable candidate's installed
  total is still unknown.
- **The stand-in's own tracker** recorded the reverify `verify_candidate(C rev 2, modification = spool)` as "as
  offered", so its release check ran without the spool (11 conditions; with the spool's two unsupported checks it is
  12). Fix: a verify with a modification is tracked as modified and the release check carries it.
- **Model arithmetic is not caught.** "cfg_C is ready ~28 days earlier" is the model's own subtraction (48.21 −
  20.26). The number check passed it because 28 occurs elsewhere in the case data (a motor's "FLA 28 A").
  **Fixed after this run (5 Dec, tested offline):** amounts of money must now match a money value a tool returned and
  counts of days a day value, within rounding. Re-checked against run 2's tool outputs (rebuilt offline by replaying
  its calls with a fake model) and its unedited answer, the check now flags exactly "INR 270,000", "INR 10,000" and
  "28 days" and nothing else. A second defect turned up in the process: the stand-in's own send-back note, which
  quotes a rejected number, counted as evidence for that number on the next check. Its notes are now excluded. The
  check still proves a quantity exists in the data, not that it is the right one for the sentence; that limit stays.
- "Pareto front" now comes from the ranking tool's own message, not the model.

## Run 2 console output (unedited; HTTP request lines removed)

```
Amber STAND-IN (not Kaya's Amber) — calls Equiva only through MCP. Demo data is SYNTHETIC.
Prompt: CHWP-001 chilled-water pump for Data Centre Alpha is late; find a substitute that will work in the real system and tell me what must happen before ordering.
Mode: gemini
Connected to Equiva MCP server: 27 tools discovered

   model gemini-3.8-flash: 4 tool call(s), 86141 ms, tokens in/out (4697, 120)
[01] verify_candidate(system=$ref:system, configuration=$ref:cfg_A) -> OK in 207 ms
       · DEMO-MFR-ALPHA [SYNTHETIC] DMA-ES 100-250 meets every in-scope mandatory check in all scenarios; still needs engineering sign-off on the unsupported analyses be
[02] verify_candidate(system=$ref:system, configuration=$ref:cfg_B) -> OK in 81 ms
       · DEMO-MFR-BRAVO [SYNTHETIC] BRV-CW 100 fails a mandatory requirement that no implemented modification fixes.
       · DEMO-MFR-BRAVO [SYNTHETIC] BRV-CW 100 would deliver only 90.45 m3/h when system resistance rises (e.g. fouled strainers, partly closed valves) — below the requi
[03] verify_candidate(configuration=$ref:cfg_C, system=$ref:system) -> PARTIAL in 82 ms
       · DEMO-MFR-CHARLIE [SYNTHETIC] CHL-HS 100-260 cannot be assessed yet — critical data is missing.
       · Missing evidence for DEMO-MFR-CHARLIE [SYNTHETIC] CHL-HS 100-260: Low resistance: NPSH margin cannot be verified — missing NPSHr curve (no npshr curve supplied 
       · Missing evidence for DEMO-MFR-CHARLIE [SYNTHETIC] CHL-HS 100-260: Nominal: NPSH margin cannot be verified — missing NPSHr curve (no npshr curve supplied for con
[04] verify_candidate(configuration=$ref:cfg_D, system=$ref:system) -> PARTIAL in 82 ms
       · DEMO-MFR-DELTA [SYNTHETIC] DLT-60 4x3 fails a mandatory requirement that no implemented modification fixes.
       · Missing evidence for DEMO-MFR-DELTA [SYNTHETIC] DLT-60 4x3: Low resistance: NPSH margin cannot be verified — missing NPSHr curve (no npshr curve supplied for co
       · Missing evidence for DEMO-MFR-DELTA [SYNTHETIC] DLT-60 4x3: Nominal: NPSH margin cannot be verified — missing NPSHr curve (no npshr curve supplied for configura
   model gemini-3.8-flash: 2 tool call(s), 102766 ms, tokens in/out (10499, 89)
[05] screen_speed_or_impeller_change(configuration=$ref:cfg_B, system=$ref:system) -> NEEDS_HUMAN in 1853 ms
       · DEMO-MFR-BRAVO [SYNTHETIC] BRV-CW 100 does not work as offered, but would be expected to at 1458.77–1464.5 rpm (drive output 50.3–50.5 Hz) or with a 231.39–232.
[06] generate_technical_clarification(candidate_id=cfg_C, case_id=case_chwp001, engineering_result=$ref:verify_candidate_3) -> OK in 737 ms
       mailbox: SIMULATED supplier reply received for cfg_C (demo e-mail, untrusted until verified): configuration revision 2 adds the requested data. Stored as $ref:cfg_C_rev2. Reverify it before ranking (evaluate_modification with $ref:spool_plan_cfg_C if that modification was needed).
   model gemini-3.8-flash: 2 tool call(s), 57401 ms, tokens in/out (11779, 98)
[07] evaluate_modification(configuration=$ref:cfg_C_rev2, modification=$ref:spool_plan_cfg_C, system=$ref:system) -> OK in 189 ms
       · DEMO-MFR-CHARLIE [SYNTHETIC] CHL-HS 100-260 could work, but only with the listed modification, evidence or approvals.
       · The discharge spool addresses the connection mismatch, pending piping and support approvals.
[08] verify_candidate(modification=$ref:spool_plan_cfg_C, system=$ref:system, configuration=$ref:cfg_C_rev2) -> OK in 162 ms
       · DEMO-MFR-CHARLIE [SYNTHETIC] CHL-HS 100-260 could work, but only with the listed modification, evidence or approvals.
       · The discharge spool addresses the connection mismatch, pending piping and support approvals.
   model gemini-3.8-flash: 1 tool call(s), 91315 ms, tokens in/out (14414, 74)
[09] level_bids(quotes=$ref:quotes, technical_status={"cfg_A": "DIRECT_EQUIVALENT", "cfg_B": ) -> OK in 38 ms
       · cfg_B's quote of INR 180,000 leaves out items worth about INR 32,000 (freight, unloading, commissioning…), so its real cost is INR 212,000.
       · cfg_B: HIGH_ADVANCE — 100% advance payment requested (> 50%)
       · cfg_B: LEAD_TIME_TRIGGER — Lead time counts from drawing approval, not from PO — adds approval time
   model gemini-3.8-flash: 2 tool call(s), 97787 ms, tokens in/out (15542, 66)
[10] calculate_installed_cost(quote=$ref:quote_cfg_A) -> PARTIAL in 28 ms
       · The full installed cost cannot be stated yet — missing: installation and commissioning cost.
[11] calculate_installed_cost(quote=$ref:quote_cfg_C, modification=$ref:spool_plan_cfg_C) -> PARTIAL in 4 ms
       · The full installed cost cannot be stated yet — missing: installation and commissioning cost.
   model gemini-3.8-flash: 2 tool call(s), 49428 ms, tokens in/out (16336, 108)
[12] forecast_readiness(target_day=21, activities=$ref:activities_cfg_A, candidate_id=cfg_A, quote=$ref:quote_cfg_A) -> OK in 49 ms
       · Likely ready between day 41 and day 60 (middle estimate day 48); about 0% chance of being ready by day 21. Main driver: delivery. In the slowest 10% of runs, Eq
[13] forecast_readiness(candidate_id=cfg_C, target_day=21, quote=$ref:quote_cfg_C, activities=$ref:activities_cfg_C) -> OK in 17 ms
       · Likely ready between day 18 and day 25 (middle estimate day 20); about 58% chance of being ready by day 21. Main driver: delivery. In the slowest 10% of runs, E
   model call failed with HTTP 503 (transient); retrying in 20 s
   model call failed with HTTP 503 (transient); retrying in 45 s
   model call failed with HTTP 503 (transient); retrying in 90 s
   model gemini-3.8-flash: 1 tool call(s), 218765 ms, tokens in/out (17210, 374)
[14] rank_substitutions(candidates=[
  {
    "candidate_id": "cfg_A",
    ") -> OK in 38 ms
       · Recommended for review: cfg_C (on the Pareto front; likely ready by the target day (P=58%); CONDITIONAL: modifications/evidence/approvals outstanding; unknown: 
       · cfg_B excluded: INCOMPATIBLE — not ranked (hard constraint or missing critical evidence)
       · cfg_D excluded: INCOMPATIBLE — not ranked (hard constraint or missing critical evidence)
   model gemini-3.8-flash: 0 tool call(s), 118706 ms, tokens in/out (18923, 1136)
[15] check_release(snapshot(cfg_C)) -> OK in 35 ms  — run by the stand-in, not the model: what blocks ordering right now?
       · Release blocked by 11 condition(s).
       · unresolved mandatory check (needs evidence or ENGINEERING_CLEARANCE): nozzle_loads — Pump nozzle loads: not implemented in this prototype — requires specialist 
       · unresolved mandatory check (needs evidence or ENGINEERING_CLEARANCE): pipe_stress — Pipe stress: not implemented in this prototype — requires specialist review
### Recommended Substitute

**Candidate cfg_C (DEMO-MFR-CHARLIE CHL-HS 100-260, Revision 2 with Discharge Spool)**  
- **Classification:** `CONDITIONAL_EQUIVALENT` (Rank 1)

---

### Why (Tool Output Evidence)

1. **Schedule Performance (Target Day 21):**
   - **cfg_C:** P50 ready day is **20.26 days** (P10: 18.47 d, P90: 25.17 d; point estimate 18 d) with a **58.44% probability** of meeting the day-21 deadline.
   - **cfg_A:** P50 ready day is **48.21 days** (P10: 40.94 d, P90: 60.24 d) with **0% probability** of meeting day 21. cfg_C is ready **~28 days earlier**.

2. **Commercial & Cost Breakdown:**
   - **cfg_C:** Quoted/leveled equipment cost of **INR 230,000** plus **INR 40,000** for the discharge spool modification = **INR 270,000**.
   - **cfg_A:** Leveled equipment total is **INR 260,000** (a difference of INR 10,000 for 28 days of schedule recovery).
   - *(Note: Full installed cost remains PARTIAL because site installation and commissioning costs are not yet quoted/known).*

3. **Hydraulic Envelope (Post-Modification):**
   - Re-solved envelope with modification $\Delta K = 0.0001\text{ m/(m}^3\text{/h)}^2$ (max velocity 3.64 m/s) meets all flow windows:
     - **Nominal:** 99.24 m³/h @ 35.45 m head, 12.29 kW shaft power, 13.47 kW electrical.
     - **Low resistance:** 107.74 m³/h @ 30.18 m head, 11.42 kW shaft power, 12.53 kW electrical (NPSHa 41.13 m vs NPSHr 4.37 m).
     - **High resistance:** 92.48 m³/h @ 39.34 m head, 12.78 kW shaft power, 14.01 kW electrical (within the 91–105 m³/h requirement).

4. **Status of Other Candidates:**
   - **cfg_A:** `DIRECT_EQUIVALENT`, but excluded from first preference due to late readiness (Day 48.21 P50; 0% chance by Day 21).
   - **cfg_B:** `INCOMPATIBLE` — fails mandatory flow requirement at high resistance (delivers 90.45 m³/h vs required 91–105 m³/h). Affinity screening estimated it would need 1458.8–1464.5 rpm (50.3–50.5 Hz) or a 231.4–232.3 mm impeller, but this is an uncertified estimate and cannot upgrade the candidate.
   - **cfg_D:** `INCOMPATIBLE` — fails supply voltage (460 V vs 415 V), frequency (60 Hz vs 50 Hz), and discharge connection size (DN80 vs DN100).

---

### What Must Happen Before Ordering

Because cfg_C is classified as `CONDITIONAL_EQUIVALENT`, the following clearances and engineering sign-offs are required before an order can be released:

1. **Discharge Spool & Piping Approvals:**
   - Piping engineering approval of the discharge spool layout to accommodate the side-horizontal discharge converting to top-vertical.
   - Pipe stress and pump nozzle load clearance (unsupported analysis).
2. **Specialist Engineering Sign-Offs (Unsupported Analyses):**
   - **Civil / Structural:** Clearance for foundation plinth and anchor bolt layout (weight 325 kg, footprint 1280 × 540 mm).
   - **Electrical:** Confirmation of feeder cabling, starter/VFD sizing, and protection settings for 15 kW motor (FLA 27.2 A, 415 V, 50 Hz, 3 ph).
   - **Hydraulic:** Hydraulic transients (water hammer) clearance.
3. **Balancing & Commissioning Targets:**
   - Transmit re-solved system operating setpoints (92.48 / 99.24 / 107.74 m³/h) to the commissioning and balancing team.
4. **Tool Status Notice:**
   - No tools returned `STUB`. Tools `calculate_installed_cost` and `verify_candidate` on initial unverified submittals returned `PARTIAL` where data was incomplete.

----------------------------------------------------------------------------------------------------
Checked by the stand-in (deterministic, from tool outputs; not the model's words)
----------------------------------------------------------------------------------------------------
- cfg_A (as offered): DIRECT_EQUIVALENT
- cfg_B (as offered): INCOMPATIBLE
- cfg_C rev 2 (as offered): CONDITIONAL_EQUIVALENT
- cfg_D (as offered): INCOMPATIBLE
- Clarification asked of cfg_C's supplier; SIMULATED reply received ($ref:cfg_C_rev2), reverified
- Numbers in the answer: all found in tool outputs
- Release check on the top-ranked option cfg_C: 11 blocking condition(s) (first 8 shown):
    * unresolved mandatory check (needs evidence or ENGINEERING_CLEARANCE): nozzle_loads — Pump nozzle loads: not implemented in this prototype — requires specialist review
    * unresolved mandatory check (needs evidence or ENGINEERING_CLEARANCE): pipe_stress — Pipe stress: not implemented in this prototype — requires specialist review
    * unresolved mandatory check (needs evidence or ENGINEERING_CLEARANCE): foundation_structural — Foundation / structural: not implemented in this prototype — requires specialist review
    * unresolved mandatory check (needs evidence or ENGINEERING_CLEARANCE): hydraulic_transients — Hydraulic transients (water hammer): not implemented in this prototype — requires specialist review
    * unresolved mandatory check (needs evidence or ENGINEERING_CLEARANCE): protection_coordination — Electrical protection coordination: not implemented in this prototype — requires specialist review
    * unresolved mandatory check (needs evidence or ENGINEERING_CLEARANCE): spool:Pump nozzle loads — Pump nozzle loads for the spool: not implemented — requires specialist review
    * unresolved mandatory check (needs evidence or ENGINEERING_CLEARANCE): spool:Pipe supports / pipe stress — Pipe supports / pipe stress for the spool: not implemented — requires specialist review
    * engineering (technical) approval not recorded for the current configuration/requirements
- Nothing was approved, sent or ordered by the stand-in.

15 MCP tool calls, total 830.9 s. Engineering/commercial numbers came from deterministic tools (model_used=None).
```
