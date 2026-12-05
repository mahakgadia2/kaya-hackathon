"""The Amber stand-in's agent mode, with a SCRIPTED FAKE model (no live model call, ever).

The model is replaced by a list of turns; the MCP server, tools and the stand-in's deterministic guardrails are
real. Checks: the simulated supplier mailbox (clarification -> new revision to reverify), the process check that
sends an incomplete answer back, the number-grounding check, and the release check run by the stand-in itself."""
import asyncio
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import amber_standin as st  # noqa: E402

from equiva.engineering.fixtures import load_catalogue, load_system  # noqa: E402
from equiva.services import engineering_svc  # noqa: E402


def _out(resp):
    return resp.model_dump(mode="json")


# ---------------------------------------------------------------------------------------------- pure guardrails

def test_numbers_must_come_from_tool_outputs_allowing_rounding_lakh_and_percent():
    corpus = '{"q": 110.5482, "installed_total_inr": 290000, "prob_ready_by_target": 0.56, "day": 18}'
    answer = "C gives 110.55 m3/h, costs INR 2,90,000 (2.90 L), 56 % by target, ready day 18; A ready day 99."
    assert st.ungrounded_numbers(answer, corpus) == ["99"]
    assert st.ungrounded_numbers("Three of 4 candidates fail.", corpus) == []   # small counts are allowed


def test_mailbox_delivers_the_simulated_reply_once_and_only_where_one_exists():
    ws = st.Workspace()
    state = st.AgentState(ws.candidates)
    base = load_catalogue()["cfg_C"]
    note = st.deliver_reply(ws, state, "generate_technical_clarification", {"candidate_id": "cfg_C"}, {"status": "OK"})
    ref = f"cfg_C_rev{base.revision + 1}"
    assert "SIMULATED" in note and f"$ref:{ref}" in note and "$ref:spool_plan_cfg_C" in note
    rev = ws.objects[ref]
    assert rev["revision"] == base.revision + 1 and any(c["kind"] == "npshr" for c in rev["curves"])
    again = st.deliver_reply(ws, state, "generate_technical_clarification", {"candidate_id": "cfg_C"}, {"status": "OK"})
    assert "already replied" in again
    none = st.deliver_reply(ws, state, "generate_technical_clarification", {"candidate_id": "cfg_B"}, {"status": "OK"})
    assert "No supplier reply on file" in none and "cfg_B_rev" not in " ".join(ws.objects)
    assert st.deliver_reply(ws, state, "verify_candidate", {"candidate_id": "cfg_C"}, {"status": "OK"}) is None
    assert st.deliver_reply(ws, state, "generate_technical_clarification", {"candidate_id": "cfg_C"},
                            {"status": "ERROR"}) is None


def test_process_check_names_each_missing_step_until_done():
    ws, system = st.Workspace(), load_system()
    state = st.AgentState(ws.candidates)
    gaps = st.missing_steps(state)
    assert any(g.startswith("verify_candidate for cfg_A, cfg_B, cfg_C, cfg_D") for g in gaps)
    for cid, cfg in load_catalogue().items():
        args = {"configuration": cfg.model_dump(mode="json"), "system": ws.objects["system"]}
        state.observe("verify_candidate", args, _out(engineering_svc.verify_candidate(cfg, system)))
    assert state.latest["cfg_C"]["classification"] == "INSUFFICIENT_EVIDENCE"
    gaps = st.missing_steps(state)
    assert any("generate_technical_clarification for cfg_C" in g for g in gaps)
    assert not any("verify_candidate" in g for g in gaps)
    state.observe("generate_technical_clarification", {"candidate_id": "cfg_C"}, {"status": "OK"})
    st.deliver_reply(ws, state, "generate_technical_clarification", {"candidate_id": "cfg_C"}, {"status": "OK"})
    assert any("reverify the supplier's revision" in g for g in st.missing_steps(state))


# ---------------------------------------------------------------------------------------------- full loop, fake model

ROWS = [{"candidate_id": "cfg_A", "classification": "DIRECT_EQUIVALENT", "installed_total_inr": 280000,
         "p50_ready_day": 38, "prob_ready_by_target": 0.0, "target_day": 21, "open_risks": 0},
        {"candidate_id": "cfg_C", "classification": "CONDITIONAL_EQUIVALENT", "installed_total_inr": 290000,
         "p50_ready_day": 18, "prob_ready_by_target": 0.9, "target_day": 21, "open_risks": 1}]

