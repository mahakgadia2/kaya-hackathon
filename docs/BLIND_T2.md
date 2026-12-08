# T2 blind set: 30 pumps + 30 low-voltage switchgear cases (synthetic, sealed key)

This measures whether Equiva gets the verdict right on documents written in styles it was not developed against,
and compares it with a one-prompt LLM baseline. Everything in `data/blind/t2/` is synthetic and labelled
`SYNTHETIC BLIND-TEST`; the manufacturers are `BLIND-MFR-*`.

## Protocol

1. **Sealed key.** The expected verdicts were computed in closed form by a generator that uses math/NumPy/SciPy
   only, no Equiva code. The generator and `answer_key.json` are kept **outside the repository** until the run below
   is committed. Published first:

   `answer_key.json sha256 = 28a1e2c039f0f329ab246cdc207df3dda9e64ac56766ae206de3dfad1a3f95e2`

2. **Generic changes only, before generation.** The switchgear reader was generalised (units, synonyms, table cells)
   in commit `97d2cbe`, and the "a repair that fails makes the verdict fail" rule was added in `4484a41`, both
   **before** the package was generated, with tests whose values are unrelated to the package.
3. **One frozen run.** `scripts/run_blind_t2.py` runs every case once through `screen_substitution` and through the
   baseline, and writes `docs/BLIND_T2_RESULTS.json` (it refuses to overwrite it). That file records the code commit.
4. **Reveal and score.** The key and generator are then committed to `data/blind/t2/_key/`; anyone can check the hash.
   `scripts/score_blind_t2.py` computes accuracy, false accepts and field accuracy with Wilson 95 % intervals.
   **Misses are published as misses**, not fixed and re-run under the same name.

**Amendment, 8 Dec 12:15 IST, before any result was scored or the key revealed.** The first attempt at step 3
(started about 11:45 IST on commit `4ad6076`) was stopped at case Q3-4. The free daily quota of `gemini-3.5-flash`
ran out after 24 live calls (429 RESOURCE_EXHAUSTED at 06:37 UTC). From Q2-5 on, model calls failed, so the
recorded verdicts would have been quota artefacts. It wrote no results file. Its console output is kept unedited in
`docs/BLIND_T2_ATTEMPT1_ABORTED.txt`.
- The runner now records a case whose model calls failed as `not_run` with the error, never as an answer. It also
  takes `--baseline-model`.
- The frozen run is recorded in two parts, each once:
  - `docs/BLIND_T2_RESULTS_switchgear.json`: Equiva needs no model. The baseline runs on `gemini-2.5-flash`, whose
    free quota was unused that day, because `gemini-3.5-flash`'s was spent.
  - `docs/BLIND_T2_RESULTS_pumps.json`: run after the free quota resets (midnight Pacific = 13:30 IST). Q1-Q2 replay
    the outputs recorded in the first attempt (marked cached). Cases the quota cannot cover are `not_run`.
- Before the switchgear part, the runner was smoke-tested on S1-1 and S1-2 with `--no-baseline`, writing to a scratch
  file. Nothing in Equiva changed after it.
- Equiva code changed between `4ad6076` and the recorded runs by T5 and T6 only:
  - `llm.py` gained an Ollama branch, with Gemini behaviour and cache keys unchanged;
  - a forecast option and a new tool were added.
- The switchgear reader and `screen_substitution` are unchanged. Each results file records its commit.

**Amendment 2, 12:12 IST, before any scoring or reveal.** The switchgear part ran at 12:10 IST on commit `8aed7f3`:
- All 30 Equiva verdicts were recorded (no model needed).
- Every baseline call failed with 404, because `gemini-2.5-flash` is "no longer available to new users". The 30
  baselines are recorded as not run.
