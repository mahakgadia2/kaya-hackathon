# T2 real public documents: switchgear reader on 10 published PDFs (first run, unedited)

Run 2026-12-08T11:58:35 IST on commit `9bba1ef` by `scripts/run_real_t2.py`. No language model (the switchgear reader is rule-based). Truth: `data/real_public/t2_switchgear/manifest.json`, transcribed by hand and committed (9bba1ef) before the reader ran on any of these documents. The same agent wrote the reader and the truth. The PDFs are not in the repository; the script downloads each from its URL and checks its SHA-256.

**What these documents are.** Eight are owner or agency master specifications for switchboards and two are manufacturer product sheets. Master specs mostly leave ratings to the drawings or offer bracketed options, and product sheets give ranges. So most fields have no single stated value, and the right answer is to leave them empty (UNKNOWN). This set mainly tests whether the reader invents values; only 7 fields state one value.

| Measure | Result |
|---|---|
| Field accuracy (stated value found, or empty kept empty) | 93/106 (88%; 95 % CI 80%–93%) |
| Stated values found | 6/7 (86%; 95 % CI 49%–97%) |
| Fields with no single value left empty | 87/99 (88%; 95 % CI 80%–93%) |
| Extracted values that are wrong (invented or different) | 12/18 (67%; 95 % CI 44%–84%) |
| Citation validity (quote on the cited page and contains the value) | 15/19 (79%; 95 % CI 57%–91%) |
| Specs recognised as switchgear | 0/8 (0%; 95 % CI 0%–32%) |
| Fields not scored (ambiguous in the document) | 2 |

## Reading the results

- **Citations.** 19 of 19 quotes were found again on the page they cite. The 4 that fail the value check
  are all `phases` quotes where the number is a word ('three-phase', 'Single-phase'). The scorer's numeric check
  (`docs.value_in_quote`) reads digits only. So these 4 quotes do contain the value as a word; whether the
  value is the right requirement is scored separately under field accuracy. The script is left as it ran.
- **Why so many invented values.** Four patterns cause 12 of 13 misses: bracketed editor options taken as the requirement
  ('[480Y/277 V] [208Y/120 V]'); one alternative of an 'or' taken ('480/277 or 208/120'); a metering or
  instrument-transformer line taken for the system ('3-phase total', '120 V, 60 Hz'); and the first value of a
  product range ('Type 1 or 3R', 'IP31- IP54'). On the blind set the reader leaves conflicting values UNKNOWN. Here,
  when only one value appears it is accepted, even inside an option list.
- **Recognition.** `looks_like_switchgear` needs a bus rating sentence. Master specs leave the bus rating to the
  drawings, so none of the 8 specs would be routed to the switchgear class by `screen_substitution` without
  `equipment_type="switchgear"`.
- **What it means for a user.** Run on a real master spec, the switchgear screen gives a mostly UNKNOWN system
  description, and a few wrongly filled fields that an engineer must strike. The UNKNOWN fields block release, as
  designed. The wrongly filled ones are the risk this run measured.

## Every miss

