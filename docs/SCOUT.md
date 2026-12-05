# Market scout: what practitioners ask for that Kaya does not seem to cover

Udit's session runs a research-only web scout about every 3 hours. It reads public pages and never posts or logs in;
usernames are not recorded. Each finding below says how well it is sourced. Ideas that hold up become tasks on the
Loop board in `docs/COORDINATION.md`.

## Run 1 (5 Dec)

**Limits of this run.** kaya.ai did not resolve, so Kaya's offering is known second-hand (datadrivenaec.com tool page,
constructionbriefing.com). Reddit was blocked to the scout; Eng-Tips and Mike Holt forum pages were seen as search
snippets only. Recent independent material is thin; much 2025-26 content is vendor marketing.
Kaya, as described by third parties: RFP drafting and bid leveling for owner-furnished equipment, fabrication-to-install
tracking with risk flags, lead-time and submittal-dependency risk, a delivery calendar, Amber Q&A over project data.
No sign of engineering validation of substitutes.

| # | Need | Evidence (paraphrased) | Checked | Kaya gap | Equiva feature | Owner, size |
|---|---|---|---|---|---|---|
| 1 | A substitute needs a defensible, quick-to-sign proof of equivalence, in the format the spec already asks for | A standard Section 01 25 00 substitution procedure (University of Houston master spec, 07/2023) asks each request for a detailed comparison of significant qualities (performance, weight, size, warranties), the deviations, and a list of changes needed to other parts of the work. ASCE *Civil Engineering* (2021): the contractor must show the substitute equals the original in every essential respect. Forum snippets: engineers have little fee to review products they did not specify. | UH PDF text read by Udit's session: confirmed | High confidence | Substitution Request export in 01 25 00 shape, filled from Equiva's evidence | Mahak (L8), S |
| 2 | Knock-on changes to other trades are missed | Same UH section asks for "coordination information, including a list of changes or revisions needed to other parts of the work" and that the substitute not adversely affect other trades. A state agency spec makes the contractor coordinate equipment differences with structural, electrical and plumbing. | UH: confirmed; others: scout only | High | Coordination-impact list per trade, from the interface checks Equiva already runs | Udit (L10), S-M |
| 3 | Deviations get buried in submittals instead of declared | EJCDC article (K. O'Beirne): AIA A201 §3.12.8 and EJCDC C-700 ¶7.16.A.3 require a deviation to be shown in the submittal **and** in a separate written notice. | EJCDC page read: confirmed | Medium | Formal Deviation Notice generated from the submittal review, with both citations | Mahak (L9), S |
| 4 | "In service" is the real date; submittal review loops drive it | Vendor/sponsored articles (2026) on long-lead data-centre equipment: much of a quoted lead time is factory queue and review holds; early arrival does not mean the project is ahead. | Scout only (vendor content) | Medium (Kaya forecasts lead time) | Show which stage drives the P90 ready day | Udit (L11), S |
| 5 | Supplier revisions slip in unflagged changes | Shop-drawing review deck (vendor, 2026); an architects' forum thread; a contract clause requiring the builder to call out unrequested changes. | Scout only, weak | Medium-low | Already in Equiva: material change voids approvals and re-verifies (motor swap). Emphasise it in the video rather than build more. | none |

**Rejected:** bid leveling (Kaya and Procore already do it), generic supplier e-mails (Amber overlap), delivery
calendar (Kaya has one), price benchmarking and supplier reliability scores (would need real prices or delivery
history we do not have, i.e. fabrication), quantity take-off (out of scope).

## Competitor scan 1 (5 Dec)

The Devpost project gallery is unpublished, so this is from public GitHub READMEs only (about 14 Track 03 repos
pushed 21 Nov - 5 Dec). Their results are self-reported; we ran none of their code. Scores are a scout's guesses.

**Rules (read by Udit's session on the Devpost rules page):** "Round 1 submissions without a working repo and a demo
video will be considered ineligible." Public data is allowed and must be cited. Fabricated sources/vendors/products
are heavily penalised. Models must be named with cost per run. Criteria: Accuracy, Customer value, Trustworthiness,
Build quality (no published weights).

| Entry (public repo) | What it does | Notable strength |
|---|---|---|
| Pharos (kittu181707/pharos) | 14 MCP tools, **substitution and recovery planning**, compliance, leveling | Closest to our niche; live Vercel demo; public-record hold-out; Docker; no key needed |
| Amber Procurement Specialists (Amaan-Khan-09) | 9 MCP tools: submittal check, leveling, P10/P50/P90 delivery | Real public manufacturer PDFs; 256 labelled cases; includes a pump package that stops at "misses spec" |
| Procura (namannaitik34/procura) | 8 specialists, web vendor discovery, Monte Carlo delivery risk | Live demo |
| Amber Procure (shivNarang) | Leveling, compliance, delivery risk | Published accuracy table |
| A2A Procurement Desk (jaingaurav1601) | Rules-only agents, PASS/HOLD/REVIEW gate | Video and deck already done |
| Keystone (OmiChrome) | Compliance, leveling, CPM risk | Lead-time model fitted on real shipment data |

**Scout's scores for Equiva (1-10):** Accuracy 7, Customer value 7, Trustworthiness 9, Build quality 7. The leaders
(Pharos, Amaan) score about 8 across the board on their READMEs.

**Where we lead (say it in the video and deck):** physics proof in the real system (root-finding operating point,
no extrapolation, NPSH, motor load, Darcy-Weisbach spool, speed/trim counterfactuals); no public competitor does
this. Approvals voided when the supplier swaps the motor. Nameplate reading and curve digitising. Injection detection.
UNKNOWN blocks release. An LLM-only baseline (57 %) to compare against. P(ready by day 21).

**Where we trail:** no video yet (ineligible without it); repo private; no real public document (four rivals use real
manufacturer PDFs or public specs); no hosted demo; one equipment class.
