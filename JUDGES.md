# For judges: Equiva in five minutes

Equiva proves whether a substitute for late equipment will work in the real system, before anyone orders it. It
is a set of specialist tools served over MCP (33 tools). The engineering, commercial and governance numbers come
from deterministic code, never from a language model. Every extracted value carries a quote checked against its
source page. Missing data stays UNKNOWN, and UNKNOWN never passes.

## 1. Look (1 minute, nothing to install)

- https://equiva.onrender.com/app/chat: a procurement agent (a labelled stand-in, not Kaya's Amber) calls Equiva's
  tools. Open any tool call to see its full input and response. The first visit after a quiet spell takes about
  50 s to wake.
- https://equiva.onrender.com/app/review: the review dashboard for the pump demo case. The dark panel at the top
  always shows the current answer, and its yellow line says whose turn it is and what to press next. (The classic
  dashboard is still at /index.html.)
- https://equiva.onrender.com/app/switchgear: the second equipment class, low-voltage switchgear case SWGR-1
  [SYNTHETIC]. A, B and C are screened live (deterministic, no model); B, the fastest quote, fails because its
  80 %-rated main breaker would carry 2187.5 A against 2000 A with one feed out.
- The site runs with no API key: language steps replay recorded model outputs, labelled as recorded.
- The same app also runs on Vercel, with the same paths: https://equiva-kaya.vercel.app (for example
  `/app/chat`, `/app/review`, `/app/switchgear`). Each Vercel instance keeps its own copy of the demo case, so the
  steps you take can reset when Vercel recycles an instance. Uploading your own files needs the Render site or a
  local run.

## 2. Run it (3 minutes, Windows, Python 3.12, no key needed)

```
py -3.12 -m venv .venv && .venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pytest -q
.venv\Scripts\python scripts\mcp_demo_client.py
```

The last command starts the MCP server over stdio and lists all 33 tools. Then try three things the pump demo does
not show.

**Low-voltage switchgear, one call per candidate** (synthetic case SWGR-1, no model, about 50 ms each):

```
.venv\Scripts\python -c "from equiva.services.screening_svc import screen_substitution as s; D='data/demo/swgr1/'; [print(s(D+'SWGR1_spec_section_26_24_13.pdf', datasheet_path=D+f, project_data_path=D+'swgr1_project_data.json').result['plain_summary'][:220], end='\n\n') for f in ('SWGR1_A_DEMO-MFR-ALPHA.pdf','SWGR1_B_DEMO-MFR-BRAVO.pdf','SWGR1_C_DEMO-MFR-CHARLIE.pdf')]"
```

Expected answers:
- A: DIRECT.
- B: INCOMPATIBLE. Its main breaker is 80 %-rated; with the partner side out it would carry 1.25 × 1750 = 2187.5 A
  against a 2000 A rating. Its datasheet alone does not show this.
- C: CONDITIONAL. It needs a top-entry pull section, which is checked against the room.

**Vendor pre-qualification from cited evidence** (synthetic dossiers):

```
.venv\Scripts\python -c "from equiva.services.commercial_svc import prequalify_vendor as p; r=p('DEMO Supplier Two [SYNTHETIC]', records_path='data/demo/prequal/supplier_two_records.json', as_of='2026-12-08'); print(r.result['overall'], [(c['check'], c['status']) for c in r.result['checks']])"
```

Expected answer: `review`. The licence is recorded as both active and suspended; the conflict is shown, not
resolved. The sanctions screening is 98 days old.

**Market lead time from a cited public report:**

```
.venv\Scripts\python -c "from equiva.services.commercial_svc import leadtime_prior as l; r=l('lv_switchgear', 40); print(r.findings[0].business_message); print(r.evidence[0].file_or_url)"
```

**An agent takes the switchboard through every gate, over MCP** (about 8 s, no model, transcript in
[docs/SWGR1_HANDOFF.md](docs/SWGR1_HANDOFF.md)):

