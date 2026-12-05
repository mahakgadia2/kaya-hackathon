# Real public pump data through Equiva's proof (first run, unedited)

Run 2026-12-05 13:16 UTC on commit `d16b693` by `scripts/real_datasheet_showcase.py`. No language model was used.

**What is real and what is synthetic.** The two pumps are real products. Their head curves, motor power, supply, connections, limits and weights were transcribed by hand from the manufacturer's own published datasheet: [Pedrollo F - Close-coupled centrifugal electric pumps with flanges, 50 Hz datasheet (EN)](https://www.pedrollo.com/wp-content/uploads/schede-tecniche/EN/F_EN-datasheet_50Hz.pdf) (949,410 bytes, sha256 `4a2479f70625774d…`, retrieved 2026-12-05). Each value cites its page. The **system they are checked against is the synthetic demo project** (Data Centre Alpha: its spec, three operating scenarios and suction conditions). So this shows Equiva reading a real manufacturer's data and proving it against a duty, not a claim about any real building. Values the datasheet prints only as chart curves (efficiency, NPSHr) were not transcribed, so those checks are UNKNOWN by design.

**Dry run disclosed.** Before this recorded run, one dry run of this script on the same transcribed data (no data changed afterwards) exposed four defects, fixed first: (1) this report showed the solver's status instead of each scenario's flow check; (2) the business message said a pump delivering *too much* flow would deliver 'only' that flow; (3) the casing-pressure check ignored a published curve that starts at zero flow, which states the shutoff head; (4) a 400 V motor on a 415 V supply was a FAIL by exact equality, now UNKNOWN for an engineer (within ±5 %, IEC 60034-1 zone A). Fixes (2)-(4) left the benchmark accuracy rows and the blind verdicts unchanged.

Screening result requiring responsible engineering review; not an approval for purchase.

## Pedrollo F 80/160A (22 kW, 2900 rpm)

**Verdict: INCOMPATIBLE** · confidence (evidence quality) 0.60

| Scenario | Allowed flow | Operating point | Flow check |
|---|---|---|---|
| Low resistance | 100–115 m³/h | 123.76 m³/h at 38.29 m | FAIL |
| Nominal | 99–101 m³/h | 105.66 m³/h at 39.07 m | FAIL |
| High resistance | 91–105 m³/h | 93.59 m³/h at 39.42 m | PASS |

| Check | Status | Required (demo spec) | Real datasheet |
|---|---|---|---|
| operating_flow [Low resistance] | FAIL | 100-115 m3/h | 123.76 m3/h |
| operating_flow [Nominal] | FAIL | 99-101 m3/h | 105.66 m3/h |
| operating_flow [High resistance] | PASS | 91-105 m3/h | 93.59 m3/h |
| npsh_margin [Low resistance] | UNKNOWN | NPSHa - NPSHr >= 1.5 m | — |
| npsh_margin [Nominal] | UNKNOWN | NPSHa - NPSHr >= 1.5 m | — |
| npsh_margin [High resistance] | UNKNOWN | NPSHa - NPSHr >= 1.5 m | — |
| motor_loading | UNKNOWN | shaft power <= motor rating x service factor | — |
| voltage | UNKNOWN | 415.0 V | 400.0 V |
| frequency | PASS | 50.0 Hz | 50.0 Hz |
| phases | PASS | 3.0 | 3 |
| motor_max_kw | FAIL | 18.5 kW | 22.0 kW |
| discharge_size_dn | FAIL | 100.0 | 80 |
| discharge_orientation | UNKNOWN | top-vertical | — |
| flange_standard | UNKNOWN | EN 1092-1 | — |
| flange_pressure_class | UNKNOWN | PN16 | — |
| casing_material | PASS | cast iron or better | cast iron |
| fluid_temp | PASS | 7 degC within rating | -10.0..90.0 degC |
| static_pressure | PASS | static + shutoff <= 1000.0 kPa | 742 kPa |
| max_footprint | UNKNOWN | 1300 x 600 mm | — |

Business summary: Pedrollo F 80/160A fails a mandatory requirement that no implemented modification fixes. Pedrollo F 80/160A would deliver too much flow, 123.76 m3/h when system resistance is low (clean system, valves fully open) — above the required 100-115 m3/h. Pedrollo F 80/160A would deliver too much flow, 105.66 m3/h at the design condition — above the required 99-101 m3/h.

Speed / impeller estimate (not evidence): A speed or impeller change cannot be judged for Pedrollo F 80/160A: data for motor_loading, npsh_margin is missing, and scaling cannot replace it. Get that data first.

