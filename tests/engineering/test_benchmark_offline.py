"""run_benchmark.py reproduces the published LLM-only baseline without a key, from recorded answers."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import run_benchmark as rb  # noqa: E402
from equiva import config, llm  # noqa: E402
from gen_cases import generate  # noqa: E402


def test_unrecorded_case_without_a_key_is_not_run_rather_than_wrong():
    assert rb.not_run_reason(llm.LLMUnavailable("GEMINI_API_KEY / GEMINI_MODEL not configured")) \
        == "no key here and no recorded answer"
    assert rb.not_run_reason(ValueError("model said something odd")) is None     # still scored


def test_recorded_answer_replays_offline_with_its_measured_latency(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_MODEL", "gemini-3.5-flash")            # the model the answers were recorded on
    calls = json.loads(rb.LLM_CALLS.read_text(encoding="utf-8"))
    case = next(c for c in generate(280, 2026)[:30] if c.id in calls)
    out = rb.run_baseline1(case)
    assert out["cached"] is True and out["model"] == "gemini-3.5-flash"
    assert out["ms"] == pytest.approx(calls[case.id]["latency_ms"])
    assert out["label"] in {"DIRECT_EQUIVALENT", "CONDITIONAL_EQUIVALENT", "INSUFFICIENT_EVIDENCE", "INCOMPATIBLE"}
