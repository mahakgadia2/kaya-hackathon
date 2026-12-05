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
