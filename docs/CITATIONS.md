# Citation verification

Produced by `scripts/measure_citations.py` (no live model: recorded outputs or the rule-based reader).
Every requirement and datasheet value carries a verbatim excerpt and a page. A quote is **verified** when
it is found in the document's own text (long quotes anywhere after whitespace normalisation; quotes under
6 characters, such as `460 V`, only on the cited page and only as a whole match). An unverified quote
stays labelled UNVERIFIED and lowers the evidence-quality confidence score; it is never shown as checked.

| Run | Extraction mode | Spec quotes verified | Datasheet quotes verified | Numbers refused: not in their own quote |
|---|---|---|---|---|
| Demo case (spec + 4 datasheets), rule-based reader, no model | FIXTURE | 18 of 18 | 41 of 41 | 0 |
| Demo case, recorded gemini-2.5-flash outputs (the demo recording the hosted demo replays) | CACHED | 18 of 18 | 44 of 44 | 2 |
| Blind hold-out (spec + 4 datasheets, never seen while building), recorded gemini-3.8-flash run | CACHED | 16 of 16 | 48 of 48 | 0 |

Every quote was verified.

**Value-in-quote check (added 6 Dec 2026, after Track 03 entries ProcuraCast and TDSI showed it).** A
number extracted from a quote must appear in that quote, as written or as the same quantity in another
unit ("16 bar" supports 1600 kPa, within 0.5 %). A datasheet number that fails is labelled UNVERIFIED
and not used, so the configuration keeps its catalogue value; a spec requirement that fails is labelled
UNVERIFIED and kept, with a warning, because dropping it could hide a check.
Datasheet numbers outside the compliance lines (such as casing pressure) are not in the quote counts above.

Numbers refused:
- Demo case, recorded gemini-2.5-flash outputs (the demo recording the hosted demo replays): DMA-ES100-250.pdf: max_casing_pressure_kpa: the value 1600 bar is not in its own quote ('Max casing pressure: 16 bar') - marked UNVERIFIED and not used.
- Demo case, recorded gemini-2.5-flash outputs (the demo recording the hosted demo replays): CHL-HS100-260.pdf: max_casing_pressure_kpa: the value 1600 bar is not in its own quote ('Max casing pressure: 16 bar') - marked UNVERIFIED and not used.

"1600 bar" means the model returned 1600 with the unit bar for a page that says 16 bar. Before the
check, that entered the pump configuration as 160,000 kPa; the casing-pressure check still passed,
but showed the wrong limit. Now the configuration keeps the catalogue's 1600 kPa.

**Disclosure.** The short-quote rule was added on 6 Dec 2026, after inspecting this blind run: before
it, 36 of 48 blind datasheet quotes verified. The 12 others were `460 V`, `60 Hz` and `3 ph` (on each
page as "Motor: 20 hp, TEFC, 460 V, 60 Hz, 3 ph"), refused only for being under 6 characters. So the
blind datasheet row is no longer a hold-out measurement of the verifier. The verdicts in
docs/BLIND_RESULTS.md are unchanged: verification status labels evidence; it does not decide a check.

A planted fabricated quote ("Design flow: 250 m3/h at 60 m") is rejected:
`tests/product/test_product.py::test_fabricated_citation_is_detected`. So is a real quote with one
number changed ("65 kA" made "100 kA"), even past its first 40 characters, where the verifier
tolerates a trimmed or reworded tail only if every number still matches in order. Short-quote and
changed-number rules: `tests/engineering/test_citation_short_quotes.py`.
