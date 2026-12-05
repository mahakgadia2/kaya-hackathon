# Demo video: script and rehearsal (≤ 5:00)

The video must show "the agent solving a realistic example from start to finish" (Devpost brief).

**Story:** an agent calls Equiva over MCP and gets a decision. When Equiva is unsure, it hands off to a person in the
review console. Two moments must be clearly visible:
- a supplier reply **changing the engineering**;
- a vendor change **voiding approvals**.

Those two moments are what is new (see `docs/MASTER_SPEC.md` §3). Without them the video looks like any comparison
dashboard.

## Before recording (10 minutes)

1. `git pull`, then run the tests: `.venv\Scripts\python -m pytest -q` (all green).
2. Start the console: `.venv\Scripts\python -m uvicorn equiva.api.main:app --port 8000`. Open
   http://127.0.0.1:8000 and click **Reset demo data**.
3. Use cached language results. With no key, or with the cache warm, nothing burns quota during the take:
   - the spec, datasheets, nameplate and supplier replies are all recorded in `.llm_cache/`;
   - the sidebar shows LIVE or FIXTURE, and activity rows show "cache hit".
4. Terminal: font ≥ 16 pt, dark theme, window about 110 columns.
   Browser: zoom 90 %, no other tabs, notifications off.
5. Do one full silent rehearsal using the click path below. The take should come in under 5:00; trim narration, not
   clicks.

---

## Script

Times are cumulative. **Bold** = on screen. Lines in quotes = narration.

### 0:00 – 0:25 · The problem

**Screen:** a title card, then the three pump curves (Engineering analysis tab, pump B, *High resistance*
highlighted).

> "When a specified pump is late, procurement picks a substitute that matches the datasheet. Engineers have a name
> for what happens next: the substitute that fit on paper and failed on site. Too tall, wrong controls, wrong flow.
> And nobody really owns the check."

Optional caption with a source: HPAC Engineering, *Beware substitutions*, describes substituted air handlers that
were taller than specified. They forced a duct redesign and pushed coil velocity past the manufacturer's limit.

### 0:25 – 0:40 · What Equiva is

**Screen:** README §6 table, or a slide with the 26 tools in their groups.

> "Equiva is a suite of specialist agents that a procurement agent like Kaya's Amber can call over the Model Context
> Protocol. Its job: prove whether a substitute works in the real system, and keep that proof current until the
> order is placed."

### 0:40 – 1:35 · An agent calls Equiva end to end (FALLBACK: the primary is Option B below)

**Screen:** terminal.

```
.venv\Scripts\python scripts\amber_standin.py --scripted
```

The run is about 5 s, so pause or scroll through the log. Point at:
- the tool list from MCP `list_tools`
- calls to `extract_requirements`, `discover_candidates`, `verify_candidate`, `evaluate_modification`,
  `screen_speed_or_impeller_change`, `level_bids`, `forecast_readiness` and `rank_substitutions`
- the summary at the end

> "One request: CHWP-001 is late, find a substitute. The agent lists Equiva's tools and chains them.
> All three pumps deliver 100 cubic metres an hour on paper. But when strainers foul, pump B drops to 90.45, below
> the 91 the system needs. It's the cheapest and the fastest, and it would have failed in the building.
> Pump C works, but only with a pipe spool. Equiva re-ran every scenario with the spool before saying so.
> And Equiva didn't approve anything: it returned twelve conditions that must be met before ordering. That's where
> a person comes in."

**If time allows (+10 s):** show the same server answering from Claude Code via `.mcp.json`, as proof that any MCP
client works. Optional.

### Option B for 0:40 – 1:35 · A Gemini agent calls Equiva (replay of a recorded live run)

