"""scripts/agent_profile.py replay mode: runs the demo through every language agent with no network."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import agent_profile  # noqa: E402
from equiva import config, llm  # noqa: E402


def test_replay_reaches_every_language_agent_without_network(monkeypatch):
    monkeypatch.setattr(llm, "generate_json", llm.generate_json)   # restored after the test
    monkeypatch.setattr(config, "GEMINI_MODEL", "gemini-2.5-flash")
    monkeypatch.setattr(agent_profile, "CALLS", [])
    agent_profile._wrap()
    agent_profile.run_demo()
    calls = agent_profile.CALLS
    assert {c["agent"] for c in calls} >= {"spec_intel", "nameplate", "submittal_review", "sourcing"}
    assert not any(c["outcome"] == "live" for c in calls)            # conftest blanks the key: replay only
    cached = [c for c in calls if c["outcome"] == "cached"]
    assert len(cached) >= 10 and all(c["input_tokens"] and c["output_tokens"] for c in cached)
    text = agent_profile.report("replay", "gemini-2.5-flash", 1, 0.0)
    assert "| spec_intel | extract_requirements | 1 |" in text and "not measured" in text
