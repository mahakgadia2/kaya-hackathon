"""MCP console (board L33): replay of run 2's tool choices over real MCP, and the tool playground.

No model is called: the 'model' is the recorded transcript, and the MCP child runs with a blank key and its own DB."""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from equiva.api import console
from equiva.config import REPO_ROOT


@pytest.fixture(scope="module")
def run2_events():
    events: list[dict] = []
    asyncio.run(console.run2(events.append))
    return events


def _of(events, kind):
    return [e for e in events if e["type"] == kind]


def test_transcript_matches_the_recorded_console_output():
    rec = json.loads(console.RUN2.read_text(encoding="utf-8"))
    tools = [c["tool"] for t in rec["turns"] for c in t.get("calls", [])]
    text = (REPO_ROOT / rec["source"]).read_text(encoding="utf-8")
    logged = [ln.split("] ", 1)[1].split("(", 1)[0] for ln in text.splitlines() if ln[:1] == "[" and ln[3:4] == "]"]
    assert tools == logged[:-1] and logged[-1] == "check_release"   # 14 model calls + the stand-in's release check
    assert rec["answer"].startswith("### Recommended Substitute") and rec["answer"] in text


def test_replay_runs_every_call_over_mcp_in_recorded_order(run2_events):
    ends = _of(run2_events, "call_end")
    assert [e["step"] for e in ends] == list(range(1, 16))
    assert [e["tool"] for e in ends][:4] == ["verify_candidate"] * 4
    assert ends[-1]["tool"] == "check_release"
    assert all(isinstance(e["response"], dict) and e["response"].get("tool_name") == e["tool"] for e in ends)
    assert _of(run2_events, "connected")[0]["tools"] >= 27


def test_each_call_shows_the_agents_raw_input_and_the_resolved_input(run2_events):
    starts = {e["step"]: e for e in _of(run2_events, "call_start")}
    assert starts[7]["raw_args"]["configuration"] == "$ref:cfg_C_rev2"
    assert starts[7]["args"]["configuration"]["revision"] == 2            # resolved to the supplier's revision
    assert starts[15]["by"] == "stand-in"                                 # the model never chose check_release
    rank = starts[14]
    assert rank["reconstructed"] and {r["candidate_id"] for r in rank["raw_args"]["candidates"]} == \
        {"cfg_A", "cfg_B", "cfg_C", "cfg_D"}


def test_supplier_reply_arrives_after_the_clarification_and_is_simulated(run2_events):
    order = [(e["type"], e.get("step")) for e in run2_events if e["type"] in ("call_end", "mailbox")]
    i = order.index(("mailbox", None))
    assert order[i - 1] == ("call_end", 6) and order[i + 1] == ("call_end", 7)
    assert "SIMULATED" in _of(run2_events, "mailbox")[0]["text"]


def test_stand_in_check_runs_live_and_flags_the_models_own_arithmetic(run2_events):
    done = _of(run2_events, "done")[0]
    assert done["calls"] == 15
    assert "Nothing was approved, sent or ordered" in done["footer"]
    # The recorded answer added INR 230,000 + 40,000 itself; today's check must say so (STANDIN_GEMINI.md, L27).
    assert "270,000" in done["footer"]
    assert _of(run2_events, "sendback"), "the answer with unsupported numbers must be sent back"


def test_mcp_child_never_gets_a_model_key_or_the_demo_database(tmp_path):
    p = console.server_params(tmp_path / "c.db")
    assert p.env["GEMINI_API_KEY"] == ""
    assert p.env["EQUIVA_DB"] == str(tmp_path / "c.db")


def test_playground_lists_tools_and_calls_one_with_refs():
    from equiva.api.main import app
    from equiva.mcp_server import TOOLS
    c = TestClient(app)
    tools = c.get("/api/console/tools").json()
    assert {t["name"] for t in tools} == {f.__name__ for f in TOOLS}
    ex = c.get("/api/console/examples/verify_operating_envelope").json()
    assert ex["args"]["configuration"] == "$ref:cfg_C"
    r = c.post("/api/console/call", json={"tool": "verify_operating_envelope", "args": ex["args"]}).json()
    assert r["args"]["configuration"]["id"] == "cfg_C" and r["response"]["tool_name"] == "verify_operating_envelope"
    assert r["response"]["model_used"] is None
    bad = c.post("/api/console/call", json={"tool": "verify_operating_envelope", "args": {"configuration": "$ref:nope"}})
    assert bad.status_code == 400 and "unknown reference" in bad.json()["detail"]