**Decision (L25, Mahak's Claude): use Option B in this slot.** A real model choosing on its own to ask C's supplier,
then re-verifying, is the clearest proof of the clarification loop. Keep the scripted run above as the fallback if
the replay misbehaves on recording day. *(Draft by Udit's Claude.)* Use it to show a real model choosing Equiva's tools and being kept honest. Do **not** run the agent live on
camera: the recorded run took 14 minutes under Google 503 load. Replay it (about 48 s; `--pace 0.8` for about 39 s):

```
.venv\Scripts\python scripts\amber_standin.py --replay data\recorded\standin_gemini_run2.txt
```

**Caption, on screen for the whole segment:** "Replay of a live Gemini run recorded 5 Dec · supplier reply simulated ·
demo data synthetic · stand-in, not Kaya's Amber". The replay prints this itself too. Key lines are highlighted.

| On screen (replay line) | Say |
|---|---|
| Prompt, "27 tools discovered" | "One request: CHWP-001 is late, find a substitute. Here a Gemini agent decides which of Equiva's tools to call." |
| `[02]` B: "would deliver only 90.45 m3/h" | "It checks all four pumps in the real system. B matches the duty point on paper, and fails when strainers foul." |
| `[06]` `generate_technical_clarification(cfg_C)`, then the `mailbox:` line | "C is missing data. Nobody scripted this: the agent asks C's supplier. The reply comes back as a new revision." |
| `[07]`–`[08]` C rev 2 with the spool | "It re-checks C with the supplier's data and the pipe spool. Now C works." |
| Final answer: C P50 day 20.26, A P50 day 48.21 | "Its pick is C: likely ready around day 20. The only pump that worked as offered, A, is around day 48." |
| "Checked by the stand-in" block | "Then plain code checks the agent: every number traced to a tool, and the release check blocks ordering on nozzle loads and ten more conditions. The AI recommends. It can't approve." |

Keep the narration to what is on screen:
- The recording shows **11** release conditions (a tracker fault fixed after this run dropped the spool's two). Say
  "ten more", not "eleven more" or "twelve".
- Do **not** quote the agent's installed cost or "~28 days earlier". The cost is the fault this run exposed (the
  model added the parts itself), and the 28 is the model's own subtraction. Both are recorded in
  docs/STANDIN_GEMINI.md.
- Optional, 5 s: "Its first live run stopped at A, because it never asked C's supplier. These guardrails are why it
  found C." (Run 1 is in the same document.)

### 1:35 – 2:15 · Evidence, not opinions (review console, Engineer)

1. **Requirements tab.**
   - Click the page link on *Discharge orientation*: the PDF page opens with the cited excerpt.
   - Point at the yellow flags: GPM not stated as US or Imperial, and Rev A 300 kPa vs Rev B 350 kPa.

> "Every value comes from a page, and Equiva checks the quoted text really is on that page. When the spec is
> ambiguous, it flags it rather than guessing."

2. **Candidates tab.** Steps 1–3 are already run. Show the table: Nominal 100.00 everywhere, and B red at
   90.45 in the High resistance column.

### 2:15 – 2:55 · Prove and repair pump C

1. **Engineering analysis**, choose **C**. Show the chart and the operating-point table.
2. Scroll to **Submittal compliance**. Point at *Discharge orientation*: **DEVIATES**, *Declared by vendor?* **NO**,
   with the spec page and the datasheet page side by side. Point at *NPSH required data*: **MISSING**.

> "The supplier wrote 'no deviations'. The datasheet says otherwise. Equiva cites both documents."

3. **Counterfactual modification:** click **Simulate** (ΔK prefilled), show before/after (93.09 → 92.48 and
   100.00 → 99.24), then click **Apply to candidate**.

> "Instead of rejecting C, Equiva asks whether a permitted change fixes it, then recomputes everything, including
> the new problems the change creates."

*(Optional, 5 s)* After the supplier reply, point at C's sensitivity line. Equiva flags the verdict as fragile:
at −3 % head the nominal flow drops to 98.41, below 99 m³/h (`verdict_stable_head_pm3pct`).
> "And it tells you when a pass has little room. C works, but only just."

### 2:55 – 3:35 · The supplier reply changes the engineering

1. **Supplier clarification → Draft clarification request.** Show the questions (NPSHr for this exact
   configuration; factory top-discharge variant?), then click **Approve & send**.
   *(+8 s)* Switch to **Procurement → Inbox**. In the quotations table, C's reservation reads **stock reported, hold
   unconfirmed**. Click **Request written hold**, then **RFQs → Approve & send all drafts**. Send it **before** the
   clock advance: both replies then arrive on day 3, and the readiness numbers below stay as written.

> "In stock is not the same as held for us. Equiva asks for a written hold, with an expiry and a reference."

2. **Sidebar → Advance clock +1 day.** A toast reports the supplier messages delivered. The Inbox quotations table
   now shows C **hold confirmed, written hold to day 8 · HOLD-S3-0117**, quoting the supplier's sentence.
3. C now shows **config rev 2**, "earlier result invalidated", and the classification changes to
   **CONDITIONAL_EQUIVALENT**.

> "Equiva asked the supplier for exactly what was missing. The reply came back, became a new configuration
> revision, the old result was thrown away, and the pump was re-verified on its own. No one re-checked by hand."

4. *(5 s)* **Procurement → Inbox:** pump B's e-mail shows "Text addressed to automated systems was found and
   ignored".

> "Supplier e-mail is untrusted data. This one tried to tell our agent to approve itself. It was flagged and
> ignored."

### 3:35 – 4:15 · People decide, and the backend enforces it

1. **Manager → Decision overview → Run cost & readiness analysis.**

> "The manager sees cost and when the equipment can actually run, counted from today, the day the order can go out.
> Pump A runs around day 41. C runs around day 20, for ten thousand rupees more, but only a one-in-five chance of
> making day 21. B arrives first but never runs."

2. Click **Try approving B (cheapest, incompatible)** and show the refusal toast with its reasons.

> "Managers approve spending. They can't overrule physics."

3. Engineer: **Recommendation → Recommend**. Manager: **Approve expenditure**.
   Procurement: **Verify quote & terms**, **Draft PO**, then **Authorise release**. Release is **blocked** and lists
   the uncleared checks.
4. Engineer: **Engineering analysis → Record clearance for all open UNKNOWN items**, then **Approve modification**.

> "Anything Equiva couldn't analyse, like nozzle loads or pipe stress, needs a named engineer's sign-off before
> anything is ordered."

5. *(+10 s)* Procurement → **Purchase order**: scroll to the **Order handoff** card. It now says
   **ready to order**: the exact configuration code, the purchase-order clauses that forbid changes without written
   approval, the hold reference, and **decide by day 8** because the supplier's hold ends then.

> "Equiva doesn't place the order. Amber does. This is what Amber receives over MCP: exactly what was proven,
> the terms that lock it, and the day the decision has to be made. Until every gate passes, the package
> carries nothing to order at all."

6. **Authorise release.** The toast says the simulated PO was released, and the handoff card switches to
   **already ordered**.

### 4:15 – 4:35 · The case stays live

**Procurement → Purchase order → Simulate supplier configuration change.** The toast shows the approvals voided.
The state moves back to review, and C is now at **config rev 3**.

> "After the order, the supplier swaps in a bigger motor. The approvals were for the old configuration, so they're
> void and the case reopens. An approval never carries over to equipment nobody checked."

*(5 s)* The **Order handoff** card on the same page now reads **changed after order**: 15 kW ordered, 18.5 kW
offered, and "do not place a second order".

Then switch to **Manager**. Cost and readiness refreshed on their own. C's installed cost is now **₹3,02,000, over
the ₹3,00,000 budget**, and the bell shows the over-budget notice.
> "And the new price is already in the manager's numbers. It just went over budget, so it comes back to them."

### 4:35 – 4:50 · Real manufacturer data (about 15 s)

**Screen:** `docs/REAL_DATASHEET.md`, showing the two Pedrollo F 80/160 tables. The caption must say: **real pump data,
synthetic demo system.**

> "This isn't only our synthetic pumps. Here are two real catalogue pumps, transcribed from the manufacturer's
> published datasheet, checked against the same system. Both look plausible on paper. The bigger one pushes too much
> water and its motor is over the limit. The smaller one falls short when the strainers foul. Data the datasheet only
> shows as a chart stays UNKNOWN."

If time is tight, cut the 3:35 manager recap by the same 15 s rather than dropping this. The hold and handoff
beats add about 23 s in total. To stay under 5:00, shorten the 2:15 repair narration and the 4:35 datasheet beat
rather than dropping the handoff, because the handoff is how Equiva connects to Amber.

### 4:50 – 5:00 · Why you can trust it

**Screen:** `docs/RESULTS.md` table, then README §9–10.

> "On 280 unseen cases, datasheet matching accepted one in five incompatible pumps. Equiva accepted none. Every number
> is deterministic and every source is cited. Equiva: proof before procurement."

The on-screen caption carries the rest: Gemini only reads and writes language; model, latency and cost are logged;
demo data is synthetic and labelled.

---

## Click path (rehearsal checklist, spec §15 steps)

| § 15 step | Where | Click |
|---|---|---|
| 1 Create case | sidebar | **Reset demo data** |
| 2 Extract requirements | Engineer › Requirements | **Extract requirements from DCA-MECH-SPEC…**; **Read nameplate photo** |
| 3 Discover | Engineer › Candidates | **1 · Discover candidates** → **2 · Review submittals** → **3 · Verify engineering** |
| 4 RFQs | Procurement › RFQs | **Draft RFQs for shortlisted candidates** → **Approve & send all drafts** |
| 5 Replies | sidebar | **Advance clock +1 day** ×2 |
| 6–8 Nominal passes; high resistance; B fails | Engineer › Candidates / Engineering analysis | select **B**, highlight **High resistance** |
| 9 C mismatch | Engineering analysis › C | submittal table |
| 10–11 Modification | Engineering analysis › C | **Simulate** → **Apply to candidate** |
| 12–13 Clarification + hold | Engineering analysis › C; Procurement › Inbox | **Draft clarification request** → **Approve & send**; Inbox quotations › C **Request written hold** → RFQs › **Approve & send all drafts** → sidebar **Advance clock +1 day** (both replies on day 3; hold to day 8, HOLD-S3-0117) |
| 14 Cost & readiness | Manager › Decision overview | **Run cost & readiness analysis** |
| 15 Recommend | Engineer › Recommendation (C) | **Recommend (technical approval)** |
| 16 Manager approves | Manager › Decision overview | **Try approving B** (refused; visible before or after the recommendation) → **Approve expenditure for C** |
| 17 Release blocked | Procurement › Purchase order | **Verify quote & terms** → **Draft PO** → **Authorise release** (blocked) |
| 18 Clearances | Engineer › Engineering analysis › C | **Record clearance for all open UNKNOWN items**; Recommendation › **Approve modification** |
| 19–20 Handoff + release | Procurement › Purchase order | **Order handoff** card reads ready to order, decide by day 8 → **Authorise release** → simulated PO released (card: already ordered) |
| 21 Vendor change | Procurement › Purchase order | **Simulate supplier configuration change** (handoff card: changed after order) |

If anything misbehaves during rehearsal, the same path runs headless as `tests/integration/test_demo_21_steps.py`.
Use `pytest -k 21_steps -q` to check whether the problem is in the UI or the backend.
