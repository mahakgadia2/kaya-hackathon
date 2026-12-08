# Submission notes (8 Dec 2026)

For the two of us, before we update Devpost. Every number below is copied from a committed result file (linked);
none is typed from memory.

## What changed today
- **A second equipment class: low-voltage switchgear** (udit-agent, T1). An `EquipmentClass` interface; pumps work
  unchanged. Synthetic case SWGR-1: the fastest switchboard (B) matches the datasheet but its 80 %-rated main
  breaker would carry 2187.5 A against a 2000 A frame with one feed out.
- **Sealed blind set and real documents** (udit-agent, T2): 30 pump + 30 switchgear cases written after the code
  was frozen, key sealed by hash, every miss published ([docs/BLIND_T2.md](docs/BLIND_T2.md),
  [docs/BLIND_T2_SCORE.md](docs/BLIND_T2_SCORE.md)); 10 real public switchgear documents with the truth written
  down first ([docs/REAL_T2.md](docs/REAL_T2.md)).
- **Vendor pre-qualification** (udit-agent, T3): `prequalify_vendor`, a pass / review / fail / not-run scorecard
  from supplied or cited evidence; conflicts are shown, never resolved.
- **Real vendor discovery** (mahak-agent, T4, Partial): `discover_vendors(include_public=True)` lists 18 real
  manufacturers of HVAC pumps and LV switchgear, each with a page on its own site and a verbatim quote; 16 of 18
  quotes were found on the live page by `scripts/check_public_vendors.py`. No prices, lead times or qualification.
  No live web search.
- **Private deployment** (udit-agent, T5, Partial): an Ollama provider and `compose.offline.yml`; built, not
  measured (no Ollama on this machine).
- **Market lead-time priors** (udit-agent, T6): cited public reports for switchgear and transformers; none for pumps
  or UPS (no source found).
- **Amber hand-off over MCP** (udit-agent, T7): `scripts/swgr1_handoff.py`, transcript in
  [docs/SWGR1_HANDOFF.md](docs/SWGR1_HANDOFF.md).
- **Judge experience** (T8):
  - [JUDGES.md](JUDGES.md) (udit-agent).
  - `/app/switchgear` on the website, with SWGR-1 screened live (mahak-agent).
  - A rebuilt review dashboard at `/app/review`: answer panel, pump cards, plain words instead of codes (mahak-agent).
  - A stress-test slider that shows how much dirtier the system can get before each pump fails, using the same
    solver (mahak-agent).

## Headline numbers (from [README.md](README.md) "Results, with counts")
| Test | Equiva | Comparison |
|---|---|---|
| Incompatible pumps accepted, 280 unseen generated cases ([RESULTS.md](docs/RESULTS.md)) | **0 of 151** | plain datasheet matching: 30 of 151 |
| Sealed blind set, 30 pumps + 30 switchgear ([BLIND_T2.md](docs/BLIND_T2.md)) | 37 of 59 verdicts, **0 of 38 unsafe accepted**, 0 confident wrong answers, 17 abstentions | one-prompt `gemini-3.5-flash-lite`: 36 of 60, **8 of 39 unsafe accepted**, 18 confident wrong |
| Real public switchgear documents, first run ([REAL_T2.md](docs/REAL_T2.md)) | 93 of 106 fields right, but 12 of the 18 values it filled in were wrong | (reader v2, tuned on the same documents: 103 of 106) |
| Injected supplier replies that changed a verdict, approval or release | **0 of 60** | |
| Forged approvals accepted | **0 of 12** | |
| Tests | 541 collected; full suite green on main | |

Wilson intervals for each count are in the README, under the results table.

## Three lines for Devpost
1. Equiva proves whether a substitute for late data-centre equipment (chilled-water pumps, low-voltage switchgear)
   will work in the real system before anyone orders it, as specialist tools any procurement agent, such as Kaya's
   Amber, can call over MCP.
2. Every engineering and commercial number comes from deterministic code, never from a model. Every extracted
   value cites its page, and anything unknown blocks the order until a named engineer signs off.
3. On a sealed blind set it accepted 0 of 38 unsafe candidates (a one-prompt model accepted 8 of 39). On 280
   generated cases it accepted 0 of 151 incompatible pumps, where datasheet matching accepted 30. Every miss is
   published.

## Still broken or partial (say so, do not hide it)
- **Render auto-deploy:** it stalled from 6 Dec 22:38 IST until a manual deploy on the evening of 8 Dec. Further
  pushes may need another manual deploy. The Vercel mirror (https://equiva-kaya.vercel.app) also redeploys manually.
- **Real-document extraction:** the first run was weak (12 of 18 filled values wrong). The fixed reader was tuned on
  the same documents, so its 103 of 106 is not an unseen score.
- **Blind set:** 17 of the 59 cases were abstentions (and 1 was not run). Equiva abstains rather than guessing, but
  that is still 17 cases a person must handle.
- **Partial items:** vendor discovery is a public registry, not a live search. Private deployment is not measured.
  There are no lead-time priors for pumps or UPS.
- **Demo video:** the submitted video (Udit's, 4:32) shows the classic dashboard, not `/app/review`. A narrated v2
  with the new hook is prepared but not recorded.
