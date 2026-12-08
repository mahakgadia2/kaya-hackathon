# Screen your own pump

One MCP call, `screen_substitution`, takes your documents and returns a verdict: DIRECT_EQUIVALENT,
CONDITIONAL_EQUIVALENT, INSUFFICIENT_EVIDENCE, INCOMPATIBLE, or OUT_OF_SCOPE (handed to a human). It also returns
the operating point in every scenario, what fails, what cannot be checked yet and why, and which supplier deviations
were not declared. For an incompatible near-miss it adds the speed or impeller size to ask the manufacturer about.

Equiva screens **centrifugal pumps** and **low-voltage (≤ 600 V) switchgear**. Anything else (transformers,
medium-voltage gear, chillers, positive-displacement pumps...) is refused with a hand-off, never guessed.

**Switchgear** needs a spec PDF, exactly one datasheet PDF and a project JSON with the fault sources, operating
states and room, in the shape of `data/demo/swgr1/swgr1_project_data.json`. No curve table and no language model
are needed: the reader is rule-based and every value it takes carries a verified quote. The rest of this page is
about pumps.

## What to provide

| Input | Required | What it is |
|---|---|---|
| `spec_path` | yes | Specification PDF: duty point, operating scenarios (flow range + system resistance K), electrical supply, connections, NPSH margin |
| `datasheet_path` | recommended | Supplier datasheet PDF(s), `;`-separated. Values are read and compared line by line with the spec |
| `curve_table_path` | yes, unless `configuration_id` | CSV of the offered pump's curves — see `curve_table.example.csv` |
| `project_data_path` | recommended | JSON with what specs rarely state: suction pipe ID, discharge pipe ID, fluid density — see `project_data.example.json` |
| `configuration_id` | optional | Use a catalogue entry (`data/demo/catalogue.json`) instead of building the pump from datasheet + table |
| `equipment_type` | optional | e.g. "centrifugal pump"; anything else is handed to a human |

Files are read only from `data/`, `uploads/` and folders listed in `EQUIVA_DOC_ROOTS` (`;`-separated on Windows).
Put your files in a folder and add it there, e.g. in `.env`: `EQUIVA_DOC_ROOTS=C:\my_pump_case`.

## Curve table rules

- One header row. The unit is part of each column name: flow `q_m3h` | `q_l_s` | `q_gpm_us` | `q_gpm_imp`;
  `head_m` | `head_ft`; `efficiency` (0–1) | `efficiency_pct`; `npshr_m` | `npshr_ft`; `shaft_power_kw`.
- Bare `q_gpm` is refused: US and Imperial gallons differ by 20 %, and Equiva flags ambiguity instead of guessing.
- Flow must increase down the table; at least 3 points per curve; blank cells are allowed.
- Each curve is valid only between its own first and last point. Equiva never extrapolates: an operating point
  outside the published range is UNKNOWN, not PASS.
- If the datasheet already gives NPSHr points, leave `npshr_m` blank; they are taken from the datasheet.

## Example (synthetic demo files)

```
python -c "from equiva.services.screening_svc import screen_substitution as s; print(s('data/demo/spec_alpha.pdf', datasheet_path='data/demo/datasheets/BRV-CW100.pdf', curve_table_path='data/screen_your_own/curve_table.example.csv', project_data_path='data/screen_your_own/project_data.example.json').result['plain_summary'])"
```

Without a Gemini key the document steps run in labelled FIXTURE (rule-based) mode; the engineering steps are
deterministic either way. Every result is a screening result for responsible engineering review, not an approval.
