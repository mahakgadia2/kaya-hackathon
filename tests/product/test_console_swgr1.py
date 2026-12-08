"""Chat agent, switchgear mode: the fixed SWGR-1 plan runs every call over MCP and answers only from tool outputs.

Expected by hand: B's 80 %-rated 2000 A main carries 1.25 x 1750 = 2187.5 A with one feed out -> does not work;
A works as offered; C needs a top-entry pull section. No model is used.
"""
import asyncio

from equiva.api import console


def test_swgr1_mode_runs_over_mcp_and_answers_from_the_tools():
    events: list[dict] = []
    final = asyncio.run(console.run_agent(events.append, "swgr1"))
    kinds = [e["type"] for e in events]
    assert kinds[0] == "start" and events[0]["model"] is None and "SWGR-1" in events[0]["prompt"]
    assert "connected" in kinds and kinds[-1] == "done"
    calls = [e["tool"] for e in events if e["type"] == "call_end"]
    assert calls == ["screen_substitution"] * 3 + ["prequalify_vendor"] * 3 + ["leadtime_prior"]
    assert not any(e["is_error"] for e in events if e["type"] == "call_end")
    assert "A (" in final and "works as offered" in final
    assert "does not work" in final and f"{1.25 * 1750:g} A" in final            # B: 2187.5 A
    assert "works, but only with a change" in final                              # C: pull section
    assert "protection coordination" in final and "Nothing was approved, sent or ordered." in final
    assert events[-1]["summary"] == final


def test_swgr1_is_listed_as_a_mode():
    assert any(m["id"] == "swgr1" and m["available"] and m["model"] is None for m in console.modes())
