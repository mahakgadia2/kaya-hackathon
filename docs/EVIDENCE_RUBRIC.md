# Evidence-quality score (confidence_score)

`confidence_score` ∈ [0, 1] summarises **how good the evidence behind a result is**. It is *not* a calibrated
probability that the equipment will work. Critical missing evidence blocks approval regardless of the score.

Score = weighted mean of six factors, each 0–1:

| factor | weight | 1.0 | 0.5 | 0.0 |
|---|---|---|---|---|
| Source authority | 0.20 | manufacturer certified document / user-verified measurement | distributor document, catalogue | no source / unverifiable |
| Completeness | 0.25 | every input the check needs is present | some optional inputs missing | a required input missing |
| Extraction verification | 0.15 | human-verified or cross-checked (two sources agree) | single LLM/rule extraction, unverified | conflicting sources |
| Configuration consistency | 0.15 | all data locked to the same configuration code & revision | minor mismatch explained | data from a different configuration |
| Model applicability | 0.15 | inside verified curve domain and supported analysis | near domain edge (< 5 % margin) | outside domain / unsupported analysis |
| Known uncertainty | 0.10 | result far from any threshold | within 2 % of a threshold | uncertainty spans the threshold |

Rules:
- SYNTHETIC_DEMO data scores source authority 0.5 at most and is always labelled.
- Any factor at 0.0 on a mandatory check ⇒ `requires_human_review = true`.
- Result within 2 % of a mandatory threshold ⇒ `requires_human_review = true` (numerical uncertainty crosses the limit).
- Implement once in a shared helper (`equiva/engineering/confidence.py`, owner: engineering) and reuse it.