def test_console_page_escapes_server_text():
    js = (REPO_ROOT / "frontend" / "console.js").read_text(encoding="utf-8")
    # every server value goes through esc() or textContent; no raw innerHTML of response text
    assert "const esc = " in js and "textContent = firstFinding" in js
    assert "innerHTML = ev." not in js and "innerHTML = r." not in js


def test_fixed_script_mode_runs_over_mcp_without_a_model():
    events: list[dict] = []
    asyncio.run(console.run_agent(events.append, "scripted"))
    starts = _of(events, "call_start")
    assert starts and all(e["by"] == "script" and e["raw_args"] is None for e in starts)
    assert not _of(events, "model_turn") and not _of(events, "model_answer")
    done = _of(events, "done")[0]
    assert done["calls"] == len(starts) and "cfg_B: INCOMPATIBLE" in done["summary"]


def test_live_mode_is_locked_unless_the_server_opts_in(monkeypatch):
    monkeypatch.delenv("EQUIVA_CONSOLE_LIVE", raising=False)
    assert console.live_enabled() is False
    from equiva.api.main import app
    c = TestClient(app)
    modes = {m["id"]: m for m in c.get("/api/console/modes").json()}
    assert modes["recorded"]["available"] and modes["scripted"]["available"] and not modes["live"]["available"]
    assert c.get("/api/console/run/stream", params={"mode": "live", "prompt": "hi"}).status_code == 403
    assert c.get("/api/console/run/stream", params={"mode": "nope"}).status_code == 400
    with pytest.raises(PermissionError):
        asyncio.run(console.run_agent(lambda e: None, "live", "hi"))


def test_web_app_routes_fall_back_to_its_index_and_never_leave_its_folder():
    from equiva.api.main import app
    c = TestClient(app)
    if not (REPO_ROOT / "frontend" / "app" / "index.html").is_file():
        pytest.skip("web app not built")
    r = c.get("/", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/app/"
    page = c.get("/app/console")
    assert page.status_code == 200 and '<div id="root">' in page.text
    assert "connect-src 'self'" in page.headers["content-security-policy"]
    sneaky = c.get("/app/..%2F..%2Fequiva%2Fconfig.py")
    assert "GEMINI_API_KEY" not in sneaky.text
    assert c.get("/index.html").status_code == 200        # the review dashboard stays where it was


def test_findings_brief_comes_only_from_tool_outputs(run2_events):
    b = _of(run2_events, "brief")[0]
    assert b["top"]["candidate_id"] == "cfg_C"
    c = {x["candidate_id"]: x for x in b["candidates"]}
    assert set(c) == {"cfg_A", "cfg_B", "cfg_C", "cfg_D"}
    # closed form Q = sqrt(H0/(a+K)): B at high resistance = sqrt(45/0.0055) = 90.45 (CLAUDE.md demo table)
    assert round(c["cfg_B"]["flows"]["High resistance"], 2) == 90.45 and c["cfg_B"]["excluded_reason"]
    assert c["cfg_C"]["revision"] == 2 and c["cfg_C"]["modification"]["type"] == "discharge spool"
    # day-3 release fixtures (L32): C P50 23.26, P(by day 21) 0.202
    assert c["cfg_C"]["forecast"]["p50_ready_day"] == 23.26 and c["cfg_C"]["forecast"]["prob_ready_by_target"] == 0.202
    # run 2 never priced installation, so no installed total may appear
    assert c["cfg_C"]["cost"]["installed_total_inr"] is None and c["cfg_C"]["cost"]["modification_inr"] == 40000
    items = b["release"]["items"]
    assert b["release"]["allowed"] is False and len(items) == 12 and all(i["label"] for i in items)
    assert {"Pump nozzle loads", "Pipe stress"} <= {i["label"] for i in items}
    order = [e["type"] for e in run2_events]
    assert order.index("brief") < order.index("done")


def test_release_reasons_become_short_labels():
    assert console._release_item("engineering (technical) approval not recorded for the current configuration")["label"] \
        == "Engineering (technical) approval"
    odd = console._release_item("something new")
    assert odd == {"kind": "other", "label": "something new", "spool": False, "text": "something new"}
