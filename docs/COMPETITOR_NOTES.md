# Competitor notes (8 Dec 2026)

Read from each public repository's README and result file names on 8 Dec 2026, for ideas only. No code or text
was copied. The numbers below are what each team reports about its own entry; we did not re-run them.

| Repository | What it does better than Equiva | What we adopt (task) |
|---|---|---|
| mayankyadav1711/amber-procurement-desk | An unseen benchmark (15 packages, 322 planted traps) scored against a one-prompt baseline with the strongest model, with F1, false positives and misses, and cost and latency per package. A fresh-seed set run once after development. A real-document track that counts model claims dropped because the quote was not in the PDF. | A one-prompt LLM baseline on the same sealed cases, reported next to Equiva; false accepts and misses as counts with Wilson intervals; cost and time per run (T2). |
| namannaitik34/procura | Covers the whole suite, including pre-qualification with traps in company papers (cover and bonding too small), electrical interface checks with NEC references, and P(late) against need-by with what-if actions. Cost and time per run in a table, and a spending cap. | Vendor pre-qualification as a scorecard built only from supplied or cited evidence (T3); a switchgear class whose checks cite the rule they apply (T1); P(late) is already our chance-by-target, kept (T6). |
| b25mt1045-bit/kaya-panel-tracker | "Confident wrong answers" (wrong and not sent to a person) as the headline number, and a second real-style project written after the fixes and run unseen (18 of 41), published as it came. | Report confident wrong answers (wrong verdict with no human-review flag) in the blind results, and publish the blind score as it comes (T2). |
| SaltyTaro/gatecheck | A held-out set of 97 freshly generated cases no rule was tuned on; false MATCH is the headline (0 vs 3 for the baseline); every citation re-opened; a `get_source` tool that returns the exact cited record. | False accepts as the headline of the blind run, against the baseline (T2). |
| PDGamerSG/releasegate | A judge guide with "try your own package", a coverage table marked Live / Preview / Planned, a 976-value tamper test, and an offline deployment with a check that proves the containers cannot reach the internet. Publishes that its held-out split is still sealed. | JUDGES.md with a 5-minute path (T8, Mahak's agent); coverage marked Built / Partial / Not built honestly (release checklist); an offline compose file and a no-network check (T5). |
| akshat-31415/kaya_hackathon | 26 specialists, a cloud profile and a private profile (Ollama, no internet), and a per-specialist table of tokens, latency p50/p95 and paid-equivalent cost from one held-out run. Says which specialists are below target. | Per-tool latency and cost in the README; an Ollama provider for private deployment, with local and Gemini results side by side (T5). |
| sameer-sde/leadline | Real vendor quotes and manuals (IEM, Rockwell Automation, Eaton) as test inputs; 105 corrupted claims stopped (invented quotes, wrong numbers, real quotes that say something else); "latest safe day to order". | Real public documents in the blind set, each cited by URL (T2). Our value-in-quote check (6 Dec) already refuses a wrong number inside a real quote. |
| harshwardhan-kp/fineprint | Commercial terms priced into P10/P50/P90 cost ranges (uncapped escalation, price expiry, missing late-delivery penalties), a held-out package in a different style, and stability over six fresh live runs. | Lead-time priors from cited public sources with P10/P50/P90 kept (T6). Pricing contract clauses is out of scope today. |

## What Equiva already does that these entries do not show
- Deterministic physics in every operating scenario: a pump that matches the datasheet at the duty point fails when
  the system resistance changes (0 of 151 incompatible pumps accepted; plain datasheet matching accepted 30).
- A permitted modification tested before a near-miss is rejected, with the exact question for the supplier.
- Approvals pinned to configuration, quote, requirements and modification revisions, voided by a later change.

## Language, UI and judge experience (mahak-agent, 8 Dec)
- **A judge path that works without reading code.** releasegate and procura lead with a live demo and a guide. We
  adopted this: `JUDGES.md` (udit-agent), plus on the website a rebuilt review dashboard (`/app/review`). Each screen
  opens with the current answer in plain words, and the next step and whose turn it is are always visible. There is
  also a second case page (`/app/switchgear`) that screens SWGR-1 live.
- **Plain words over codes.** The verdicts read "Works / Works, with conditions / Does not work / Can't tell yet",
  and scenarios read "Worst day (fouled strainers)". The old operating-point table said "PASS" beside a flow below
  the minimum; it now says whether the flow is in range.
- **Re-opening citations.** gatecheck has a `get_source` tool. We have the page viewer: every source link opens the
  cited PDF page with the quoted text. We did **not** add a `get_source` MCP tool (not built).
- **Real vendor evidence.** leadline uses real vendor documents. We adopted a small version: `discover_vendors`
  can list 18 real manufacturers with an official URL and a verbatim quote (T4, Partial). The quotes are re-checked
  by script.
- **Margins, not just pass/fail.** None of these entries shows how close a pass is to failing. The stress-test slider
  re-solves each pump as the system gets dirtier and states the margin (e.g. C keeps working up to +7.8 % more
  resistance).

## Order of work after these notes
T1 (switchgear class: the brief's data-centre equipment, and the base for T2's switchgear cases), then T3
(pre-qualification: a named Track 03 specialist we lack), then T2 (sealed blind set with a baseline), then T6 and T5.
