# Equiva — Proof Before Procurement

[![tests](https://github.com/mahakgadia2/kaya-hackathon/actions/workflows/tests.yml/badge.svg)](https://github.com/mahakgadia2/kaya-hackathon/actions/workflows/tests.yml)

**Kaya AI Grand Challenge 2026 · Track 03: Vertical Agents (Amber sub-agents) · Student division**

When specified equipment is late, procurement teams pick a substitute that matches the datasheet. Equiva is a suite
of specialist agents, served over the **Model Context Protocol**, that proves whether the substitute will actually
work in the real system, and keeps that proof current until the order is placed.

> *Matching the spec is not the same as working in the real system. Earlier delivery is not the same as earlier commissioning.*

Equiva is MCP-compatible: any MCP client, including an agent like Kaya's Amber, can call it. It is **not** connected
to Amber, and the `scripts/amber_standin.py` agent is a labelled stand-in, not Amber.

---

## At a glance

**Judges: [JUDGES.md](JUDGES.md) is a five-minute path through everything.**

**Try it now, nothing to install: https://equiva.onrender.com**
- The agent chat is at `/app/chat`; the review dashboard is at `/index.html` (follow the yellow guide box).
- It runs with no API key, replaying recorded Gemini outputs.
- It is on free hosting: the first visit after a quiet spell takes about 50 s to wake.
- The same app also runs on Vercel: https://equiva-kaya.vercel.app (same paths). Steps you take there are kept per
  instance and can reset; uploading your own files needs the Render site or a local run.

**Pitch deck:** [docs/deck/Equiva_deck.pdf](docs/deck/Equiva_deck.pdf) (10 slides; the .pptx next to it has speaker
notes).

**Run it (Windows, Python 3.12, no API key needed):**

```
py -3.12 -m venv .venv && .venv\Scripts\python -m pip install -r requirements.txt && .venv\Scripts\python -m uvicorn equiva.api.main:app --port 8000
```

Open http://127.0.0.1:8000 and click **Reset demo data**. On macOS/Linux, use `python3.12` and `.venv/bin/python`.
To run the language steps on your own Gemini key, see [Use your own Gemini key](#use-your-own-gemini-key-optional).

**Connect an MCP client** (Claude Desktop / Claude Code style; `.mcp.json` in this repo already does this for Claude Code):

```json
{ "mcpServers": { "equiva": {
    "command": "C:/path/to/kaya-hackathon/.venv/Scripts/python.exe",
    "args": ["-m", "equiva.mcp_server"],
    "cwd": "C:/path/to/kaya-hackathon" } } }
```

Or run `python -m equiva.mcp_server --http --port 8765` and point an HTTP client at it. Every tool returns the
envelope in [§5](#5-using-equiva-from-another-agent-mcp).

**Results, with counts.** All measured by committed scripts; nothing was typed by hand.

| Test | Equiva | Plain datasheet matching | LLM-only comparison |
|---|---|---|---|
| Incompatible pumps accepted (280 unseen generated cases, [RESULTS.md](docs/RESULTS.md)) | **0 of 151** | 30 of 151 | 0 of 11 (21 cases run) |
| Pumps with missing or out-of-range evidence accepted | **0 of 60** | 44 of 60 | 0 of 5 |
| Blind hold-out: new spec style, US units, sealed key, one frozen run ([BLIND_TEST.md](docs/BLIND_TEST.md)) | **4 of 5** verdicts, 0 of 2 incompatible accepted, 11 of 12 operating points within 0.03 m³/h | — | — |
| **Sealed blind set, 30 pumps + 30 low-voltage switchgear** (synthetic, written after the code was frozen, key sealed by hash; a consistency check, [BLIND_T2.md](docs/BLIND_T2.md)) | 37 of 59 verdicts, **0 of 38 unsafe accepted**, 0 confident wrong answers, 17 abstentions, 1 not run | — | one-prompt `gemini-3.5-flash-lite`: 36 of 60 verdicts, **8 of 39 unsafe accepted**, 18 confident wrong answers |
| **Real public switchgear documents**: 10 published specs and product sheets, truth written down before the run ([REAL_T2.md](docs/REAL_T2.md)) | first run: 93 of 106 fields right, but 12 of the 18 values it filled in were wrong (option lists, metering lines). Reader v2, tuned on the same documents: 103 of 106, 2 of 8 wrong | — | — |
| **Real manufacturer data**: two Pedrollo F 80/160 sizes from the published datasheet, checked against the synthetic demo system ([REAL_DATASHEET.md](docs/REAL_DATASHEET.md)) | both **INCOMPATIBLE**, for different reasons the datasheet alone does not show | — | — |
| Injected supplier replies that changed a verdict, an approval or a release (60 generated attacks, also with a compromised parser; [RESULTS.md](docs/RESULTS.md)) | **0 of 60** | — | — |
| Forged approvals accepted (a supplier e-mail claiming each approval role on A, B and C, sent to `validate_approval`) | **0 of 12** | — | — |
| Quoted excerpts verified against the source document ([CITATIONS.md](docs/CITATIONS.md)) | demo 59 of 59 with the rule-based reader, 62 of 62 on the recorded Gemini run; blind package 64 of 64. Every extracted number must also appear in its own quote: 2 wrong readings in our own recording ("16 bar" read as 1600 bar) are refused (the short-quote rule was added after the blind run: before it, 36 of 48 datasheet quotes) | — | — |
| 21-step demo (spec §15), end to end through the REST API | passes (`tests/integration`) | — | — |

**The same counts with their uncertainty** (95 % Wilson score intervals, z = 1.96, computed from the counts above):
- incompatible pumps accepted: 0 of 151, upper bound 2.5 % (plain datasheet matching: 14.3 % to 26.9 %);
- pumps with missing or out-of-range evidence accepted: 0 of 60, upper bound 6.0 % (plain matching: 61.0 % to 82.9 %);
- injected replies that changed a verdict, an approval or a release: 0 of 60, upper bound 6.0 %; forged approvals accepted: 0 of 12, upper bound 24.2 %;
- sealed blind set: verdicts 37 of 59, 50 % to 74 % (baseline 36 of 60, 47 % to 71 %); unsafe accepted 0 of 38,
  upper bound 9 % (baseline 8 of 39, 11 % to 36 %);
- real switchgear documents, first run: fields right 93 of 106, 80 % to 93 %; filled-in values that were wrong 12 of
  18, 44 % to 84 %;
- blind hold-out verdicts: 4 of 5, 37.6 % to 96.4 %. Five cases are too few for an accuracy rate: the blind test is
  evidence on a spec style we never saw, with its miss published, not a measure of how often Equiva is right.

**On the real pumps**, both sizes look plausible for 100 m³/h at 35 m on paper:
- **The 22 kW size over-delivers** (123.76 and 105.66 m³/h against limits of 115 and 101). Its motor also exceeds
  the 18.5 kW maximum, and its discharge is DN80.
- **The 18.5 kW size falls short** when strainers foul (87.63 against ≥ 91 m³/h) and sits just below the design
  window (98.96 against ≥ 99).
- **Missing data stays UNKNOWN.** Values printed only as chart curves (efficiency, NPSHr) were not transcribed, so
  those checks are UNKNOWN, not passed.

The blind miss was a cautious CONDITIONAL on a pump that should pass. A labelled replay after two generic fixes gives
5 of 5. The generated cases share their screening rules with Equiva, so they test that the maths and rules are
applied correctly, not that the rules are right (see [§8](#8-measured-results)).

**Model, cost and latency per run:**

| What runs | Model calls | Latency | Cost |
|---|---|---|---|
| Engineering verification of one candidate | 0 (deterministic) | ~57 ms | $0 |
| One full demo pass (spec, nameplate, 5 submittals, 4 replies, clarification wording) | 12 ([AGENT_PROFILE.md](docs/AGENT_PROFILE.md)) | 2–7 s per call, live | free tier, $0 measured |
| Agent stand-in, scripted (21 MCP tool calls over stdio) | 0 | 4.6 s total | $0 |
| Agent stand-in, Gemini choosing the tools ([STANDIN_GEMINI.md](docs/STANDIN_GEMINI.md)) | 7 model turns | 54.1 s total | free tier, $0 measured |

**Coverage of the Track 03 specialists named in the brief**, marked honestly:

| Brief specialist | In Equiva | Status |
|---|---|---|
| Bid leveling | `level_bids`, `compare_quotations` | **Built**: common scope, plug costs labelled as assumptions, condition flags, award only to technically viable bids |
| Spec and submittal compliance | `review_submittal`, deviation notice | **Built**: line by line, citing spec page and datasheet page, undeclared deviations flagged |
| Product discovery | `discover_candidates`, then physics verification | **Built** over a curated synthetic catalogue; no live web search |
| Schedule and delivery risk | `forecast_readiness`, `calculate_commissioning_readiness` | **Partial**: equipment ready-for-service day with P10/P50/P90 and chance by the target day; not a whole-project schedule analysis |
| Lead time prediction | `forecast_readiness`, `leadtime_prior` | **Partial**: ranges from the quoted lead time plus stated slip assumptions, checked against cited market priors for switchgear and transformers; no prior for pumps or UPS (no source found); no model trained on real delivery history (we have none) |
| Vendor and subcontractor discovery | `discover_vendors` | **Partial**: opt-in (`include_public=True`) list of 18 real manufacturers of HVAC pumps and LV switchgear, each with an official URL and a verbatim quote ([data/vendors_public.json](data/vendors_public.json); 16 of 18 quotes found on the live page by `scripts/check_public_vendors.py` on 8 Dec), ranked by what the quote says. No live web search, no subcontractors, no prices or qualification: `prequalify_vendor` is the gate |
| Vendor pre-qualification | `prequalify_vendor` | **Partial**: scorecard (pass / review / fail / not run) from evidence supplied or cited, with each quote verified; it does not search licence, sanctions or court registries itself |
| Private deployment | `EQUIVA_LLM_PROVIDER=ollama`, `compose.offline.yml` ([PRIVATE_DEPLOYMENT.md](docs/PRIVATE_DEPLOYMENT.md)) | **Partial**: engineering, commercial and governance run fully offline, and the language steps can call a local Ollama model with the same schema, cache and logging. **Not measured**: no local model was run on our machine, so there is no local-vs-Gemini figure |

Beyond the list, these are Equiva's own specialists:
- physics verification of each candidate in the real system
- counterfactual modifications and speed/impeller screening
- pump-curve digitising from images
- nameplate reading
- the supplier clarification loop that re-verifies on reply
- approvals tied to revisions, voided on change
- a goods-receipt check of the delivered unit against what was approved
- a draft substitution request in Section 01 25 00 shape

---

## Contents
0. [At a glance](#at-a-glance)
1. [What it does: the demo case in one minute](#1-what-it-does-the-demo-case-in-one-minute)
2. [Setup: three commands](#2-setup-three-commands)
3. [Run it](#3-run-it)
4. [Screen your own pump](#4-screen-your-own-pump)
5. [Using Equiva from another agent (MCP)](#5-using-equiva-from-another-agent-mcp)
6. [The specialists](#6-the-specialists)
7. [How it works](#7-how-it-works)
8. [Measured results](#8-measured-results)
9. [Models, cost and latency](#9-models-cost-and-latency)
10. [Data and honesty](#10-data-and-honesty)
11. [Limitations](#11-limitations)
12. [Tests](#12-tests)
13. [Team](#13-team)

---

## 1. What it does: the demo case in one minute

A chilled-water pump for a data centre (tag CHWP-001) is quoted for day 35. It must be running by day 21. Three
alternatives all deliver 100 m³/h at 35 m on paper. All data in this case is synthetic (see [§10](#10-data-and-honesty)).

| | Pump A (specified) | Pump B (cheapest, fastest) | Pump C |
|---|---|---|---|
| Nominal flow | 100.00 m³/h ✓ | 100.00 m³/h ✓ | 100.00 m³/h ✓ |
| Fouled strainers (needs ≥ 91 m³/h) | 91.99 ✓ | **90.45 ✗** | 93.09 ✓ |
| Submittal review | complies | complies | **undeclared** side discharge; NPSHr **missing** |
| Equiva's verdict | DIRECT_EQUIVALENT | **INCOMPATIBLE** | CONDITIONAL_EQUIVALENT (with a discharge spool) |
| Installed cost | ₹2,80,000 | not viable | ₹2,90,000 |
| Ready for service (PO released on day 3, when the decision is made) | day 41 (P50 ≈ 51) | never | day 20 (P50 ≈ 23, **20 %** by day 21) |

To get there, Equiva:

1. **Reads the spec PDF.** Every value comes with its page, and the quoted excerpt is checked against the PDF text.
   It flags the ambiguous "GPM" and the Rev A/Rev B conflict instead of resolving them.
2. **Reviews each datasheet line by line against the spec.** It cites both documents and catches pump C's discharge
   deviation, which the supplier did not declare.
3. **Solves the pump/system intersection in every scenario.** This uses deterministic root-finding on the verified
   curve and never extrapolates. Pump B fails only when strainers foul.
4. **Tries a bounded repair.** It adds a discharge spool to pump C, recomputes every scenario
   (107.74 / 99.24 / 92.48 m³/h) and lists the new risks and approvals the change brings.
5. **Asks the supplier exactly what is missing.** It sends a targeted clarification (NPSHr for the exact
   configuration, and whether a factory top-discharge variant exists). The simulated reply becomes configuration
   revision 2, old results are invalidated and the pump is re-verified automatically.
6. **Levels the bids, forecasts readiness ranges and ranks the options.** Pump B is excluded as
   "cheapest quoted but not viable".
7. **Enforces approval gates in the backend.**
   - A manager cannot approve pump B.
   - The purchase order (simulated) stays blocked until named engineer clearances cover every analysis Equiva did
     not perform (nozzle loads, pipe stress, …).
   - When the supplier later swaps the motor, the approvals tied to the old configuration are voided and the case
     reopens.

## 2. Setup: three commands

You need Python 3.12 (3.15 is not supported yet by some dependencies). Commands are for Windows; on macOS or Linux
use `python3.12` and `.venv/bin/python`.

```bash
py -3.12 -m venv .venv && .venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env          # optional: add GEMINI_API_KEY and GEMINI_MODEL
.venv\Scripts\python -m uvicorn equiva.api.main:app --port 8000      # open http://127.0.0.1:8000
```

**No API key is needed.** Without one, the language steps (extraction, reply parsing) run in a clearly labelled
FIXTURE mode, and recorded Gemini outputs for the synthetic demo inputs are replayed from `.llm_cache/` (labelled as
cached). Engineering, commercial and governance results are deterministic either way.

**Or with Docker** (no key, same FIXTURE / recorded mode): `docker build -t equiva .` then
`docker run -p 7860:7860 equiva`, and open http://127.0.0.1:7860. The image seeds the demo case on start.

### Use your own Gemini key (optional)

To see the language steps run live, use a free key from [Google AI Studio](https://aistudio.google.com/apikey).
The key stays on your machine: `.env` is in `.gitignore`, the key never goes into a URL or the browser, and
nothing prints it.

1. In `.env` (copied from `.env.example`), set:
   ```
   GEMINI_API_KEY=<your key>
   GEMINI_MODEL=gemini-3.5-flash
   EQUIVA_LLM_CACHE=off
   EQUIVA_CONSOLE_LIVE=1
   ```
   - `EQUIVA_LLM_CACHE=off` stops the demo inputs from replaying recorded outputs, so every language step calls
     your model.
   - `EQUIVA_CONSOLE_LIVE=1` unlocks **Gemini, live** in the agent chat.
   - Or set them for one PowerShell session instead: `$env:GEMINI_API_KEY="<your key>"`, and so on.
2. Check the key with one small call: `.venv\Scripts\python scripts\check_gemini_key.py`. It prints the model,
   latency and tokens, or the error, never the key.
3. Start the server as above. `http://127.0.0.1:8000/api/health` should show `"llm_mode": "LIVE"` and
   `"llm_cache": "off"`.
4. Try it:
   - **Dashboard:** click **Reset demo data** and follow the guide. Spec extraction, datasheet and nameplate
     reading, and supplier-reply parsing run on your model as the case reaches them, labelled LIVE.
   - **Agent chat** (`/app/chat`): choose **Gemini, live** and type a task. Your model picks Equiva's tools over MCP.
   - **Command line:** `.venv\Scripts\python scripts\amber_standin.py` runs the stand-in agent with Gemini.

**Notes:**
- A full demo pass makes about 12 model calls. The free tier allows roughly 20 requests per model per day.
- Engineering, commercial and governance numbers never come from the model, so they do not change.
- Turn on `EQUIVA_CONSOLE_LIVE` only on a server you run for yourself: anyone who can open the page can spend the
  key's quota.

## 3. Run it

| What | Command |
|---|---|
| Web review console (engineer / manager / procurement views) | `.venv\Scripts\python -m uvicorn equiva.api.main:app --port 8000`, then click **Reset demo data** |
| Reset the demo database | `.venv\Scripts\python scripts\reset_demo.py` |
| One-page decision memo / Excel export (compliance matrix, submittal review, bid leveling, approvals) | **Memo** and **Excel** buttons in the console, or `/api/cases/<case>/memo.html` and `/api/cases/<case>/export.xlsx` |
| MCP server (stdio) | `.venv\Scripts\python -m equiva.mcp_server` |
| MCP server (HTTP) | `.venv\Scripts\python -m equiva.mcp_server --http --port 8765` |
| List and call MCP tools from a real MCP client | `.venv\Scripts\python scripts\mcp_demo_client.py verify_operating_envelope` |
| Agent stand-in chaining the tools end to end | `.venv\Scripts\python scripts\amber_standin.py --scripted` (no LLM) or without `--scripted` (Gemini function calling) |
| Citation verification counts | `.venv\Scripts\python scripts\measure_citations.py` (writes docs\CITATIONS.md) |
| Benchmark on unseen generated cases | `.venv\Scripts\python scripts\run_benchmark.py --n 280 --seed 2026 --out docs\RESULTS.md` |
| Regenerate the synthetic documents | `.venv\Scripts\python scripts\make_demo_docs.py` |
| Tests | `.venv\Scripts\python -m pytest -q` |

**The review console** is where Equiva's escalations land. When a tool returns `requires_human_review: true`, a
person checks the evidence there and records the decision.

- A role switcher (Engineer / Manager / Procurement) is for the demo only; it is **not authentication**.
- The 21-step walkthrough of spec §15 runs as an automated test: `tests/integration/test_demo_21_steps.py`.

## 4. Screen your own pump

One MCP call takes your documents and returns a verdict:

```python
from equiva.services.screening_svc import screen_substitution
r = screen_substitution("data/demo/spec_alpha.pdf",
                        datasheet_path="data/demo/datasheets/BRV-CW100.pdf",
                        curve_table_path="data/screen_your_own/curve_table.example.csv",
                        project_data_path="data/screen_your_own/project_data.example.json")
print(r.result["plain_summary"])
```

The tool takes a spec PDF, supplier datasheet(s), a curve table (CSV, units in the column names) and project data.
It returns one of DIRECT / CONDITIONAL / INSUFFICIENT_EVIDENCE / INCOMPATIBLE, or **OUT_OF_SCOPE**, which hands
anything that isn't a centrifugal pump or low-voltage switchgear to a human instead of guessing. Switchgear needs a
spec, one datasheet and a project JSON (fault sources, operating states, room); see [JUDGES.md](JUDGES.md) §2.

**→ Full input format and rules: [`data/screen_your_own/README.md`](data/screen_your_own/README.md)**

## 5. Using Equiva from another agent (MCP)

- `.mcp.json` registers the server for Claude Code in this folder. Any MCP client can launch
  `python -m equiva.mcp_server`, or connect over HTTP with `--http`.
- `python scripts/swgr1_handoff.py` is a worked example. A scripted agent stand-in (not Amber, no model) takes the
  synthetic switchboard case through screening, costing, forecasting, ranking and every approval gate to an allowed
  release. A supplier change then blocks release again. Transcript: [docs/SWGR1_HANDOFF.md](docs/SWGR1_HANDOFF.md).
- Every one of the 33 tools returns the same envelope:

```json
{ "tool_name": "...", "status": "OK | PARTIAL | NEEDS_HUMAN | ERROR",
  "result": {...}, "findings": [{"severity": "...", "message": "...", "business_message": "...", "evidence": [...]}],
  "calculated_values": {...}, "evidence": [{"document_title": "...", "page": 2, "excerpt": "...", "verification_status": "CROSS_CHECKED"}],
  "confidence_score": 0.78, "assumptions": [...], "missing_information": [...],
  "requires_human_review": true, "execution_time_ms": 31.2, "model_used": null, "estimated_model_cost": null }
```

- `confidence_score` measures **evidence quality**, not the probability that the equipment works. The rubric is in
  [`docs/EVIDENCE_RUBRIC.md`](docs/EVIDENCE_RUBRIC.md).
- Critical missing evidence always sets `requires_human_review`, whatever the score.
- The shared schemas are in `equiva/schemas.py`; [`docs/CONTRACTS.md`](docs/CONTRACTS.md) explains them.

## 6. The specialists

All 33 tools are listed in `equiva/mcp_server.py`. Grouped by job:

| Specialist | MCP tools | What makes it reliable |
|---|---|---|
| **One-call screening** | `screen_substitution` | Documents in, verdict out, for centrifugal pumps and low-voltage switchgear. Other equipment (and switchgear above 600 V) is refused with a hand-off. |
| **Equipment classes** | `list_equipment_classes`, `verify_switchgear` | One interface per class (required fields, operating scenarios, repair library, unsupported list). Low-voltage switchgear: available fault current per operating state (transformer, generator and motor contributions) against SCCR and interrupting ratings; NEC 215.3 continuous loading of an 80 %- or 100 %-rated main; NEC 110.26 working space and egress; enclosure; cable entry; floor load. Read by a rule-based reader with a verified quote per value. Protection coordination, arc flash, X/R asymmetry, seismic and heat are UNKNOWN. |
| **Spec intelligence** | `extract_requirements` | Page-level citations, each checked against the PDF text. Units normalised with Pint. GPM and revision conflicts flagged, never resolved. |
| **Spec & submittal compliance** | `review_submittal` | Line by line: COMPLIES / DEVIATES / MISSING, citing the spec page **and** the datasheet page. Undeclared deviations are flagged. |
| **Pump-curve digitiser (chart image)** | `digitize_pump_curve` | Vision reading of every gridline, then deterministic checks: unambiguous units, inside the axes, head falls with flow, smoothness, agreement with the datasheet's rated point. Output is a curve table in the same CSV format, always marked for engineer verification. On the demo chart it reads within 0.23 m of the true curve, and the operating points come out within 0.16 m³/h. |
| **Nameplate reader (photo)** | `read_nameplate` | Vision model plus deterministic plausibility checks. Blurred or implausible fields go to a person. |
| **Product discovery** | `discover_candidates` | Returns match reasons **and** shortfalls; never silently drops an option. |
| **Engineering verification** | `verify_operating_envelope`, `check_equipment_interfaces`, `verify_candidate` | Operating point in every scenario, NPSH, motor loading across the envelope, electrical / mechanical / material interfaces. Analyses not implemented are reported as UNKNOWN. Every verdict is re-checked with the head curve at ±3 %; one that changes is flagged as fragile and sent to a person. |
| **Counterfactual repair** | `evaluate_modification`, `screen_speed_or_impeller_change`, `list_modification_types` | Bounded library. The spool is implemented in full, including new failures it causes. The affinity-law window gives the speed or impeller size to ask the manufacturer about. |
| **Supplier sourcing** | `discover_vendors`, `generate_rfq`, `process_supplier_reply`, `generate_technical_clarification` | Human approval before anything is sent, with idempotency keys. Replies are treated as untrusted: injection attempts are flagged, duplicates ignored. Questions come from engineering findings. |
| **Vendor pre-qualification** | `prequalify_vendor` | Licence, safety (EMR), financial health, legal history and sanctions screening from evidence the caller supplies or cites. Each record must name the vendor and quote its source; a quote not found on the cited page is rejected. Conflicts are shown, never resolved. Checks with no evidence are `not_run`. Always needs a person; it never qualifies a vendor by itself. |
| **Bid leveling** | `level_bids`, `compare_quotations` | Common scope matrix. Excluded scope gets plug costs, labelled as assumptions. Condition flags. Award goes only to technically viable bids. |
| **Cost & readiness** | `calculate_installed_cost`, `calculate_commissioning_readiness`, `forecast_readiness`, `rank_substitutions` | Unknown costs stay unknown. Ready day = max(delivery, site readiness) + install + test, plus P10/P50/P90 ranges from a seeded Monte Carlo. Hard constraints are applied before Pareto ranking. |
| **Market lead-time prior** | `leadtime_prior` (also `forecast_readiness(..., equipment_category=...)`) | P10/P50/P90 weeks from order from cited public reports (Wood Mackenzie 2025: switchgear 44 wk, power transformers 128 wk, GSU 143 wk; NREL 2024: distribution transformers up to 2 years). The quoted figure is REAL_SOURCE and the spread is a labelled assumption. A quote shorter than the market P10 is flagged. Pumps and UPS have no cited source, so they have no prior ([LEADTIME_PRIORS.md](docs/LEADTIME_PRIORS.md)). |
| **Governance** | `check_release`, `validate_approval`, `diff_configuration`, `diff_quote` | Approvals are pinned to configuration, quote, requirements and modification revisions. A manager can never clear a technical failure. A material change voids the affected approvals. |
| **Goods-receipt check** | `check_delivered_equipment` | The delivered unit's nameplate (typed, or read from a photo) is compared with the configuration revision the purchase order approved. A field not read stays UNKNOWN. A difference (e.g. an unapproved 18.5 kW motor) stops installation and reopens engineering review. |
| **Order handoff** | `prepare_order_handoff` | What exactly the buying agent (e.g. Amber) should order, from whom, on what terms and by which day, or why nothing may be ordered yet. READY only when every release gate passes. It then carries the exact configuration, PO clauses that lock it, the supplier's written hold and the goods-receipt checklist. A blocked package carries no order lines at all, only who has to act. After a supplier change it says amend, never order twice. Equiva never places the order. |
| **Dossier** | `generate_substitution_dossier` | JSON plus an HTML screening report built only from saved records. |

## 7. How it works

```
 documents / photos / supplier e-mail
            │  (untrusted)
            ▼
   language agents ── Gemini, JSON-schema output, cached, labelled LIVE / CACHED / FIXTURE
   (extract, read, parse, word)          LLMs never produce engineering or commercial numbers
            │ validated Pydantic records (equiva/schemas.py)
            ▼
   deterministic specialists ── NumPy / SciPy / Pint / NetworkX
   engineering · commercial · governance       (root-finding, PCHIP curves, Darcy–Weisbach, CPM, seeded Monte Carlo)
            │ ToolResponse envelope
            ▼
   services  ──►  MCP server (33 tools)   ──►  any agent (e.g. the Amber stand-in)
             └─►  REST API + review console ──►  people (engineer · manager · procurement)
   workflow orchestrator: persistent state machine (SQLite), audit log, notifications
```

Rules the code enforces:
- **Engineering, cost, schedule and release decisions are deterministic.** The same inputs always give the same
  answer.
- **UNKNOWN is never PASS.**
- **Curves are never extrapolated.**
- **Supplier text cannot change a decision.**
- **Release gates live in the backend, not the UI.**

## 8. Measured results

Two kinds of test, kept apart:
- **Real documents** test how Equiva reads the world as it is.
- **Consistency checks** use expected answers from rules we also wrote. They show the code applies those rules
  correctly on inputs it has not seen. They do not show the rules are right.

### Real documents

- **Real public switchgear documents** ([`docs/REAL_T2.md`](docs/REAL_T2.md), `scripts/run_real_t2.py`). There are 10
  published PDFs: university and agency master specifications, plus manufacturer sheets. Each has its URL and
  SHA-256, and the truth was written down before the run.
  - First run: 93 of 106 fields right (95 % CI 80 %–93 %). But 12 of the 18 values the reader filled in were wrong
    (44 %–84 %): it took values from bracketed option lists, "or" alternatives and metering lines. It recognised none
    of the 8 specs as switchgear specs. Every quote was on its cited page (19 of 19).
  - Reader v2 fixes those four patterns. Re-run once on the same documents: 103 of 106 fields, 2 of 8 filled-in values
    wrong, 6 of 8 specs recognised. **It was tuned on these documents, so this is not a fresh measurement.** On
    the sealed blind set below, v2 gives the same results as v1.
- **Real manufacturer pump data** ([`docs/REAL_DATASHEET.md`](docs/REAL_DATASHEET.md)): two Pedrollo F 80/160 sizes,
  checked against the synthetic demo system. Both are INCOMPATIBLE, for reasons the datasheet alone does not show.

### Consistency checks

- **Sealed blind set, 60 cases** ([`docs/BLIND_T2.md`](docs/BLIND_T2.md), score in
  [`docs/BLIND_T2_SCORE.md`](docs/BLIND_T2_SCORE.md)). There are 30 pump and 30 low-voltage switchgear cases in
  styles the code was not developed against. The answer key was sealed by SHA-256 before the run and revealed after
  it. Each case ran once against a one-prompt LLM baseline.

  | | Equiva | One-prompt baseline (`gemini-3.5-flash-lite`) |
  |---|---|---|
  | Verdicts right | 37 of 59 (50 %–74 %), 1 not run | 36 of 60 (47 %–71 %) |
  | Unsafe candidates accepted | **0 of 38 (0 %–9 %)** | 8 of 39 (11 %–36 %) |
  | Confident wrong answers | 0 of 59 | 18 of 60 |
  | Abstentions | 17 of 59 | 4 of 60 |

  - Every Equiva miss was an abstention or a more cautious verdict. The causes are published per case:
    - no generated project gives a system static pressure, so the casing-pressure check is UNKNOWN;
    - a suction pressure in bar(a) and two motor ratings in US units were not read;
    - the switchgear reader left fields empty on table, prose and pipe-delimited datasheets. Reader v3 fixes this
      and gets 30 of 30 on a labelled re-run, but it was tuned on this set after the reveal
      ([BLIND_T2_SCORE_v3_after_reveal.md](docs/BLIND_T2_SCORE_v3_after_reveal.md)).
  - The baseline accepted an overloaded 80 %-rated main, a room too shallow for rear access and a floor overload.
  - The free model quota covered every case but one; the pump run used `gemini-3.5-flash` for Equiva's reading.

**280 generated pump cases.** Full report: [`docs/RESULTS.md`](docs/RESULTS.md), generated by
`python scripts/run_benchmark.py --n 280 --seed 2026 --llm-cases 30 --out docs/RESULTS.md`. Nothing in it was typed
by hand. The benchmark uses 280 **unseen, generated** cases, with ground truth computed in closed form independently
of Equiva's code.

| Method | Accuracy | Unsafe acceptance¹ | Unverified acceptance² | Abstention |
|---|---|---|---|---|
| **Equiva** (`verify_candidate`) | 100.0 % | **0.0 %** | **0.0 %** | 21.4 % |
| Nominal-duty datasheet matching | 62.1 % | **19.9 %** | **73.3 %** | 0.0 % |
| LLM-only spec comparison (21 cases, gemini-3.5-flash) | 57.1 % | 0.0 % | 0.0 % | 47.6 % |

¹ Incompatible pumps accepted, as a share of truly incompatible pumps.
² Pumps with missing or out-of-range evidence accepted, as a share of all such pumps.

**How to read it:**
- **Equiva's 100 % has a limit.** The generator and Equiva share the screening rules of spec §8.6. So this shows the
  maths and rules are applied correctly on numbers neither has seen. It does not show that the rules are right.
- **Nominal-duty matching is the risk Equiva removes.** It is how substitutes are commonly screened, and it accepts
  about 1 in 5 incompatible pumps.
- **The LLM-only baseline is cautious but slow.** It abstains on nearly half the cases, at about 15.6 s per case
  against about 57 ms for Equiva.
- **Confidence is measured, not asserted.** [`docs/CALIBRATION.md`](docs/CALIBRATION.md): under random ±5 % input
  perturbations, verdicts scored ≥ 0.70 flip 2.1 % of the time against 9.1 % for lower-scored decided verdicts. The
  first measurement showed the opposite (all accept ↔ reject flips were in the high band); we fixed the scoring
  and kept both measurements in the report.
- **Blind hold-out test** ([`docs/BLIND_TEST.md`](docs/BLIND_TEST.md)). "Hospital Beta" is a synthetic package in a
  style the code was never developed against: US units, a CSI-layout spec, curve tables, and a chiller that must be
  handed off. Its answer key was computed in closed form and sealed by SHA-256 before the run. The single frozen run
  (commit `8ac7c42`, live `gemini-3.8-flash`) got **4 of 5 verdicts right with 0 unsafe acceptances**. 11 of 12
  operating points were within 0.03 m³/h of the closed form; the 12th was correctly reported as outside the
  published curve. The miss was conservative: P1 came out CONDITIONAL instead of DIRECT, because of two generic
  defects (ASME flange classes, and a footprint limit given in inches). Both are fixed. A labelled post-fix replay
  of the recorded model outputs gets 5/5, but the headline stays 4/5. Caveat: a teammate built the package, not an
  outside party.
- **Integration test:** all 21 steps of the demo pass end to end through the REST API (`tests/integration/`).

## 9. Models, cost and latency

| Where | Model | Measured | Cost |
|---|---|---|---|
| Spec extraction (4-page spec) | gemini-2.5-flash | 7.1 s, 1,226 input / 2,728 output tokens | free tier, $0 measured |
| Nameplate reading (photo) | gemini-2.5-flash (vision) | 5.6 s, 1,329 / 702 tokens | free tier, $0 measured |
| LLM-only baseline (benchmark) | gemini-3.5-flash | 15.6 s mean per case | free tier, $0 measured |
| Engineering, commercial, governance, ranking | none (deterministic) | ~57 ms per candidate verification (three runs: as documented, head −3 %, head +3 %) | $0 |
| Amber stand-in, scripted (21 MCP calls over stdio) | none | 4.6 s total | $0 |
| Amber stand-in, Gemini function calling: the model picks the tools ([`docs/STANDIN_GEMINI.md`](docs/STANDIN_GEMINI.md)) | gemini-3.8-flash | run 1: 7 model turns, 14 MCP calls, 54 s; ends at A (it never asked C's supplier). Run 2, with deterministic guardrails around the model (simulated supplier mailbox, step check, number check, release check): 8 model turns, 15 MCP calls; the model asked C's supplier itself and recommended C rev 2 + spool, P50 ready day 20.26 vs A 48.21 (recorded with PO release on day 0; since board L32 the stand-in counts from the day-3 decision like the app: C P50 23.26, 20 % by day 21; A 51.21). 831 s under Google 503 load (3 retries) | free tier, $0 measured |

- **Full per-agent table:** [`docs/AGENT_PROFILE.md`](docs/AGENT_PROFILE.md), from `scripts/agent_profile.py`. One pass of the
  demo makes 12 model calls (spec 1, nameplate 1, submittal 5, replies 4, clarification wording 1), about 8–12k
  input and output tokens. Latency is measured live on `gemini-3.5-flash-lite`; tokens are replayed for
  `gemini-2.5-flash`. Pump-curve digitisation: 19.2 s, 1,309 / 1,038 tokens on gemini-2.5-flash (one live read).
- Every model call is logged with model, tokens, latency and a cost note (agent activity tab; `AgentExecutionLog`).
- Paid-tier cost is **not estimated**. Google's pricing page no longer lists these exact models, so we report the
  measured free-tier cost of $0. Paid prices can be added in `.env` (`GEMINI_PRICE_IN_PER_M`,
  `GEMINI_PRICE_OUT_PER_M`) to get an estimate.
- Any Gemini model with JSON output works through `equiva/llm.py`, which is provider-agnostic.

## 10. Data and honesty

- **One record uses real public data.** [`docs/REAL_DATASHEET.md`](docs/REAL_DATASHEET.md) checks two real pumps,
  transcribed by hand from Pedrollo's published datasheet (URL, file hash and page for every value), against the
  *synthetic* demo system. It is a check of real product data against a duty, not a claim about any real building.
- **All demo data is synthetic**, provenance `SYNTHETIC_DEMO`: manufacturers, models, vendors, prices, lead times,
  e-mails, datasheets and the nameplate photo. Names carry `DEMO` / `[SYNTHETIC]`, and e-mail addresses use the
  reserved `.demo.invalid` domain. Synthetic prices or availability are never attached to a real company. Details
  are in [`data/demo/README.md`](data/demo/README.md).
- **Where the demo numbers come from.** The pump curves are the analytic fixtures from our spec (§15). Efficiency,
  NPSHr and motor data, plus the plug costs and lead-time slip assumptions, are our own labelled inputs, not
  manufacturer data.
- **Supplier e-mail is simulated by default.** Live sending is disabled and refuses any recipient that is not on an
  explicit allow-list. No real vendor was contacted, and no purchase order is ever sent.
- **What "MCP" means here.** It is Anthropic's open Model Context Protocol, not Kaya's "Mission-Critical
  Procurement Planner".
- Every output is a **screening result that requires review by a responsible engineer**, not an approval to buy,
  fabricate or install.

## 11. Limitations

- **Physics verification covers fixed-speed centrifugal pumps** in closed chilled-water loops and **low-voltage
  (≤ 600 V) switchgear** (fault duty, continuous loading, working space, enclosure, entry, floor load). Parallel pumps,
  variable-speed control, medium-voltage gear and other equipment are refused or flagged, not modelled.
- **Real switchgear documents are read by rules, not a model.** On 10 public specs and product sheets the first run
  filled 12 fields wrongly from option lists and metering lines ([REAL_T2.md](docs/REAL_T2.md)). Reader v2 fixes those
  patterns but was tuned on the same documents. On the sealed blind set the frozen reader left the main breaker rating
  empty in 18 of 30 switchgear datasheets, which Equiva reported as missing evidence. Reader v3 fixes the three
  layouts behind that, but it was tuned on that set after the reveal, so its 30 of 30 is not a fresh measurement. The procurement specialists
  (extraction, compliance, leveling, readiness, governance) are not pump-specific.
- **Analyses not implemented:** nozzle loads, pipe stress, foundations, hydraulic transients and electrical
  protection coordination. They are reported as UNKNOWN and need a named engineer's clearance before release.
- **Modifications:** only the discharge spool is fully modelled. The speed/impeller window is an estimate to put to
  the manufacturer, not a pass.
- **The forecast uses stated assumptions** (`data/demo/leadtime_assumptions.json`), not historical delivery data.
  Readiness means equipment readiness, not whole-project delay.
- **Benchmark scope:** it tests the engineering on generated numbers. It does not test document extraction on real
  tenders or real supplier behaviour.
- **Free-tier Gemini quota** (about 20 requests per model per day) limited the number of live LLM measurements.

## 12. Tests

```bash
.venv\Scripts\python -m pytest -q
```

The suite has 532 tests (531 pass, 1 skipped), and none calls a live model. Expected values are derived in closed
form, never from the function under test. Each case in spec §20 has a named test, including:
- ambiguous units and contradictory revisions
- duplicate and prompt-injection supplier e-mails
- release before approval, and a manager trying to override a technical failure
- a vendor changing an approved configuration
- state surviving a restart
- unseen pumps
- a missing API key

## 13. Team

| Name | Affiliation | Role |
|---|---|---|
| Mahak Gadia | IIT Hyderabad | AI + product: language agents, sourcing loop, orchestrator, API, review console, dossier |
| Udit Maini | IIT Hyderabad, Mechanical and Aerospace Engineering | Engineering core: solver, checks, modifications, commercial, governance, MCP server, stand-in, benchmark |

Track 03 (Vertical Agents), Student division. Built during the hackathon period with Claude Code.
