# Blind package results - POST-FIX REPLAY of the frozen run’s recorded gemini-3.8-flash outputs (no live model calls; only the code differs)

- Package: `data\blind\beta` · command: `python scripts/run_blind.py --package data\blind\beta`
- Code: commit `9d274f8` · run 2026-12-05 15:53 local · Python 3.12.10 · LLM: no live calls (recorded gemini-3.8-flash outputs from the frozen run, replayed from .llm_cache)

| Case | Verdict | Operating flow by scenario | Fails | Cannot check yet | Extraction mode | Wall time |
|---|---|---|---|---|---|---|
| P1 | **DIRECT_EQUIVALENT** | Case 1: 100.14 m³/h; Nominal: 90.84 m³/h; Case 3: 83.19 m³/h | — | — | CACHED, DETERMINISTIC | 0.38 s |
| P2 | **INCOMPATIBLE** | Case 1: 101.57 m³/h; Nominal: 90.83 m³/h; Case 3: 82.33 m³/h | motor_loading@Case 1; motor_loading@envelope | — | CACHED, DETERMINISTIC | 1.17 s |
| P3 | **INCOMPATIBLE** | Case 1: 98.73 m³/h; Nominal: 90.84 m³/h; Case 3: 84.11 m³/h | npsh_margin@Case 1 | — | CACHED, DETERMINISTIC | 1.08 s |
| P4 | **INSUFFICIENT_EVIDENCE** | Case 1: —; Nominal: 90.84 m³/h; Case 3: 82.91 m³/h | — | motor_loading@Case 1; npsh_margin@Case 1; operating_flow@Case 1 | CACHED, DETERMINISTIC | 0.11 s |
| chiller (spec_gamma) | **OUT_OF_SCOPE** | — | — | — | — | 0.0 s |

## Plain-language summaries

**P1:** (as stated in the datasheet) P1_datasheet: DIRECT_EQUIVALENT — works in this system in every operating scenario checked; engineering sign-off is still needed for the analyses Equiva does not perform. Operating flow by scenario: Case 1 - minimum system resistance (all balancing valves open) 100.14 m3/h; Nominal 90.84 m3/h; Case 3 - maximum system resistance (strainers at change-out pressure drop) 83.19 m3/h. Engineering screening result requiring responsible engineering review; not an approval for purchase, fabrication or installation.

**P2:** (as stated in the datasheet) P2_datasheet: INCOMPATIBLE — does not work in this system as offered. Operating flow by scenario: Case 1 - minimum system resistance (all balancing valves open) 101.57 m3/h; Nominal 90.83 m3/h; Case 3 - maximum system resistance (strainers at change-out pressure drop) 82.33 m3/h. Fails: motor_loading [Case 1 - minimum system resistance (all balancing valves open)], motor_loading [envelope]. Speed/impeller change: No speed or impeller change within the usable range makes (as stated in the datasheet) P2_datasheet work in this system. Engineering screening result requiring responsible engineering review; not an approval for purchase, fabrication or installation.

**P3:** (as stated in the datasheet) P3_datasheet: INCOMPATIBLE — does not work in this system as offered. Operating flow by scenario: Case 1 - minimum system resistance (all balancing valves open) 98.73 m3/h; Nominal 90.84 m3/h; Case 3 - maximum system resistance (strainers at change-out pressure drop) 84.11 m3/h. Fails: npsh_margin [Case 1 - minimum system resistance (all balancing valves open)]. Speed/impeller change: No speed or impeller change within the usable range makes (as stated in the datasheet) P3_datasheet work in this system. Engineering screening result requiring responsible engineering review; not an approval for purchase, fabrication or installation.

**P4:** (as stated in the datasheet) P4_datasheet: INSUFFICIENT_EVIDENCE — cannot be judged yet: critical data is missing (listed below). Operating flow by scenario: Case 1 - minimum system resistance (all balancing valves open) no valid operating point; Nominal 90.84 m3/h; Case 3 - maximum system resistance (strainers at change-out pressure drop) 82.91 m3/h. Cannot be checked yet: operating_flow [Case 1 - minimum system resistance (all balancing valves open)], npsh_margin [Case 1 - minimum system resistance (all balancing valves open)], motor_loading [Case 1 - minimum system resistance (all balancing valves open)]. Needed: Case 1 - minimum system resistance (all balancing valves open): No intersection within verified curve range (pump head exceeds system head across the whole verified range; the operating point would lie above 95.3924 m3/h). Curve data covering the operating region is required; no extrapolation.; Case 1 - minimum system resistance (all balancing valves open): NPSH margin cannot be verified — missing no valid operating point; Case 1 - minimum system resistance (all balancing valves open): no operating point. Engineering screening result requiring responsible engineering review; not an approval for purchase, fabrication or installation.

**chiller (spec_gamma):** Out of scope: the specification never mentions a pump (it mentions: chiller). Equiva verifies centrifugal pumps only; this request needs a human engineer or a specialist for that equipment type. Nothing was screened.
