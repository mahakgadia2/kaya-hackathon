# Agent profile: model, tokens and latency per language agent (M5)

Measured by `scripts/agent_profile.py`. It runs the SYNTHETIC §15 demo headless through the REST API, without
`force_fixture`, and records every call to `equiva.llm.generate_json`. The agent code is unchanged; the script wraps
that function. Only language agents call a model. The engineering, commercial and governance tools make no model
calls at all (see RESULTS.md for their timings).

- **Replay** sections use no API calls. Calls come from the committed `.llm_cache/`, and token counts are the ones
  measured when each entry was recorded live. Latency is not stored in the cache, so it shows as "not measured".
- **Live** sections make real calls with the cache bypassed: latency and tokens are measured in that run. Free tier
  (no billing), so cost is $0. The model may differ from the one the demo cache was recorded with: each section names
  its model.
- A "cache miss" or "quota" row means that call got no model answer. The agent then used its rule-based or fixture
  path, exactly as the app does.

Sections below are pasted unedited from the script's output, oldest first.

## Agent profile — replay, `gemini-2.5-flash`

- Command: `python scripts/agent_profile.py --model gemini-2.5-flash`
- Run: 2026-12-05 15:23 local, Python 3.12.10; 1 pass(es) of the SYNTHETIC §15 demo; 12 model calls; wall time 3.2 s

| Agent | Tool | Calls | Outcome | Model | Input tokens | Output tokens (incl. thinking) | Latency |
|---|---|---|---|---|---|---|---|
| nameplate | read_nameplate | 1 | 1× cached | gemini-2.5-flash | 1,329 | 702 | not measured (no live call) |
| sourcing | generate_technical_clarification | 1 | 1× cache miss | gemini-2.5-flash | not measured | not measured | not measured (no live call) |
| sourcing | process_supplier_reply | 4 | 4× cached | gemini-2.5-flash | 549 (min 514, max 584) | 602 (min 454, max 675) | not measured (no live call) |
| spec_intel | extract_requirements | 1 | 1× cached | gemini-2.5-flash | 1,226 | 2,728 | not measured (no live call) |
| submittal_review | review_submittal | 5 | 5× cached | gemini-2.5-flash | 660 (min 602, max 745) | 1,333 (min 1,033, max 2,075) | not measured (no live call) |

Total over the run: 8,053 input + 12,505 output tokens recorded (11 calls with token counts).

Calls that did not reach a model answer (the agent fell back to its rule / fixture path):

- sourcing/generate_technical_clarification: cache miss — GEMINI_API_KEY / GEMINI_MODEL not configured

## Agent profile — live, `gemini-3.5-flash-lite`

- Command: `python scripts/agent_profile.py --model gemini-3.5-flash-lite --live`
- Run: 2026-12-05 15:24 local, Python 3.12.10; 1 pass(es) of the SYNTHETIC §15 demo; 12 model calls; wall time 61.8 s

| Agent | Tool | Calls | Outcome | Model | Input tokens | Output tokens (incl. thinking) | Latency |
|---|---|---|---|---|---|---|---|
| nameplate | read_nameplate | 1 | 1× live | gemini-3.5-flash-lite | 1,329 | 503 | 4,617 ms |
| sourcing | generate_technical_clarification | 1 | 1× live | gemini-3.5-flash-lite | 331 | 290 | 2,220 ms |
| sourcing | process_supplier_reply | 4 | 4× live | gemini-3.5-flash-lite | 549 (min 514, max 584) | 609 (min 473, max 679) | 3,997 ms (min 2,547, max 5,171) |
| spec_intel | extract_requirements | 1 | 1× live | gemini-3.5-flash-lite | 1,226 | 2,846 | 7,012 ms |
| submittal_review | review_submittal | 5 | 1× cached, 4× live | gemini-3.5-flash-lite | 660 (min 602, max 745) | 1,161 (min 796, max 2,081) | 4,006 ms (min 3,011, max 5,064) |

Total over the run: 8,384 input + 11,881 output tokens recorded (12 calls with token counts).

Reading the live section:
- The 12 calls include one repeat. The same datasheet is reviewed twice in a pass with an identical prompt, so the
  second call was served by that run's own temporary cache: 11 requests reached the API.
- Thinking tokens are counted as output, so output exceeds input for extraction and review.
- One pass of the demo costs about 20k tokens. At 2–7 s per call, that is roughly a minute of language-model time in
  total; the engineering verification (~57 ms per candidate, three solver runs) is not in that minute.
- To measure the demo model itself (`gemini-2.5-flash`, which recorded the cache), run
  `python scripts/agent_profile.py --model gemini-2.5-flash --live --out docs/AGENT_PROFILE.md` with a key that still
  has quota for it.
Re-run after Mahak's 9322cec re-recorded the spec_alpha extraction (schema gained `head_unit_as_written`):

## Agent profile — replay, `gemini-2.5-flash`

- Command: `python scripts/agent_profile.py --model gemini-2.5-flash`
- Run: 2026-12-05 15:28 local, Python 3.12.10; 1 pass(es) of the SYNTHETIC §15 demo; 12 model calls; wall time 3.2 s

| Agent | Tool | Calls | Outcome | Model | Input tokens | Output tokens (incl. thinking) | Latency |
|---|---|---|---|---|---|---|---|
| nameplate | read_nameplate | 1 | 1× cached | gemini-2.5-flash | 1,329 | 702 | not measured (no live call) |
| sourcing | generate_technical_clarification | 1 | 1× cache miss | gemini-2.5-flash | not measured | not measured | not measured (no live call) |
| sourcing | process_supplier_reply | 4 | 4× cached | gemini-2.5-flash | 549 (min 514, max 584) | 602 (min 454, max 675) | not measured (no live call) |
| spec_intel | extract_requirements | 1 | 1× cached | gemini-2.5-flash | 1,248 | 2,802 | not measured (no live call) |
| submittal_review | review_submittal | 5 | 5× cached | gemini-2.5-flash | 660 (min 602, max 745) | 1,333 (min 1,033, max 2,075) | not measured (no live call) |

Total over the run: 8,075 input + 12,579 output tokens recorded (11 calls with token counts).

Calls that did not reach a model answer (the agent fell back to its rule / fixture path):

- sourcing/generate_technical_clarification: cache miss — GEMINI_API_KEY / GEMINI_MODEL not configured