- The switchgear baseline is therefore run once more, as a supplementary part
  (`docs/BLIND_T2_RESULTS_switchgear_baseline.json`), on `gemini-3.5-flash-lite`:
  - it is the free model this key can still call (a one-call probe of `gemini-3.6/3.7/3.8-flash` returned 429/503);
  - Equiva's switchgear answers in that file are recomputed and must match the first file;
  - the scorer takes Equiva from the first file and the baseline from the second.
- `gemini-3.5-flash-lite` is a lighter model than the `gemini-3.5-flash` used for the pump baseline. The switchgear
  comparison therefore favours Equiva, and the score says so.

**Amendment 3, 12:20 IST, before the pump part and before any scoring or reveal.**
- The supplementary switchgear baseline ran all 30 cases on `gemini-3.5-flash-lite` (commit `ad76756`, 30 live calls,
  none failed). Equiva's answers in it are identical to the recorded switchgear part.
- So that one baseline model covers all 60 cases, the pump part also runs its baseline on `gemini-3.5-flash-lite`.
  The aborted first attempt's pump baseline answers (`gemini-3.5-flash`, Q1-1 to Q2-4) are not scored.
- Equiva's own pump language steps use `gemini-3.5-flash`, the model configured for Equiva. They run after that
  model's free quota resets (13:30 IST); cases it cannot cover are recorded as not run.

**Amendment 4, 14:03 IST, after the pump part and before any scoring or reveal.** The pump part ran from 13:32 to
14:03 IST on commit `0bc79be` (Equiva on `gemini-3.5-flash`, baseline on `gemini-3.5-flash-lite`):
- 53 live model calls and 36 cached. Q1-1 to Q2-5 replayed Equiva's outputs recorded in the first attempt, as
  planned.
- One Equiva call failed (Q6-3, ERROR). That case is recorded as not run and is not scored as Equiva's answer.
- All 30 baseline calls answered.
- Nothing under `equiva/` changed between the switchgear parts and this run. `0bc79be` differs from `ad76756` in
  docs, the board, the new scorer `scripts/score_blind_t2.py` and one demo-client argument.

Honest limits, stated up front: the same agent wrote the generator and the code under test, so "unseen" means
written after the code was frozen, not written by a stranger. The pump cases need a live model to read the
documents; the switchgear cases use a rule-based reader and no model.

## Score, and what the misses mean (written after the reveal, 8 Dec 14:05 IST)

The full score, generated by the scorer, is [BLIND_T2_SCORE.md](BLIND_T2_SCORE.md). These are consistency checks,
not real-world accuracy.

| | Equiva | One-prompt baseline (`gemini-3.5-flash-lite`) |
|---|---|---|
| Verdict accuracy, all 60 | 37/59 = 63 % (95 % CI 50–74 %), 1 not run | 36/60 = 60 % (47–71 %) |
| False accepts (an unsafe candidate called acceptable) | **0/38 = 0 % (0–9 %)** | 8/39 = 21 % (11–36 %) |
| Confident wrong answers | **0/59** | 18/60 |
| Abstentions (INSUFFICIENT_EVIDENCE when the key decides) | 17/59 | 4/60 |

Every Equiva miss is an abstention or a more cautious verdict, never a wrong answer. The causes, from the published
per-case lists:
- **Pumps, casing pressure.** No generated project gives a system static pressure, so the casing-pressure check is
  UNKNOWN in every pump case. A clean pump can therefore reach CONDITIONAL at best, never DIRECT (Q1-1, Q2-1, Q5-1,
  Q6-1, Q6-5). The generator's key assumes that check is not needed. Equiva asks for the data instead.
- **Pumps, project Q3 (L/s, bar(a)).** The absolute suction pressure was not read, so NPSH margin is UNKNOWN for Q3-1,
  Q3-3 and Q3-5. Q3-3 is the NPSH-failure case, which Equiva therefore could not reject.
- **Pumps, project Q4 (US units).** The motor rating was not extracted from two datasheets (Q4-1, Q4-2). Q4-2 is the
  motor-overload case. The flange classes `Class 125` and `PN125` could not be compared automatically and went to an engineer.
