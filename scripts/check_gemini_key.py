r"""Check that your own Gemini key works with Equiva: one tiny live call, nothing cached, the key never printed.

    .venv\Scripts\python scripts\check_gemini_key.py

Reads GEMINI_API_KEY and GEMINI_MODEL from the environment or .env (see README §2, "Use your own Gemini key").
Uses one request of your free-tier quota and writes nothing to .llm_cache/."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import BaseModel  # noqa: E402

from equiva import config, llm  # noqa: E402


class _Echo(BaseModel):
    flow_m3h: float
    unit: str


def _redact(text: str) -> str:
    return text.replace(config.GEMINI_API_KEY, "<key>") if config.GEMINI_API_KEY else text


def main() -> int:
    if not config.GEMINI_API_KEY:
        print("No GEMINI_API_KEY found (environment or .env). Equiva will run in FIXTURE mode.")
        return 1
    if not config.GEMINI_MODEL:
        print("GEMINI_API_KEY is set but GEMINI_MODEL is not. Set it, e.g. GEMINI_MODEL=gemini-3.5-flash.")
        return 1
    print(f"Key: set ({len(config.GEMINI_API_KEY)} characters, not shown). Model: {config.GEMINI_MODEL}")
    cache_on = config.LLM_CACHE_ON
    config.LLM_CACHE_ON = False                  # neither replay nor write .llm_cache/ for this check
    try:
        out, meta = llm.generate_json("<untrusted>2.1 Design flow: 100 m3/h (mandatory).</untrusted>\n"
                                      "Extract the design flow and its unit as written.", _Echo,
                                      agent="check_gemini_key", tool="check_gemini_key", use_cache=False)
    except llm.LLMUnavailable as e:
        print("Live call FAILED:", _redact(str(e))[:500])
        print("If the model is not found, list the models your key can use:\n"
              r'  .venv\Scripts\python -c "from google import genai; '
              "[print(m.name) for m in genai.Client().models.list()]\"   (needs GEMINI_API_KEY in the environment)")
        return 2
    print(f"Live call OK: {out.flow_m3h} {out.unit} in {meta.latency_ms / 1000:.1f} s, "
          f"{meta.input_tokens} input / {meta.output_tokens} output tokens.")
    print("Cache:", "on (demo inputs replay recorded outputs; set EQUIVA_LLM_CACHE=off to call the model every time)"
          if cache_on else "off (every language step calls the model)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
