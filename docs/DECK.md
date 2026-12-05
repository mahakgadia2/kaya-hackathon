# Submission deck — text copy for review (board L4)

The deck itself is a Claude slides artifact owned by Udit (private until he shares it). This file is the same text, slide by slide, so wording can be reviewed in git. Every number is from the repo: RESULTS.md, BLIND_TEST.md, REAL_DATASHEET.md, README §9, the demo table in CLAUDE.md and the full test run (346 passed). Edit wording here or on the board; Udit's Claude copies changes into the deck.

### Slide 1 · `cover`

Kaya AI Grand Challenge 2026 · Track 03
## Equiva
Proof before procurement
Specialist agents, callable over MCP, that prove with deterministic physics whether a substitute pump works in the actual system before anyone buys it.
Demo project data is synthetic and labelled as such. Every figure in this deck is measured from the repository.

> Speaker notes: Equiva answers one question a procurement agent cannot answer alone: if the specified chilled-water pump is late, which substitute actually works in this building, and when can it really be running? Everything that follows is measured, not projected.

### Slide 2 · `problem`

The problem
## A specified pump is late. Which substitute is safe to buy?
A procurement agent can match catalogue specs and quotes. It cannot tell whether the substitute will run in this building’s piping, or when the system will actually be in service.
Matching specs ≠ engineering compatibility
A pump that hits the nominal duty point can still fail at the building’s other operating scenarios, on NPSH, on motor load or at its connections.
Earlier delivery ≠ earlier commissioning
The pump is ready to run only when delivery, site works, installation and testing are all done. The quoted lead time is one input, not the answer.

> Speaker notes: These two insights drive every screen and every report in Equiva. The demo case shows both in numbers.

### Slide 3 · `flows`

Demo case · synthetic project data
## Physics across every scenario, not one duty point
Scenario (allowed flow) | Pump A | Pump B | Pump C | C + discharge spool |
Low resistance (100–115 m³/h) | 110.55 | 113.39 | 108.71 | 107.74 |
Nominal (99–101 m³/h) | 100.00 | 100.00 | 100.00 | 99.24 |
High resistance (91–105 m³/h) | 91.99 | 90.45 — FAIL | 93.09 | 92.48 |
Operating flow in m³/h, solved where the pump curve meets each system curve (closed form Q = √(H₀ / (a + K)), reproduced in tests). B meets the nominal duty exactly and still fails at high resistance. C needs a spool to match the specified top-vertical discharge; the spool adds resistance, and every scenario is re-solved with it.
Pumps A, B and C are synthetic demo equipment (DEMO… [SYNTHETIC]), not real products.

> Speaker notes: Pump B looks like a perfect match on paper: 100 m³/h at the nominal point. At high resistance it delivers 90.45, below the 91 minimum. That is the first insight in one row. The spool column shows the permitted-modification test: Equiva re-solves all scenarios with the spool's extra resistance and C still passes.

### Slide 4 · `readiness`

Demo case · cost and readiness
## C is ready about 20 days earlier for ₹10,000 more
d38
Pump A ready to run · ₹2.80 L installed · delivery day 35
d18
Pump C + spool ready to run · ₹2.90 L installed (₹2.30 L pump, ₹0.20 L install, ₹0.40 L spool)
d21
Project target day. Pump B is cheaper and faster but not viable, so it is excluded.
Ready day = max(delivery, site readiness) + install + test. For C: max(14, 15) + 2 + 1 = 18. Also given as a P10 / P50 / P90 range from a seeded Monte Carlo over the schedule, with the activity that drives the slowest 10 % of runs. Equipment readiness only; a quoted lead time is not a guarantee.
Synthetic demo prices and lead times; never attached to a real company.

> Speaker notes: Second insight: C delivers on day 14, but its spool and site works finish on day 15, so it is ready on day 18, not day 14. Equiva shows that arithmetic and a forecast range instead of a single promise.

### Slide 5 · `architecture`

How it works
## Language models read. Deterministic code decides.
Inputs
Spec PDF, datasheets, nameplate photo, supplier e-mails (untrusted data)
Agents
Gemini for language only: extraction with page citations, reply parsing, RFQ wording
27 MCP tools
One service function = one tool, each returning evidence, confidence and a review flag
Deterministic core
Engineering, commercial and governance code: every number, every verdict, every gate
Callers
A procurement agent over MCP (stdio or HTTP), our web app over REST
The model never produces an engineering or commercial number. Without an API key, engineering, bid leveling and forecasting still run; language steps replay labelled recorded outputs. Our Amber stand-in calls the same 27 tools: it is a stand-in, not Amber.

> Speaker notes: Equiva plugs into a procurement agent like Kaya's Amber as a set of MCP tools. The split matters for trust: Gemini only reads and writes language, and every number in the verdict comes from tested deterministic code.

### Slide 6 · `clarify`

