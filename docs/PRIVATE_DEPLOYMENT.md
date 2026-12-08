# Private deployment with a local model (T5): status Partial

**What is built.**
- `EQUIVA_LLM_PROVIDER=ollama` (with `OLLAMA_HOST` and `OLLAMA_MODEL`) routes every language step (spec and
  datasheet extraction, reply parsing, wording) to a local [Ollama](https://ollama.com) server instead of Gemini.
- Same contract as Gemini:
  - the request carries the same untrusted-data system prompt and a JSON schema (Ollama `format`), at temperature 0;
  - the reply is validated against that schema;
  - outputs are cached under `ollama:<model>` keys, which never share Gemini's recorded outputs;
  - calls are logged with tokens and latency;
  - a server that is down or a reply that breaks the schema raises `LLMUnavailable`, and the step falls back to its
    labelled manual or fixture path.
- `compose.offline.yml` runs Equiva next to an Ollama container on 127.0.0.1 only.
- Engineering, commercial and governance numbers never come from a model, so they are identical with either provider.

**What is not measured.**
- The build machine has neither Ollama nor Docker. No local model has been run through Equiva.
- There is no local-versus-Gemini comparison on the T2 cases, and no accuracy, latency or memory figure for a local
  model. None is claimed.
- `compose.offline.yml` has not been built or started here.
- Tests (`tests/engineering/test_ollama_provider.py`) check the request, schema validation, caching and failure
  handling against a faked HTTP reply.

**To measure it.**
1. Start the stack and pull a model:
   ```
   docker compose -f compose.offline.yml up -d
   docker compose -f compose.offline.yml exec ollama ollama pull qwen2.5:7b
   ```
2. Run the blind pump cases against the local model:
   ```
   EQUIVA_LLM_PROVIDER=ollama OLLAMA_MODEL=qwen2.5:7b python scripts/run_blind_t2.py --only pumps --no-baseline --out docs/BLIND_T2_LOCAL.json
   ```
3. Score that file with the published key, exactly as for the Gemini run.

**Small things to know.**
- `/api/health` still reports the Gemini model name in `model`. It is Mahak's file and is left unchanged; the logs
  carry the real provider and model.
- Nameplate photo reading needs a vision-capable local model.