```
.venv\Scripts\python scripts\swgr1_handoff.py
```

A scripted procurement-agent stand-in (not Amber, no model) does five things, using 30 tool calls:
- screens A, B and C, pre-qualifies their suppliers, costs and forecasts them, and ranks them;
- is refused when a manager tries to approve B and when a supplier e-mail claims manager approval;
- watches C's release stay blocked until an engineer clears the five analyses Equiva cannot compute and the
  approvals are recorded;
- gets release allowed;
- sees release blocked again when the supplier downgrades C's main breaker in datasheet revision 2.

## 3. Try your own package

- **A pump:** spec PDF, supplier datasheet, curve table (CSV with units in the column names) and a small project
  JSON. See [data/screen_your_own/README.md](data/screen_your_own/README.md).
- **Low-voltage switchgear:** spec PDF, one datasheet, and a project JSON with fault sources, operating states and
  the room, in the shape of
  [data/demo/swgr1/swgr1_project_data.json](data/demo/swgr1/swgr1_project_data.json).
- Put your files in a folder and set `EQUIVA_DOC_ROOTS` to it.
- To run the language steps on your own Gemini key, see README §2.
- Anything else (chillers, transformers, switchgear above 600 V) comes back OUT_OF_SCOPE with a hand-off, never a
  guess.

## 4. Results, and where each number comes from

Every number is produced by a committed script into a committed file. Misses are published.

| What | File | Kind |
|---|---|---|
| Real public switchgear documents (10 PDFs): field accuracy, invented values, citation validity | [docs/REAL_T2.md](docs/REAL_T2.md) | real documents, truth written down before the run |
| Real manufacturer pump data (Pedrollo F 80/160) against the demo system | [docs/REAL_DATASHEET.md](docs/REAL_DATASHEET.md) | real product data, synthetic system |
| Sealed blind set, 30 pumps + 30 switchgear, against a one-prompt LLM baseline | [docs/BLIND_T2.md](docs/BLIND_T2.md), score in [docs/BLIND_T2_SCORE.md](docs/BLIND_T2_SCORE.md) | consistency check (synthetic, key sealed by hash, revealed after the run) |
| 280 generated pump cases vs datasheet matching and an LLM-only comparison | [docs/RESULTS.md](docs/RESULTS.md) | consistency check (generated) |
| Earlier blind hold-out ("Hospital Beta") | [docs/BLIND_TEST.md](docs/BLIND_TEST.md) | consistency check (synthetic) |
| Quotes verified against source pages | [docs/CITATIONS.md](docs/CITATIONS.md) | measured |
| Lead-time priors and their sources | [docs/LEADTIME_PRIORS.md](docs/LEADTIME_PRIORS.md) | cited public reports |
| Local-model deployment | [docs/PRIVATE_DEPLOYMENT.md](docs/PRIVATE_DEPLOYMENT.md) | built, **not measured** |

"Consistency check" means the expected answers come from rules we also wrote. Such a test shows the code applies
the rules correctly on documents it has not seen. It does not show the rules are right. The real-document rows are
the ones that test reading the world as it is.

## 5. What to be sceptical about

- All demo companies, prices and lead times are synthetic and labelled; no real supplier was contacted.
- The switchgear reader is rule-based. On real master specifications, the first run filled some fields from option
  lists. The fix was tuned on those same documents ([docs/REAL_T2.md](docs/REAL_T2.md)).
- On the sealed blind set the frozen switchgear reader got 18 of 30, with 12 abstentions from empty fields. Reader v3
  fixes those layouts and gets 30 of 30, but it was written after the key was revealed, so the headline stays 18 of 30.
- Unsupported analyses are reported as UNKNOWN and block release until a named engineer clears them. For pumps:
  nozzle loads, pipe stress, transients. For switchgear: protection coordination, arc flash, seismic.
- The free model quota limited how many live model calls we could measure; cases that could not run are listed as
  not run.
