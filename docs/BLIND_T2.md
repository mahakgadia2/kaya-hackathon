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

Honest limits, stated up front: the same agent wrote the generator and the code under test, so "unseen" means
written after the code was frozen, not written by a stranger. The pump cases need a live model to read the
documents; the switchgear cases use a rule-based reader and no model.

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