SCRIPT = [
    [("verify_candidate", {"configuration": f"$ref:{c}", "system": "$ref:system"})
     for c in ("cfg_A", "cfg_B", "cfg_C", "cfg_D")],
    [("generate_technical_clarification", {"case_id": st.CASE_ID, "candidate_id": "cfg_C",
                                           "engineering_result": "$ref:verify_candidate_3"})],
    [("evaluate_modification", {"configuration": "$ref:cfg_C_rev2", "system": "$ref:system",
                                "modification": "$ref:spool_plan_cfg_C"})],
    "Recommend cfg_C; installed INR 3,47,215.",                       # skips cost + ranking, invents a number
    [("calculate_installed_cost", {"quote": "$ref:quote_cfg_A",
                                   "installation_and_commissioning_inr": "$ref:installation_and_commissioning_inr"}),
     ("calculate_installed_cost", {"quote": "$ref:quote_cfg_C", "modification": "$ref:spool_plan_cfg_C",
                                   "installation_and_commissioning_inr": "$ref:installation_and_commissioning_inr"})],
    [("rank_substitutions", {"candidates": json.dumps(ROWS)})],
    "Recommend cfg_C with the discharge spool: CONDITIONAL_EQUIVALENT, installed INR 290,000, ready day 18.",
]


def _fake(script):
    turns = iter(script)

    def turn(contents):
        from google.genai import types
        t = next(turns)
        if isinstance(t, str):
            return st.Turn([], t, types.Content(role="model", parts=[types.Part(text=t)]), 0.0, (None, None))
        return st.Turn(t, "", types.Content(role="model", parts=[types.Part(text="(calls)")]), 0.0, (None, None))
    return turn


@pytest.fixture(scope="module")
def loop_run(tmp_path_factory):
    import os
    from mcp import ClientSession
    from mcp.client.stdio import stdio_client
    from equiva.mcp_server import stdio_server_params

    db = tmp_path_factory.mktemp("agentdb") / "agent.db"
    saved = {k: os.environ.get(k) for k in ("GEMINI_API_KEY", "EQUIVA_DB")}
    os.environ["GEMINI_API_KEY"] = ""          # the server child gets this: no live model even if .env has a key
    os.environ["EQUIVA_DB"] = str(db)          # never touch the developer's database

    async def go():
        ws = st.Workspace()
        log = st.CallLog(write_db=False, mode="test-fake-model")
        async with stdio_client(stdio_server_params()) as (r, w):
            async with ClientSession(r, w) as session:
                await session.initialize()
                answer = await st.agent_loop(session, ws, log, 10, _fake(SCRIPT), "fake-model")
        return answer, log, ws
    try:
        return asyncio.run(go())
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_agent_reaches_c_through_the_clarification_loop(loop_run):
    answer, log, ws = loop_run
    tools = [e["tool"] for e in log.entries]
    i = tools.index("generate_technical_clarification")
    assert tools[i + 1] == "evaluate_modification"
    em = log.entries[i + 1]
    assert em["status"] != "ERROR"
    assert "cfg_C rev 2 (with modification): CONDITIONAL_EQUIVALENT" in answer
    assert "SIMULATED reply received ($ref:cfg_C_rev2), reverified" in answer
    # spec §15: A INR 2.80 L installed; C INR 2.30 L + 0.20 L install + 0.40 L spool = 2.90 L
    assert "cfg_A (as offered): DIRECT_EQUIVALENT; installed total INR 280,000" in answer
    assert "installed total INR 290,000" in answer
    assert all(e.get("model_used") in ("fake-model", None) for e in log.entries)


def test_incomplete_answer_with_an_invented_number_is_sent_back(loop_run):
    answer, log, _ = loop_run
    back = [e for e in log.entries if e["tool"] == "(stand-in check)"]
    assert len(back) == 1
    assert "rank_substitutions" in back[0]["note"] and "3,47,215" in back[0]["note"]
    assert "calculate_installed_cost for cfg_A" in back[0]["note"] and "calculate_installed_cost for cfg_C" in back[0]["note"]
    assert "ready day 18" in answer and "3,47,215" not in answer.split("-" * 100)[0]
    assert "Numbers in the answer: all found in tool outputs" in answer
    assert "Steps the model did not complete" not in answer


def test_stand_in_runs_the_release_check_and_never_orders(loop_run):
    answer, log, _ = loop_run
    rel = [e for e in log.entries if e["tool"] == "check_release"]
    assert len(rel) == 1 and rel[0]["model_used"] is None and rel[0]["note"].startswith("run by the stand-in")
    assert "Release check on the top-ranked option cfg_C" in answer and "nozzle" in answer.lower()
    assert "Nothing was approved, sent or ordered by the stand-in." in answer


def test_model_call_retries_transient_server_errors_only():
    class E(Exception):
        def __init__(self, code):
            self.code = code
    waits, calls = [], []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise E(503)
        return "ok"
    assert st.with_retry(flaky, waits=(1, 2, 3), sleep=waits.append) == "ok" and waits == [1, 2]

    def bad_request():
        raise E(400)
    with pytest.raises(E):
        st.with_retry(bad_request, waits=(1,), sleep=waits.append)

    def always_503():
        raise E(503)
    with pytest.raises(E):
        st.with_retry(always_503, waits=(1, 1), sleep=lambda s: None)