- **Switchgear, reader gaps.** The rule-based reader left fields empty on table, prose and pipe-delimited datasheets.
  It left the main breaker rating empty in 18 of 30 cases and the interrupting ratings in 12. That gave 12
  abstentions. It extracted 1 field wrong in 416.
- **Baseline.** It accepted 8 of 17 unsafe switchgear candidates, including the overloaded 80 %-rated main (S4-2), the
  room too shallow for rear access (S1-4) and the floor overload (S4-3). On pumps it rejected 4 of 8 good pumps and
  called every off-curve candidate INCOMPATIBLE instead of asking for the missing curve data.

These misses stay as recorded. A fix made after the reveal can be re-run only under a new name, labelled as tuned on
this set.

**Labelled re-run with reader v2 (not the frozen run).** Reader v2 was committed at 12:16 IST, before the key was
revealed. It was tuned on the real public documents in [REAL_T2.md](REAL_T2.md), not on this set. Its switchgear cases
were re-run once (`docs/BLIND_T2_RESULTS_switchgear_v2_reader.json`, commit `740473b`) and scored with the same
baseline ([BLIND_T2_SCORE_v2_reader.md](BLIND_T2_SCORE_v2_reader.md)). Verdicts and field counts are identical to the
frozen run: 18 of 30, 0 of 17 unsafe accepted, 332 of 416 fields. The v2 fixes target option lists and metering lines
in master specifications, so they neither help nor hurt on these datasheets. The empty-field gaps remain.

**Reader v3, written after the reveal and tuned on this set (not a fresh measurement).** The switchgear misses had
three generic causes:
- `label | value` rows;
- a table label whose value is on the next line ("Main breaker" / "3000 A");
- sentences such as "the interrupting rating is 65 kA".

Reader v3 (commit `8bb43d8`) reads all three. The quote is still the exact matched line, checked against its page,
and a value with no unit stays UNKNOWN. New tests with other wording are in
`tests/engineering/test_switchgear_reader_v3.py`. Re-run once
([BLIND_T2_SCORE_v3_after_reveal.md](BLIND_T2_SCORE_v3_after_reveal.md)): 30 of 30 switchgear verdicts, 0 of 17
unsafe accepted, 415 of 416 fields. That figure shows the fix works on the documents that motivated it. **The headline
stays the frozen 18 of 30.** On the real public documents, v3 gives the same counts as v2
(`docs/REAL_T2_RESULTS_v3.json`: 103 of 106 fields, 2 of 8 filled-in values wrong).

## What is in the set

| | Pumps (30) | Switchgear (30) |
|---|---|---|
| Projects | 6 specs: SI m³/h, US gpm/ft/psia/hp, **L/s with bar(a)**; numbered, CSI, prose and **schedule-table** layouts | 6 specs: CSI, schedule table, dash list, numbered, **IEC-style wording**, prose; 208Y/120, 480Y/277, **600Y/347 V** |
| Candidates per project | 5: clean, motor overload, NPSH shortfall, operating point beyond the published curve, and one of: under-sized pump, wrong frequency, wrong voltage, second clean pump | 5 of: clean; 80 %-rated main that is fine or overloaded; interrupting rating below the retransfer fault; SCCR below the spec; NEMA/IP mismatch; wrong voltage class or frequency; cable entry with or without a pull section, or a pull section that no longer fits; rear access in a shallow room; egress; floor overload; missing interrupting / 100 % / weight data |
| Datasheet styles | one style per project | colon lines, **table cells split from values**, prose sentences, **US units (in, lb, kAIC, "65,000 A")**, **pipe-delimited** |
| Truth | closed-form operating points, NPSH margin, shaft power over the envelope | closed-form fault current per operating state, NEC 215.3 loading, NEC 110.26 working space and egress, floor load |

Every decisive margin in the key is at least 2 % away from its threshold.

## Inputs

`data/blind/t2/manifest.json` lists every case: spec, datasheet, curve table (pumps) and project data.