| Document | Field | Outcome | Truth | Read | Quote (page) |
|---|---|---|---|---|---|
| txst | nominal_voltage_v | false_extraction | None | 208.0 | 208/120 volt, three-phase, solidly grounded wye, 60 Hz system. The switchboard shall be de (p1) |
| txst | voltage_to_ground_v | false_extraction | None | 120.0 | 208/120 volt, three-phase, solidly grounded wye, 60 Hz system. The switchboard shall be de (p1) |
| columbia | phases | false_extraction | None | 1 | b. Single-phase protection (p1) |
| uh2018 | phases | false_extraction | None | 3 | 2) Current, per phase RMS and 3-phase average. (p4) |
| uh2018 | frequency_hz | false_extraction | None | 60.0 | metering and relay devices, 60 Hz. (p4) |
| nu | nominal_voltage_v | false_extraction | None | 480.0 | Nominal System Voltage:  [480Y/277 V] [208Y/120 V]. (p5) |
| nu | voltage_to_ground_v | false_extraction | None | 277.0 | Nominal System Voltage:  [480Y/277 V] [208Y/120 V]. (p5) |
| nu | wires | missed | 4 | None |  |
| nu | frequency_hz | false_extraction | None | 60.0 | Potential Transformers:  IEEE C57.13; 120 V, 60 Hz, disconnecting type with integral (p9) |
| cps | phases | false_extraction | None | 3 | Real power (kW):  For each phase, 3-phase total. (p7) |
| ufgs | phases | false_extraction | None | 3 | a.  Voltage rating:  [480Y/277][208Y/120][_____] volts AC, [three-phase, (p12) |
| iem | enclosure | false_extraction | None | NEMA 1 | Type 1 or 3R enclosures (p1) |
| vertiv2 | enclosure | false_extraction | None | IP31 | Enclosure Rated IP31- IP54 (p2) |

## Per document

| Document | Publisher | Right | Missed | Wrong / invented | Warnings |
|---|---|---|---|---|---|
| [txst](https://docs.gato.txst.edu/141371/26_24_13-Switchboards.pdf) (spec) | Texas State University | 7 | 0 | 2 | 0 |
| [columbia](https://cufo.columbia.edu/sites/cufo.columbia.edu/files/content/ELEC_SECTION_262413_-_SWITHCBOARDS.pdf) (spec) | Columbia University Facilities | 8 | 0 | 1 | 0 |
| [duke](https://facilities.duke.edu/sites/default/files/26%2024%2000_Switchboards%20and%20Panelboards.pdf) (spec) | Duke University Facilities | 9 | 0 | 0 | 0 |
| [uh2018](https://www.uh.edu/facilities-planning-construction/vendor-resources/owners-design-criteria/master-specs/pdf/26-24-13-low-voltage-switchboards.pdf) (spec) | University of Houston | 5 | 0 | 2 | 1 |
| [nu](https://northwestern.edu/facilities/docs/construction/design_guidelines/26_electrical/NU_26%202413%20-%20SWITCHBOARDS.pdf) (spec) | Northwestern University | 5 | 1 | 3 | 1 |
| [cps](https://www.cps.edu/globalassets/cps-pages/services-and-supports/school-facilities/facilities-standards/cps-infrastructure-handbook/electrical/262413_switchboards.pdf) (spec) | Chicago Public Schools | 8 | 0 | 1 | 0 |
| [ufgs](https://www.wbdg.org/FFC/DOD/UFGS/UFGS%2026%2024%2013.pdf) (spec) | USACE / NAVFAC / AFCEC (via WBDG) | 8 | 0 | 1 | 2 |
| [vanca](https://www.wbdg.org/FFC/VA/VANCAS/VANCA262413.pdf) (spec) | U.S. Department of Veterans Affairs (via WBDG) | 9 | 0 | 0 | 0 |
| [iem](https://www.iemfg.com/system/uploads/fae/file/asset/112/IEM-ProductSheet-LV-SwitchboardUL891-20250402-NEW.pdf) (datasheet) | IEM (Industrial Electric Mfg.) | 17 | 0 | 1 | 0 |
| [vertiv2](https://www.vertiv.com/492e42/globalassets/images/vertiv-e_i-lvswitchgear-br-en-na-sl-70902-web_366894_0.pdf) (datasheet) | Vertiv | 17 | 0 | 1 | 0 |

Each field outcome, quote and page is in `docs/REAL_T2_RESULTS.json`. Misses are published as misses and are not fixed under this run's name.

## After the run: reader v2 (tuned on these documents, so not a blind result)

The four patterns above were fixed in the reader:
- options in square brackets and values next to an 'or' (also across a line break) are reported and left empty;
- several values on one line are a conflict;
- metering, instrument-transformer, coil and relay lines no longer set the system voltage, phases, wires or frequency;
- a heading that names switchboards or section 26 24 13 is enough to recognise a switchgear spec, unless a pump is
  mentioned.

New generic tests are in `tests/engineering/test_switchgear_reader_v2.py`. They use synthetic text and values
unrelated to these documents. The same 10 documents were then re-run once with
`scripts/run_real_t2.py --out docs/REAL_T2_RESULTS_v2.json`. **Because the fixes were made after seeing these misses,
the v2 numbers show the fixes work on the documents that motivated them; they are not a fresh measurement.** A fresh
set of documents would be needed for that.

| Measure | First run (v1, recorded) | v2 (after fixes) |
|---|---|---|
| Field accuracy | 93/106 (88%; 95 % CI 80%–93%) | 103/106 (97%; 95 % CI 92%–99%) |
| Stated values found | 6/7 (86%; 95 % CI 49%–97%) | 6/7 (86%; 95 % CI 49%–97%) |
| Fields with no single value left empty | 87/99 (88%; 95 % CI 80%–93%) | 97/99 (98%; 95 % CI 93%–99%) |
| Extracted values that are wrong | 12/18 (67%; 95 % CI 44%–84%) | 2/8 (25%; 95 % CI 7%–59%) |
| Quotes on the cited page | 19/19 | 9/9 |
| Specs recognised as switchgear | 0/8 (0%; 95 % CI 0%–32%) | 6/8 (75%; 95 % CI 41%–93%) |

**Reader v3** (after the blind-set reveal; see docs/BLIND_T2.md) adds `label | value` rows, table labels with the
value on the next line and "is" sentences. Re-run on these 10 documents (`docs/REAL_T2_RESULTS_v3.json`): every
count is the same as v2.

Remaining v2 misses:

| Document | Field | Outcome | Truth | Read | Quote |
|---|---|---|---|---|---|
| uh2018 | wires | false_extraction | None | 4 | 6) Data update time 0.817 S (4 wire) |
| nu | wires | missed | 4 | None |  |
| ufgs | frequency_hz | false_extraction | None | 60.0 | IEEE C57.13.  Provide single ratio transformers, 60 hertz, [_____] to |