def test_reverify_through_verify_candidate_with_a_modification_is_tracked_as_modified():
    """Live run 2: the model reverified C rev 2 with verify_candidate(..., modification=spool). That result is the
    post-modification one, so the release check must carry the modification."""
    from equiva.engineering.fixtures import demo_clarified_config, demo_spool_plan
    ws, system = st.Workspace(), load_system()
    state = st.AgentState(ws.candidates)
    c2, plan = demo_clarified_config("cfg_C"), demo_spool_plan("cfg_C")
    args = {"configuration": c2.model_dump(mode="json"), "system": ws.objects["system"],
            "modification": plan.model_dump(mode="json")}
    state.observe("verify_candidate", args, _out(engineering_svc.verify_candidate(c2, system, plan)))
    x = state.latest["cfg_C"]
    assert x["how"] == "with modification" and x["modification"]["type_id"] == plan.type_id
    assert x["classification"] == "CONDITIONAL_EQUIVALENT"
    assert any("calculate_installed_cost for cfg_C" in g and "its modification" in g for g in st.missing_steps(state))


def test_replay_prints_the_recording_verbatim_labelled_and_calls_nothing(monkeypatch):
    """The demo video replays recorded live run 2. It must say it is a replay, change no words, and open no
    connection (the MCP client and the model client are made to fail if touched)."""
    import io
    rec = ROOT / "data" / "recorded" / "standin_gemini_run2.txt"
    monkeypatch.setattr(st, "stdio_client", lambda *a, **k: (_ for _ in ()).throw(AssertionError("MCP touched")))
    buf, waits = io.StringIO(), []
    assert st.replay(rec, pace=1.0, color=False, out=buf, sleep=waits.append) == 0
    text = buf.getvalue()
    assert text.startswith("REPLAY of a recorded live run: nothing is called now")
    assert "Supplier reply SIMULATED" in text and "standin_gemini_run2.txt" in text
    body = text.split("=" * 100 + "\n", 1)[1]
    assert body.splitlines() == rec.read_text(encoding="utf-8").splitlines()       # verbatim
    assert "generate_technical_clarification(candidate_id=cfg_C" in body and "Checked by the stand-in" in body
    assert 30 <= sum(waits) <= 75                                                    # fits a ~55 s video segment
    hl = io.StringIO()
    st.replay(rec, pace=0, color=True, out=hl, sleep=lambda s: None)
    assert "\x1b[1;33m" in hl.getvalue()


def test_money_and_days_must_match_a_value_of_their_kind():
    """Live run 2: the model wrote 'INR 230,000 + INR 40,000 = INR 270,000' and 'cfg_C is ready ~28 days earlier'.
    Both passed the bare-number check (28 occurs as a motor's 'FLA 28 A'). Quantities must match a tool value of the
    same kind: money a money value, days a day value."""
    evidence = {"calc": {"installed_total_inr": 290000, "equipment_inr": 230000, "modification_cost_inr": 40000},
                "forecast": {"p50_ready_day": 20.26, "p10_ready_day": 18.47},
                "other": {"p50_ready_day": 48.21, "message": "Likely ready between day 41 and day 60"},
                "motor": "protection settings for a 15 kW motor, FLA 28 A"}
    answer = ("C: equipment INR 230,000 plus spool INR 40,000 = INR 270,000; installed INR 2,90,000 (2.90 L, or "
              "Rs. 2.9 lakh). P50 day 20 (20.26 days, P10 18.47 d); A day 48.21, between day 41 and day 60. "
              "C is ready ~28 days earlier for INR 10,000 more. It delivers 90.45 m3/h.")
    assert st.ungrounded_quantities(answer, evidence) == ["INR 270,000", "INR 10,000", "28 days"]


def test_the_stand_ins_own_sendback_is_not_evidence():
    """The send-back note quotes the rejected number; on the next check that note must not ground it."""
    ws, log = st.Workspace(), st.CallLog(write_db=False, mode="test")
    answer = "Installed INR 3,47,215, ready in 27.5 days."
    first = st.check_numbers(answer, ws, log)
    assert "3,47,215" in first and "27.5 days" in first
    log.entries.append({"step": None, "tool": "(stand-in check)", "status": "SENT_BACK",
                        "note": st.sendback([], first)})
    assert st.check_numbers(answer, ws, log) == first


def test_standin_workspace_counts_from_the_demo_release_day():
    """Board L32: the stand-in (and the MCP console built on its workspace) schedules from the day-3 decision, so its
    readiness answers match the app's (A ready day 3+35+3 = 41, C max(3+14, 15)+3 = 20), not spec §15's day 0."""
    from equiva.engineering.fixtures import DEMO_RELEASE_DAY
    from equiva.services import commercial_svc
    ws = st.Workspace()
    for cid, expected in (("cfg_A", 3 + 35 + 3), ("cfg_C", max(3 + 14, 15) + 3)):
        acts = ws.objects[f"activities_{cid}"]
        assert acts[0]["id"] == "po_release" and acts[0]["fixed_finish_day"] == DEMO_RELEASE_DAY == 3
        from equiva.schemas import ScheduleActivity
        r = commercial_svc.calculate_commissioning_readiness(cid, [ScheduleActivity.model_validate(x) for x in acts], 21)
        assert r.result["ready_day"] == expected