Missing to complete the proof: Low resistance: NPSH margin cannot be verified — missing NPSHr curve (no npshr curve supplied for configuration F 80/160A (50 Hz, three-phase)); Nominal: NPSH margin cannot be verified — missing NPSHr curve (no npshr curve supplied for configuration F 80/160A (50 Hz, three-phase)); High resistance: NPSH margin cannot be verified — missing NPSHr curve (no npshr curve supplied for configuration F 80/160A (50 Hz, three-phase)); Motor loading cannot be verified — missing no efficiency curve supplied for configuration F 80/160A (50 Hz, three-phase); Supply voltage: motor rated 400.0 V on a 415.0 V supply is within ±5 % (IEC 60034-1 zone A) — not a mismatch, but not proven: engineer to confirm; Discharge orientation: value not stated in the submittal for F 80/160A (50 Hz, three-phase); Flange standard: value not stated in the submittal for F 80/160A (50 Hz, three-phase); Flange pressure class: value not stated in the submittal for F 80/160A (50 Hz, three-phase); Footprint: cannot compare automatically

## Pedrollo F 80/160B (18.5 kW, 2900 rpm)

**Verdict: INCOMPATIBLE** · confidence (evidence quality) 0.55

| Scenario | Allowed flow | Operating point | Flow check |
|---|---|---|---|
| Low resistance | 100–115 m³/h | 116.07 m³/h at 33.68 m | FAIL |
| Nominal | 99–101 m³/h | 98.96 m³/h at 34.28 m | FAIL |
| High resistance | 91–105 m³/h | 87.63 m³/h at 34.55 m | FAIL |

| Check | Status | Required (demo spec) | Real datasheet |
|---|---|---|---|
| operating_flow [Low resistance] | FAIL | 100-115 m3/h | 116.07 m3/h |
| operating_flow [Nominal] | FAIL | 99-101 m3/h | 98.96 m3/h |
| operating_flow [High resistance] | FAIL | 91-105 m3/h | 87.63 m3/h |
| npsh_margin [Low resistance] | UNKNOWN | NPSHa - NPSHr >= 1.5 m | — |
| npsh_margin [Nominal] | UNKNOWN | NPSHa - NPSHr >= 1.5 m | — |
| npsh_margin [High resistance] | UNKNOWN | NPSHa - NPSHr >= 1.5 m | — |
| motor_loading | UNKNOWN | shaft power <= motor rating x service factor | — |
| voltage | UNKNOWN | 415.0 V | 400.0 V |
| frequency | PASS | 50.0 Hz | 50.0 Hz |
| phases | PASS | 3.0 | 3 |
| motor_max_kw | PASS | 18.5 kW | 18.5 kW |
| discharge_size_dn | FAIL | 100.0 | 80 |
| discharge_orientation | UNKNOWN | top-vertical | — |
| flange_standard | UNKNOWN | EN 1092-1 | — |
| flange_pressure_class | UNKNOWN | PN16 | — |
| casing_material | PASS | cast iron or better | cast iron |
| fluid_temp | PASS | 7 degC within rating | -10.0..90.0 degC |
| static_pressure | PASS | static + shutoff <= 1000.0 kPa | 693 kPa |
| max_footprint | UNKNOWN | 1300 x 600 mm | — |

Business summary: Pedrollo F 80/160B fails a mandatory requirement that no implemented modification fixes. Pedrollo F 80/160B would deliver too much flow, 116.07 m3/h when system resistance is low (clean system, valves fully open) — above the required 100-115 m3/h. Pedrollo F 80/160B would deliver only 98.96 m3/h at the design condition — below the required 99-101 m3/h.

Speed / impeller estimate (not evidence): A speed or impeller change cannot be judged for Pedrollo F 80/160B: data for motor_loading, npsh_margin is missing, and scaling cannot replace it. Get that data first.

Missing to complete the proof: Low resistance: NPSH margin cannot be verified — missing NPSHr curve (no npshr curve supplied for configuration F 80/160B (50 Hz, three-phase)); Nominal: NPSH margin cannot be verified — missing NPSHr curve (no npshr curve supplied for configuration F 80/160B (50 Hz, three-phase)); High resistance: NPSH margin cannot be verified — missing NPSHr curve (no npshr curve supplied for configuration F 80/160B (50 Hz, three-phase)); Motor loading cannot be verified — missing no efficiency curve supplied for configuration F 80/160B (50 Hz, three-phase); Supply voltage: motor rated 400.0 V on a 415.0 V supply is within ±5 % (IEC 60034-1 zone A) — not a mismatch, but not proven: engineer to confirm; Discharge orientation: value not stated in the submittal for F 80/160B (50 Hz, three-phase); Flange standard: value not stated in the submittal for F 80/160B (50 Hz, three-phase); Flange pressure class: value not stated in the submittal for F 80/160B (50 Hz, three-phase); Footprint: cannot compare automatically
