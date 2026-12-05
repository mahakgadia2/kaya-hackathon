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