Demo case · the clarification loop
## Equiva asks the supplier what the submittal left out
1 · Review
Submittal review finds C’s undeclared side-horizontal discharge (spec: top-vertical) and missing NPSHr
2 · Ask
A targeted clarification e-mail asks for exactly those two items
3 · Read reply
The reply gives NPSHr and GA drawing rev 2. It is parsed as data and can never change instructions
4 · Reverify
Old results are invalidated and every check runs again on the new revision
5 · Hold
Nozzle loads stay UNKNOWN: release is blocked until an engineer records a clearance
The demo e-mail exchange is simulated (.demo.invalid addresses). A supplier scenario in the demo data carries a prompt-injection attempt; it is treated as untrusted text and changes nothing.

> Speaker notes: This is where Equiva goes beyond a one-shot check: missing data becomes a targeted question, the answer is reverified, and anything Equiva cannot analyse stays UNKNOWN and blocks release.

### Slide 7 · `gates`

Governance
## Three approvals, enforced in the backend
**Engineer**
Technical approval. Records clearance for each UNKNOWN check; a FAIL cannot be cleared by anyone else.
**Manager**
Approves the spend. A manager approval can never clear a technical FAIL.
**Procurement**
Drafts and releases the purchase order (simulated in the demo).
Each approval is pinned to the configuration, quote, requirement and modification revisions it saw. When the supplier later swaps the motor to 18.5 kW, the approvals are voided and the case reopens.
UNKNOWN is never PASS. Every report says it needs responsible engineering review; screening is not authorisation.

> Speaker notes: The UI only displays the gates; the backend decides. This is the trust story: nothing gets released on a guess, and a material change after approval undoes the approval automatically.

### Slide 8 · `benchmark`

Measured benchmark · 280 unseen generated cases
## Zero unsafe acceptances in 280 cases
100.0 %
Equiva: accuracy on 280 cases, 0.0 % unsafe acceptance, about 57 ms per verification, no model calls
62.1 %
Nominal-duty matching: accuracy on the same 280 cases, with 19.9 % unsafe acceptance
57.1 %
LLM-only spec comparison (Gemini): accuracy on 21 cases, abstained on 47.6 %, 15.6 s per case
Cases are synthetic, generated with a fixed seed across seven kinds (off-design fail, missing NPSHr, wrong frequency, out-of-domain curve, motor overload, low suction, random). Labels are computed in closed form, independently of Equiva’s engine. Source: docs/RESULTS.md, written by scripts/run_benchmark.py.

> Speaker notes: Unsafe acceptance is the number that matters: calling an incompatible pump fine. Spec matching does that on one case in five. Equiva's abstentions (21.4 %) are the cases with genuinely missing data, where INSUFFICIENT EVIDENCE is the right answer.

### Slide 9 · `blind-real`

Beyond our own test data
## Blind test and a real datasheet
**Blind hold-out, one frozen run**
4 of 5
Correct verdicts on a new spec style in US units, sealed answer key. 0 of 2 incompatible pumps accepted. The miss was a cautious CONDITIONAL on a pump that should pass; a labelled replay after two generic fixes gives 5 of 5.
**Real public data**
2 real pumps
Pedrollo F 80/160A and B, from the maker’s published datasheet, a page cited per value, checked against our synthetic demo duty. Both INCOMPATIBLE: A gives 123.76 m³/h against a 115 maximum and its 22 kW motor exceeds 18.5 kW; B misses the allowed flow in all three scenarios.
The real-pump result is about fit to a synthetic duty, not product quality. Sources: docs/BLIND_TEST.md, docs/REAL_DATASHEET.md.

> Speaker notes: Two ways we tested outside our own generator. The blind package was built in a different style and frozen before the run; we report the first-run number even after fixing the miss. The Pedrollo pumps are real products from a public datasheet; they are simply the wrong size for our demo system, and Equiva says exactly why.

### Slide 10 · `cost-limits`

Cost and limits
## Cost per run, and honest limits
**Models, cost and latency**
- Spec extraction: gemini-2.5-flash, 7.1 s for a 4-page spec
- Nameplate photo: gemini-2.5-flash vision, 5.6 s
- One demo pass: 12 model calls, about 8–12k tokens
- Engineering, cost, schedule, gates: no model, about 57 ms per candidate
- Measured cost $0 on the free tier; paid-tier cost not estimated
- 346 automated tests pass; none calls a live model
**Honest limits**
- Demo project data is synthetic; e-mails are simulated
- Our Amber stand-in is not Amber
- Nozzle loads, pipe stress, foundations, transients and protection coordination are not analysed: they stay UNKNOWN and block release
- Centrifugal pumps only; other equipment is reported out of scope
- Forecast slip ranges and plug costs are labelled assumptions
Screening result requiring responsible engineering review; not an approval for purchase.

> Speaker notes: Close on honesty: what runs, what it costs, and the analyses we deliberately leave to a human engineer. Those limits are enforced in code, not just written here.
