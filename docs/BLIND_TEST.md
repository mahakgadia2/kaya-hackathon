# Blind hold-out test: "Hospital Beta" (synthetic)

This tests whether Equiva gets the answer right on inputs **written in a style it was never developed against**. It
is not another run on the demo case. The package is in `data/blind/beta/`. Everything in it is synthetic and
labelled as such.

## What is different from the demo case

| | Demo (Data Centre Alpha) | Blind (Hospital Beta) |
|---|---|---|
| Units | m³/h, m, kPa, °C, kW, DN | **US gpm, ft, psia/psig, °F, hp, inches** |
| Spec layout | numbered clauses 1–6, Rev A + B addendum | CSI "PART 2 – PRODUCTS" style, 2 pages, US Letter |
| Scenarios | "Low / Nominal / High resistance" | "Case 1 / 2 / 3", with K in ft/gpm² |
| Pump curves | analytic polynomials in the catalogue | **curve tables (CSV)** with published ranges |
| Candidates | 3 pumps + 1 wrong-frequency pump | 4 pumps, plus a **chiller** spec, which must be handed off |

## Protocol

1. **Sealed key.** The expected answers were computed in closed form, with NumPy/SciPy only and no Equiva code. They
   are stored **outside the repository**, together with the generator. The SHA-256 of the answer key is published
   here first:

   `answer_key.json sha256 = eb1f80ae84ec2e0e14bf7f7c17a5f20ed5db2599ec3e0a5f4b8d16996c29d5e8`

2. **Generic changes only, made before generation.** Before generating the package, generic US-unit support was
   added to the product code:
   - psia/psig
   - scenario K and flow ranges in US gpm or ft, converted exactly
   - datasheet psi, ft, °F, hp, lb and inches
   - bare "GPM" is still refused as ambiguous

   These changes are covered by `tests/product/test_units_us.py`, whose values are unrelated to the package. No code
   reads the package except `scripts/run_blind.py`.
3. **One frozen run.** Choose a commit, do not change code afterwards, and run:

   ```
   .venv\Scripts\python scripts\run_blind.py --package data/blind/beta
   ```

   This writes `docs/BLIND_RESULTS.md` and `.json`. Commit them, with the code commit hash shown in the file, before
   anyone opens the key. A live Gemini model is needed for document extraction: the rule-based FIXTURE parser is
   only written for the demo spec layout, so in FIXTURE mode the expected outcome is "cannot extract", reported
   honestly. Each run makes about 5–6 model calls.
4. **Reveal.** Mahak commits `answer_key.json` and the generator into `data/blind/beta/_key/`. Anyone can check
   the SHA-256 and compare it with `BLIND_RESULTS.md`. Misses are reported as misses, not fixed and re-run under
   the same name.

## Inputs, per candidate

```
spec:        data/blind/beta/spec_beta.pdf
datasheet:   data/blind/beta/P<n>_datasheet.pdf
curve table: data/blind/beta/P<n>_curve.csv        (q_gpm_us, head_ft, efficiency_pct, npshr_ft)
project:     data/blind/beta/project_data_beta.json (suction/discharge pipe IDs, density, vapour pressure)
hand-off:    data/blind/beta/spec_gamma_chiller.pdf (not a pump)
```

---

## Result: original frozen run (commit `8ac7c42`, live `gemini-3.8-flash`, run by Udit before the key was opened)

The key was revealed afterwards in `data/blind/beta/_key/`, together with its generator. The SHA-256 of
`answer_key.json` matches the hash published above: `eb1f80ae…d5e8`.

| Case | Expected (closed form) | Equiva | Match |
|---|---|---|---|
| P1 | DIRECT_EQUIVALENT | CONDITIONAL_EQUIVALENT | ✗ **miss (conservative, not unsafe)** |
| P2 | INCOMPATIBLE: shaft power 12.12 kW > 15 hp motor at Case 1 | INCOMPATIBLE: motor_loading @ Case 1 | ✓ |
| P3 | INCOMPATIBLE: NPSH margin 3.11 ft < 5 ft at Case 1 | INCOMPATIBLE: npsh_margin @ Case 1 | ✓ |
| P4 | INSUFFICIENT_EVIDENCE: Case 1 point 442.8 gpm beyond the published 420 gpm | INSUFFICIENT_EVIDENCE: no operating point inside the verified curve at Case 1 | ✓ |
| Chiller | OUT_OF_SCOPE | OUT_OF_SCOPE | ✓ |

**Verdicts: 4 of 5 correct. No incompatible pump was accepted, and the miss was a conservative CONDITIONAL, not an
acceptance.**

**Operating points: 11 of 12 match the closed form within 0.03 m³/h.** The twelfth is P4 Case 1, which is correctly
reported as having no point inside the published curve. For example, P1 Case 1 is 100.14 vs 100.139 m³/h, and P3
Case 3 is 84.11 vs 84.111 m³/h. The small differences come from interpolating the tabulated head curve. All of this
came from a US-unit spec in a layout the code had never seen.

**Why P1 was missed.** Two generic defects, both found from the output itself:
1. **ASME flange classes.** The interface rule understood only EN 1092 PN classes, so "Class 125" vs "Class 125" was
   UNKNOWN for every pump. Udit spotted this in the run output *before* the reveal and fixed it in `7e4e393`
   (generic tests).
2. **Footprint units.** Datasheet footprints were converted from inches to mm, but the spec's "60 × 30 in" limit was
   compared as if it were mm. That produced a false "undeclared deviation" on a *preferred* (non-mandatory) item.
   Found by Mahak at the reveal by replaying the recorded model outputs.

Both are fixed in later commits. The original result above stays as recorded and is not overwritten.

## Post-fix replay (labelled, not a new blind result)

[`BLIND_RESULTS_postfix.md`](BLIND_RESULTS_postfix.md) replays the **same recorded `gemini-3.8-flash` outputs** from
the frozen run, on code that includes both fixes: `7e4e393` (flange classes) and the footprint-unit fix. No live
model calls are made, and only the deterministic code differs.

Result: **5 of 5 verdicts match the key** (P1 is now DIRECT_EQUIVALENT), and the operating points are unchanged.
This shows the two fixes address the misses. It is not a fresh blind test, because the key was known when the fixes
were made. The headline blind number stays **4 of 5, with 0 unsafe acceptances**.

## How to check it yourself (no key, no API calls)

```
git show HEAD:data/blind/beta/_key/answer_key.json | sha256sum      # = eb1f80ae…d5e8, the hash published above
python scripts/run_blind.py --note "REPLAY on current code"           # with GEMINI_MODEL=gemini-3.8-flash in .env
```

The second command replays the frozen run's recorded `gemini-3.8-flash` outputs from `.llm_cache/` on the current
code, and writes `docs/BLIND_RESULTS_rerun.md`. `docs/BLIND_RESULTS.md` is the once-only record: the script refuses
to overwrite it. With a different `GEMINI_MODEL` and no key, the spec cannot be read (FIXTURE mode only knows the
demo layout), so the pumps come out INSUFFICIENT_EVIDENCE. That is the honest no-model result, not a regression.
