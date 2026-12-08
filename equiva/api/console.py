"""MCP console (board L33). OWNER: Mahak.

A web view of Equiva used *over MCP*, for the demo and for judges:

1. Agent run: replays the tool choices of recorded live Gemini run 2 (data/recorded/standin_gemini_run2_calls.json)
   through the Amber stand-in's own agent loop (scripts/amber_standin.py: agent_loop, guardrails, simulated mailbox,
   release check), but every tool call runs again, now, over MCP. The page shows each call's full input and Equiva's
   full ToolResponse, which the terminal replay could not. No model is called: the "model" is the recording.
2. Playground: call any MCP tool with editable inputs; `$ref:<name>` strings resolve to the stand-in's case objects.

Safety: the MCP child process always gets GEMINI_API_KEY="" (FIXTURE mode, no live model) and its own temporary
database (EQUIVA_DB), so nothing here can call a model or change the dashboard's demo data.
"""
from __future__ import annotations

import asyncio
import json
import os
import queue
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from equiva.config import REPO_ROOT

router = APIRouter(prefix="/api/console", tags=["mcp-console"])
RUN2 = REPO_ROOT / "data" / "recorded" / "standin_gemini_run2_calls.json"
CANDIDATES = ("cfg_A", "cfg_B", "cfg_C", "cfg_D")
TARGET_DAY = 21


def _standin():
    """The stand-in lives in scripts/ (Udit's); import it read-only."""
    scripts = str(REPO_ROOT / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import amber_standin
    return amber_standin


def server_params(db_path: Path):
    """stdio parameters for the Equiva MCP server: no model key, a private database."""
    from mcp import StdioServerParameters

    from equiva.mcp_server import stdio_server_params
    p = stdio_server_params()
    env = dict(p.env or {}) | {"GEMINI_API_KEY": "", "EQUIVA_DB": str(db_path)}
    return StdioServerParameters(command=p.command, args=list(p.args), cwd=p.cwd, env=env)


def _temp_db(prefix: str) -> Path:
    return Path(tempfile.mkdtemp(prefix=prefix)) / "console.db"


def _is_error(res) -> bool:
    return bool(getattr(res, "isError", False) or getattr(res, "is_error", False))


# ----------------------------------------------------------------------------------------------- agent run (run 2)

def rank_rows(outputs: list[tuple[str, dict, dict]]) -> list[dict]:
    """rank_substitutions input rebuilt from earlier tool outputs (the recording truncates the model's own JSON)."""
    latest: dict[str, dict] = {}
    cost: dict[str, Any] = {}
    fc: dict[str, dict] = {}
    for tool, args, out in outputs:
        res = out.get("result") if isinstance(out.get("result"), dict) else {}
        cfg = args.get("configuration") if isinstance(args.get("configuration"), dict) else {}
        if tool == "verify_candidate" and res.get("classification"):
            latest[cfg.get("id")] = res
        elif tool == "evaluate_modification" and isinstance(res.get("after"), dict):
            latest[cfg.get("id")] = res["after"]
        elif tool == "calculate_installed_cost" and isinstance(args.get("quote"), dict):
            cost[args["quote"].get("candidate_id")] = res.get("installed_total_inr")
        elif tool == "forecast_readiness":
            fc[args.get("candidate_id")] = res
    rows = []
    for cid in CANDIDATES:
        r = latest.get(cid, {})
        rows.append({"candidate_id": cid, "classification": r.get("classification", "UNKNOWN"),
                     "installed_total_inr": cost.get(cid), "p50_ready_day": fc.get(cid, {}).get("p50_ready_day"),
                     "prob_ready_by_target": fc.get(cid, {}).get("prob_ready_by_target"), "target_day": TARGET_DAY,
                     "open_risks": sum(1 for c in r.get("checks", []) if c.get("mandatory") and c.get("status") != "PASS")})
    return rows


SCENARIOS = ("Low resistance", "Nominal", "High resistance")


def _release_item(reason: str) -> dict:
    """One check_release blocking reason as a short label for people, keeping the tool's own words in `text`."""
    r = reason.strip()
    if r.startswith("unresolved mandatory check") and "): " in r:
        code, _, rest = r.split("): ", 1)[1].partition(" — ")
        label = (rest.split(":", 1)[0] if rest else code).strip()
        return {"kind": "clearance", "label": label or r, "spool": code.startswith("spool:"), "text": r}
    if "approval not recorded" in r:
        name = r.split(" approval not recorded", 1)[0].strip()
        return {"kind": "approval", "label": f"{name[:1].upper()}{name[1:]} approval", "spool": False, "text": r}
    return {"kind": "other", "label": r, "spool": False, "text": r}


def brief(outputs: list[tuple[str, dict, dict]]) -> dict:
    """What Equiva's tools returned in this run, gathered per candidate for the chat's findings card.

    Only values present in tool outputs; anything a tool did not return stays None (rule 1: no fabrication)."""
    cands: dict[str, dict] = {}

    def cand(cid: Optional[str]) -> dict:
        return cands.setdefault(cid or "?", {"candidate_id": cid, "name": None, "revision": None, "classification": None,
                                            "flows": {}, "modification": None, "cost": None, "forecast": None,
                                            "excluded_reason": None, "finding": None, "fails": []})
    top, pareto, release = None, [], None
    for tool, args, out in outputs:
        res = out.get("result") if isinstance(out.get("result"), dict) else {}
        cfg = args.get("configuration") if isinstance(args.get("configuration"), dict) else {}
        if tool in ("verify_candidate", "evaluate_modification") and cfg.get("id"):
            r = res.get("after") if tool == "evaluate_modification" and isinstance(res.get("after"), dict) else res
            if not r.get("classification"):
                continue
            c = cand(cfg["id"])
            c["name"] = " ".join(x for x in (cfg.get("manufacturer"), cfg.get("model")) if x) or c["name"]
            c["revision"] = cfg.get("revision", c["revision"])
            c["classification"] = r["classification"]
            cv = r.get("calculated_values") or {}
            c["flows"] = {s: cv.get(f"q_m3h[{s}]") for s in SCENARIOS if cv.get(f"q_m3h[{s}]") is not None}
            f = (out.get("findings") or [{}])[0]
            c["finding"] = f.get("business_message") or f.get("message")
            c["fails"] = [{"what": ch.get("requirement_key", "").replace("_", " "), "scenario": ch.get("scenario"),
                           "required": ch.get("required"), "observed": ch.get("observed")}
                          for ch in r.get("checks") or [] if ch.get("mandatory") and ch.get("status") == "FAIL"][:4]
            mod = args.get("modification") if isinstance(args.get("modification"), dict) else None
            if tool == "evaluate_modification" and mod:
                c["modification"] = {"type": str(mod.get("type_id", "")).replace("_", " "), "delta_k": mod.get("delta_k")}
        elif tool == "calculate_installed_cost" and isinstance(args.get("quote"), dict):
            c = cand(args["quote"].get("candidate_id"))
            c["cost"] = {k: res.get(k) for k in ("equipment_inr", "modification_inr", "installation_inr",
                                                  "commissioning_inr", "installed_total_inr", "lifecycle_npv_inr")}
            c["cost"]["unknown"] = res.get("unknown_components") or []
            c["cost"]["status"] = out.get("status")
        elif tool == "forecast_readiness" and args.get("candidate_id"):
            cand(args["candidate_id"])["forecast"] = {k: res.get(k) for k in (
                "p10_ready_day", "p50_ready_day", "p90_ready_day", "point_estimate_ready_day", "target_day",
                "prob_ready_by_target")}
        elif tool == "rank_substitutions":
            ranked = res.get("ranked") or []
            top = ranked[0] if ranked else None
            pareto = res.get("pareto_front") or []
            for x in res.get("excluded") or []:
                cand(x.get("candidate_id"))["excluded_reason"] = x.get("reason")
            for x in ranked:
                cand(x.get("candidate_id"))["rank"] = x.get("rank")
        elif tool == "check_release":
            release = {"allowed": res.get("allowed"),
                       "items": [_release_item(r) for r in res.get("blocking_reasons") or []]}
    order = sorted(cands.values(), key=lambda c: (c.get("rank") is None, c.get("rank") or 0, c["candidate_id"] or ""))
    return {"top": top, "pareto_front": pareto, "candidates": order, "release": release,
            "target_day": (top or {}).get("target_day") or TARGET_DAY}


MODES = ("recorded", "scripted", "swgr1", "live")


def live_enabled() -> bool:
    """Live mode lets a real Gemini model choose the tools. Off unless the server was started with
    EQUIVA_CONSOLE_LIVE=1 *and* a model key is configured (project rule: no live model calls without Mahak's OK)."""
    from equiva import config
    return os.environ.get("EQUIVA_CONSOLE_LIVE", "").strip() == "1" and config.llm_available()


def _day(iso: str) -> str:
    from datetime import date
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%b %Y}"


def modes() -> list[dict]:
    from equiva import config
    rec = json.loads(RUN2.read_text(encoding="utf-8"))
    return [
        {"id": "recorded", "label": "Gemini, recorded run 2", "model": rec["model"], "available": True,
         "detail": f"Replays the tool choices {rec['model']} made live on {_day(rec['recorded_on'])}. Every tool runs again "
                   "now, over MCP."},
        {"id": "scripted", "label": "Fixed script", "model": None, "available": True,
         "detail": "No model at all: a fixed plan calls the tools in a set order. Shows the tools alone."},
        {"id": "swgr1", "label": "Switchgear SWGR-1, fixed script", "model": None, "available": True,
         "detail": "No model: a fixed plan screens three substitute switchboards, pre-qualifies each supplier and checks "
                   "the market lead time, over MCP. Synthetic case."},
        {"id": "live", "label": "Gemini, live", "model": config.GEMINI_MODEL or None, "available": live_enabled(),
         "detail": "A real model picks the tools for your own task. Off unless the server is started with "
                   "EQUIVA_CONSOLE_LIVE=1 and a key."},
    ]


async def run_agent(emit: Callable[[dict], None], mode: str = "recorded", prompt: Optional[str] = None,
                    params=None) -> str:
    """Run the stand-in agent over MCP and report every step to the page.

    recorded: run 2's model turns are replayed through the stand-in's own agent loop (guardrails, simulated mailbox,
              release check); every tool call executes again now.
    scripted: the stand-in's fixed plan (no model).
    live:     the stand-in's Gemini loop on the given task; only when live_enabled()."""
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode!r}")
    if mode == "live" and not live_enabled():
        raise PermissionError("Live mode is off on this server.")
    if mode == "swgr1":
        return await run_swgr1(emit, params)
    st = _standin()
    from google.genai import types
    from mcp import ClientSession
    from mcp.client.stdio import stdio_client

    rec = json.loads(RUN2.read_text(encoding="utf-8"))
    turns = iter(rec["turns"])
    answer_turn = next(t for t in rec["turns"] if t.get("answer"))
    ws = st.Workspace()
    log = st.CallLog(write_db=False, mode=f"console-{mode}")
    outputs: list[tuple[str, dict, dict]] = []
    pending: list[dict] = []                 # the model's raw calls of the current turn, waiting to run
    state: dict[str, Any] = {"step": 0, "turn": 0, "log_seen": 0, "turn_steps": [], "answer": None}

    class Proxy:
        """Stands in for the MCP ClientSession: same call, but every call is reported to the page."""

        def __init__(self, session):
            self.session = session

        async def call_tool(self, name: str, args: dict):
            state["step"] += 1
            step = state["step"]
            i = next((k for k, p in enumerate(pending) if p["tool"] == name), None)
            if i is not None:
                meta = pending.pop(i)
            elif mode == "scripted":
                meta = {"by": "script", "raw_args": None}
            else:
                meta = {"by": "stand-in", "raw_args": {"snapshot": "built by the stand-in from the top-ranked "
                                                                   "option's tool outputs (not chosen by the model)"}}
            state["turn_steps"].append(step)
            emit({"type": "call_start", "step": step, "tool": name, "by": meta.get("by", "model"),
                  "raw_args": meta.get("raw_args"), "reconstructed": meta.get("reconstructed"), "args": args})
            t0 = time.perf_counter()
            res = await self.session.call_tool(name, args)
            out = st.payload(res)
            outputs.append((name, args, out))
            emit({"type": "call_end", "step": step, "tool": name, "ms": round((time.perf_counter() - t0) * 1000, 1),
                  "is_error": _is_error(res), "response": out})
            return res

    def relay(contents: list) -> None:
        """What the stand-in sent back to the model since the last turn: tool briefs, mailbox, send-backs."""
        for e in log.entries[state["log_seen"]:]:
            if e.get("tool") == "(stand-in check)":
                emit({"type": "sendback", "text": e.get("note", "")})
        state["log_seen"] = len(log.entries)
        last = contents[-1] if contents else None
        if last is None or getattr(last, "role", None) != "user":
            return
        seen = []
        for part in last.parts or []:
            fr = getattr(part, "function_response", None)
            if fr is not None:
                resp = dict(fr.response or {})
                if resp.get("supplier_reply"):
                    emit({"type": "mailbox", "text": resp["supplier_reply"]})
                seen.append({"tool": fr.name, "brief": resp})
        if seen:
            emit({"type": "model_saw", "steps": state["turn_steps"][-len(seen):], "items": seen})

    def recorded_turn(contents: list):
        relay(contents)
        state["turn"] += 1
        t = next(turns, None) or answer_turn
        tokens = (t.get("tokens_in"), t.get("tokens_out"))
        if t.get("answer"):
            state["answer"] = rec["answer"]
            emit({"type": "model_answer", "turn": state["turn"], "model_ms": t["model_ms"], "tokens": tokens,
                  "repeat": state["turn"] > len(rec["turns"]), "text": rec["answer"]})
            return st.Turn([], rec["answer"], types.Content(role="model", parts=[types.Part(text=rec["answer"])]),
                           t["model_ms"], tokens)
        calls = []
        for c in t["calls"]:
            args = dict(c["args"])
            shown = dict(c["args"])
            for k, v in c["args"].items():
                if v == "$rebuild:rank_rows":
                    rows = rank_rows(outputs)
                    args[k], shown[k] = json.dumps(rows), rows
            pending.append({"tool": c["tool"], "by": "model", "raw_args": shown, "reconstructed": c.get("reconstructed")})
            calls.append((c["tool"], args))
        state["turn_steps"] = []
        emit({"type": "model_turn", "turn": state["turn"], "model_ms": t["model_ms"], "tokens": tokens,
              "note": t.get("note"), "calls": [c["tool"] for c in t["calls"]]})
        return st.Turn(calls, "", types.Content(role="model", parts=[types.Part(text="(tool calls)")]),
                       t["model_ms"], tokens)

    def live_turn_factory(inner):
        def turn(contents: list):
            relay(contents)
            state["turn"] += 1
            t = inner(contents)
            if not t.calls:
                emit({"type": "model_answer", "turn": state["turn"], "model_ms": round(t.ms), "tokens": t.tokens,
                      "repeat": state["answer"] is not None, "text": t.text})
                state["answer"] = t.text
                return t
            for name, raw in t.calls:
                pending.append({"tool": name, "by": "model", "raw_args": raw})
            state["turn_steps"] = []
            emit({"type": "model_turn", "turn": state["turn"], "model_ms": round(t.ms), "tokens": t.tokens,
                  "calls": [c[0] for c in t.calls]})
            return t
        return turn

    from equiva import config
    task = st.PROMPT if mode != "live" else (prompt or "").strip() or st.PROMPT
    model = {"recorded": rec["model"], "scripted": None, "live": config.GEMINI_MODEL}[mode]
    emit({"type": "start", "mode": mode, "prompt": task, "model": model,
          "recorded_on": rec["recorded_on"] if mode == "recorded" else None,
          "source": rec["source"] if mode == "recorded" else None})
    saved_prompt = st.PROMPT
    try:
        st.PROMPT = task                      # agent_loop reads the module's PROMPT; restored below
        async with stdio_client(params or server_params(_temp_db(f"equiva_console_{mode}_"))) as (r, w):
            async with ClientSession(r, w) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                emit({"type": "connected", "transport": "MCP over stdio", "tools": len(tools),
                      "names": [t.name for t in tools]})
                if mode == "scripted":
                    final = await st.scripted(Proxy(session), ws, log)
                elif mode == "recorded":
                    final = await st.agent_loop(Proxy(session), ws, log, 12, recorded_turn, f"{rec['model']} (recorded)")
                else:
                    llm_tools = [t for t in tools if t.name not in st._EXCLUDE_FROM_LLM]
                    final = await st.agent_loop(Proxy(session), ws, log, 12,
                                                live_turn_factory(st.gemini_turns(llm_tools, ws)), config.GEMINI_MODEL)
    finally:
        st.PROMPT = saved_prompt
    relay([])
    emit({"type": "brief", **brief(outputs)})
    if mode == "scripted":
        emit({"type": "done", "summary": final, "footer": None, "calls": state["step"]})
    else:
        ans = state["answer"] or ""
        footer = final.split(ans, 1)[-1].strip("\n") if ans else final
        emit({"type": "done", "footer": footer, "calls": state["step"]})
    return final


SWGR1_TASK = ("Switchboard SWGR-1 for the data centre is late; three substitutes are quoted. Which one will really work in "
              "our system, can we trust the supplier, and what must happen before ordering?")


def swgr1_summary(outputs: list[tuple[str, dict, dict]], quotes: dict) -> str:
    """The answer, built only from the tool outputs (and the labelled synthetic quotes). No model."""
    WORD = {"DIRECT_EQUIVALENT": "works as offered", "CONDITIONAL_EQUIVALENT": "works, but only with a change",
            "INCOMPATIBLE": "does not work", "INSUFFICIENT_EVIDENCE": "cannot be judged yet"}
    PQ = {"pass": "pre-qualified", "review": "needs review", "fail": "fails pre-qualification", "not_run": "not checked"}
    screens = [o for n, _, o in outputs if n == "screen_substitution"]
    pqs = [o for n, _, o in outputs if n == "prequalify_vendor"]
    lt = next((o for n, _, o in outputs if n == "leadtime_prior"), {})
    lines, unknown = [], []
    for key, sc, pq in zip("ABC", screens, pqs):
        r = sc.get("result") or {}
        cfg = r.get("configuration") or {}
        name = f"{str(cfg.get('manufacturer', '')).replace(' [SYNTHETIC]', '')} {cfg.get('model', '')}".strip()
        blocking = [f.get("business_message", "") for f in sc.get("findings", []) if f.get("severity") == "blocking"]
        why = blocking[0].split(": ", 1)[-1] if blocking else "It passes every check Equiva can run."
        why = why if why.endswith(".") else why + "."
        q = quotes.get(key) or {}
        weeks = (f"{round(q['lead_time_days_min'] / 7)}-{round(q['lead_time_days_max'] / 7)} weeks"
                 if q.get("lead_time_days_min") else "no lead time quoted")
        overall = ((pq.get("result") or {}).get("overall"))
        lines.append(f"{key} ({name}): {WORD.get(r.get('verdict'), r.get('verdict'))}. {why} "
                     f"Supplier: {PQ.get(overall, overall)}. Quoted {weeks} (synthetic).")
        for c in (r.get("engineering_result") or {}).get("checks", []):
            if str(c.get("status", "")).endswith("UNKNOWN") and c.get("requirement_key") not in unknown:
                unknown.append(c.get("requirement_key"))
    out = ["Answer from Equiva's tools (no model; every statement below comes from a tool output):", ""] + lines
    if lt.get("findings"):
        out += ["", "Market context: " + lt["findings"][0].get("business_message", "") +
                (f" Source: {lt['evidence'][0].get('file_or_url')}" if lt.get("evidence") else "")]
    if unknown:
        out += ["", "Before anything is ordered, a named engineer must clear what Equiva cannot check: " +
                ", ".join(u.replace("_", " ") for u in unknown) + ". Then the technical, commercial and "
                "procurement approvals. Nothing was approved, sent or ordered."]
    return "\n".join(out)


async def run_swgr1(emit: Callable[[dict], None], params=None) -> str:
    """Switchgear SWGR-1, fixed script over MCP: screen A/B/C, pre-qualify each supplier, market lead time."""
    from mcp import ClientSession
    from mcp.client.stdio import stdio_client
    from equiva.config import REPO_ROOT
    st = _standin()
    d = REPO_ROOT / "data" / "demo" / "swgr1"
    inputs = json.loads((d / "swgr1_handoff_inputs.json").read_text(encoding="utf-8"))
    files = {"A": "SWGR1_A_DEMO-MFR-ALPHA.pdf", "B": "SWGR1_B_DEMO-MFR-BRAVO.pdf", "C": "SWGR1_C_DEMO-MFR-CHARLIE.pdf"}
    plan: list[tuple[str, dict]] = []
    for k, fn in files.items():
        plan.append(("screen_substitution", {"spec_path": str(d / "SWGR1_spec_section_26_24_13.pdf"),
                                             "datasheet_path": str(d / fn),
                                             "project_data_path": str(d / "swgr1_project_data.json")}))
    for k in files:
        sup = inputs["suppliers"][k]
        plan.append(("prequalify_vendor", {"vendor_name": sup["vendor_name"],
                                           "records_path": str(REPO_ROOT / sup["records_path"]), "as_of": "2026-12-08"}))
    plan.append(("leadtime_prior", {"category": "lv_switchgear"}))
    emit({"type": "start", "mode": "swgr1", "prompt": SWGR1_TASK, "model": None, "recorded_on": None, "source": None})
    outputs: list[tuple[str, dict, dict]] = []
    async with stdio_client(params or server_params(_temp_db("equiva_console_swgr1_"))) as (r, w):
        async with ClientSession(r, w) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            emit({"type": "connected", "transport": "MCP over stdio", "tools": len(tools), "names": [t.name for t in tools]})
            for step, (name, args) in enumerate(plan, 1):
                emit({"type": "call_start", "step": step, "tool": name, "by": "script", "raw_args": None,
                      "reconstructed": None, "args": args})
                t0 = time.perf_counter()
                res = await session.call_tool(name, args)
                out = st.payload(res)
                outputs.append((name, args, out))
                emit({"type": "call_end", "step": step, "tool": name, "ms": round((time.perf_counter() - t0) * 1000, 1),
                      "is_error": _is_error(res), "response": out})
    summary = swgr1_summary(outputs, inputs.get("quotes", {}))
    emit({"type": "done", "summary": summary, "footer": None, "calls": len(plan)})
    return summary


async def run2(emit: Callable[[dict], None], params=None) -> str:
    """Recorded run 2 (kept for the tests and the old page)."""
    return await run_agent(emit, "recorded", None, params)


_run_lock = threading.Lock()


def _stream(coro_fn) -> StreamingResponse:
    if not _run_lock.acquire(blocking=False):
        raise HTTPException(409, "A run is already in progress.")
    q: queue.Queue = queue.Queue()

    def worker() -> None:
        try:
            asyncio.run(coro_fn(q.put))
        except Exception as e:  # noqa: BLE001 - reported to the page, never a stack trace
            q.put({"type": "error", "message": f"{type(e).__name__}: {e}"})
        finally:
            q.put({"type": "end"})
            q.put(None)
            _run_lock.release()

    threading.Thread(target=worker, daemon=True, name="console-run").start()

    def gen():
        while (ev := q.get()) is not None:
            yield f"data: {json.dumps(ev, default=str, ensure_ascii=False)}\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.get("/run2/stream")
def run2_stream() -> StreamingResponse:
    """Server-sent events, one JSON object per line: start, connected, model_turn, call_start, call_end, model_saw,
    mailbox, sendback, model_answer, done, error, end."""
    return _stream(run2)


@router.get("/modes")
def list_modes() -> list[dict]:
    return modes()


@router.get("/run/stream")
def run_stream(mode: str = "recorded", prompt: str = "") -> StreamingResponse:
    """Same events as /run2/stream, for any mode. Live mode is refused (403) unless enabled on the server."""
    if mode not in MODES:
        raise HTTPException(400, f"mode must be one of {', '.join(MODES)}")
    if mode == "live" and not live_enabled():
        raise HTTPException(403, "Live mode is off on this server (start it with EQUIVA_CONSOLE_LIVE=1 and a key).")
    if len(prompt) > 2000:
        raise HTTPException(400, "Task is too long (2000 characters max).")
    return _stream(lambda emit: run_agent(emit, mode, prompt))


# ----------------------------------------------------------------------------------------------- playground

class _Worker:
    """One long-lived MCP session on its own thread and event loop, so playground calls are quick."""

    def __init__(self) -> None:
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self.session = None
        self.tools: list = []
        self.error: Optional[str] = None
        self._ready = threading.Event()
        self._lock = threading.Lock()

    def _run(self) -> None:
        from mcp import ClientSession
        from mcp.client.stdio import stdio_client

        async def main() -> None:
            async with stdio_client(server_params(_temp_db("equiva_console_play_"))) as (r, w):
                async with ClientSession(r, w) as s:
                    await s.initialize()
                    self.tools = (await s.list_tools()).tools
                    self.session, self.loop = s, asyncio.get_running_loop()
                    self._ready.set()
                    await asyncio.Event().wait()          # serve until the process exits
        try:
            asyncio.run(main())
        except Exception as e:  # noqa: BLE001
            self.error = f"{type(e).__name__}: {e}"
        finally:
            self.session, self.loop = None, None
            self._ready.set()

    def ensure(self) -> None:
        with self._lock:
            if self.session is None:
                self.error = None
                self._ready.clear()
                threading.Thread(target=self._run, daemon=True, name="console-mcp").start()
                self._ready.wait(90)
                if self.session is None:
                    raise HTTPException(503, f"Could not start the Equiva MCP server: {self.error or 'timed out'}")

    def run(self, fn, timeout: float = 180):
        self.ensure()
        return asyncio.run_coroutine_threadsafe(fn(self.session), self.loop).result(timeout)


_worker = _Worker()
_ws = None
_ws_lock = threading.Lock()

# Tools that read or write a procurement case in the database. The console's database is its own and empty, so
# these return an error envelope here; in the app they run against the demo case.
CASE_TOOLS = {"generate_rfq", "process_supplier_reply", "generate_technical_clarification",
              "generate_substitution_dossier"}


def workspace():
    """The stand-in's case objects (by $ref), plus the supplier's revision 2 of C and its engineering result."""
    global _ws
    with _ws_lock:
        if _ws is None:
            st = _standin()
            from equiva.engineering.fixtures import demo_clarified_config
            ws = st.Workspace()
            ws.objects["cfg_C_rev2"] = demo_clarified_config("cfg_C").model_dump(mode="json")
            ws.objects["technical_status"] = {"cfg_A": "DIRECT_EQUIVALENT", "cfg_B": "INCOMPATIBLE",
                                              "cfg_C": "CONDITIONAL_EQUIVALENT", "cfg_D": "INCOMPATIBLE"}
            _ws = ws
        return _ws


def _describe(name: str, v: Any) -> str:
    if isinstance(v, dict):
        if "manufacturer" in v and "model" in v:
            return f"pump configuration: {v.get('manufacturer')} {v.get('model')} (revision {v.get('revision')})"
        if "unit_price_inr" in v:
            return f"quotation for {v.get('candidate_id')}"
        if "scenarios" in v:
            return f"project system model: {len(v.get('scenarios', []))} operating scenarios, " \
                   f"{len(v.get('requirements', []))} requirements"
        if "type_id" in v and "delta_k" in v:
            return f"modification plan: {v.get('type_id')} for {v.get('candidate_id')} (adds delta K {v.get('delta_k')})"
        return "object: " + ", ".join(list(v)[:5])
    if isinstance(v, list):
        return f"list of {len(v)}" + (f" {name.split('_')[0]}" if v and isinstance(v[0], dict) else "")
    return f"value: {v}"


EXAMPLES: dict[str, dict] = {
    "screen_substitution": {"spec_path": "data/demo/spec_alpha.pdf", "configuration_id": "cfg_C"},
    "extract_requirements": {"document_path": "data/demo/spec_alpha.pdf"},
    "review_submittal": {"requirements": "$ref:requirements",
                         "datasheet_path": "data/demo/datasheets/CHL-HS100-260.pdf", "configuration_id": "cfg_C"},
    "read_nameplate": {"image_path": "data/demo/nameplate_alpha.png", "equipment_tag": "CHWP-001"},
    "digitize_pump_curve": {"image_path": "data/demo/datasheets/CHL-HS100-260_curves.png"},
    "discover_candidates": {"requirements": "$ref:requirements"},
    "verify_operating_envelope": {"configuration": "$ref:cfg_C", "system": "$ref:system"},
    "check_equipment_interfaces": {"configuration": "$ref:cfg_C", "system": "$ref:system"},
    "verify_candidate": {"configuration": "$ref:cfg_C_rev2", "system": "$ref:system",
                         "modification": "$ref:spool_plan_cfg_C"},
    "evaluate_modification": {"configuration": "$ref:cfg_C_rev2", "system": "$ref:system",
                              "modification": "$ref:spool_plan_cfg_C"},
    "screen_speed_or_impeller_change": {"configuration": "$ref:cfg_B", "system": "$ref:system"},
    "list_modification_types": {},
    "discover_vendors": {"configuration_ids": ["cfg_A", "cfg_C"]},
    "generate_technical_clarification": {"case_id": "case_chwp001", "candidate_id": "cfg_C"},
    "process_supplier_reply": {"message_id": "sim_reply_cfg_C"},
    "level_bids": {"quotes": "$ref:quotes", "technical_status": "$ref:technical_status", "current_day": 3},
    "compare_quotations": {"quotes": "$ref:quotes", "technical_status": "$ref:technical_status", "current_day": 3},
    "calculate_installed_cost": {"quote": "$ref:quote_cfg_C", "modification": "$ref:spool_plan_cfg_C",
                                 "installation_and_commissioning_inr": "$ref:installation_and_commissioning_inr"},
    "calculate_commissioning_readiness": {"candidate_id": "cfg_C", "activities": "$ref:activities_cfg_C",
                                          "target_day": TARGET_DAY},
    "forecast_readiness": {"candidate_id": "cfg_C", "activities": "$ref:activities_cfg_C",
                           "quote": "$ref:quote_cfg_C", "target_day": TARGET_DAY},
    "diff_configuration": {"old": "$ref:cfg_C", "new": "$ref:cfg_C_rev2"},
}


def _skeleton(schema: dict) -> dict:
    blank = {"string": "", "integer": 0, "number": 0, "boolean": False, "array": [], "object": {}}
    props = schema.get("properties", {})
    return {k: blank.get(props.get(k, {}).get("type"), None) for k in schema.get("required", [])}


@router.get("/tools")
def tools() -> list[dict]:
    """The tool list as an MCP client sees it (list_tools over stdio), not read from Python."""
    _worker.ensure()
    return [{"name": t.name, "description": (t.description or "").strip(),
             "input_schema": getattr(t, "input_schema", None) or getattr(t, "inputSchema", None) or {},
             "uses_case_db": t.name in CASE_TOOLS} for t in _worker.tools]


@router.get("/refs")
def refs() -> list[dict]:
    ws = workspace()
    return [{"name": k, "about": _describe(k, v)} for k, v in sorted(ws.objects.items())]


@router.get("/examples/{tool}")
def example(tool: str) -> dict:
    if tool in EXAMPLES:
        return {"args": EXAMPLES[tool], "source": "example"}
    schema = next((t["input_schema"] for t in tools() if t["name"] == tool), None)
    if schema is None:
        raise HTTPException(404, f"No MCP tool named {tool!r}.")
    return {"args": _skeleton(schema), "source": "schema"}


class CallBody(BaseModel):
    tool: str
    args: dict = {}


@router.post("/call")
def call(body: CallBody) -> dict:
    st = _standin()
    ws = workspace()
    try:
        resolved = st._decode(ws, body.args)
    except KeyError as e:
        raise HTTPException(400, str(e).strip("\"'")) from None
    t0 = time.perf_counter()
    res = _worker.run(lambda s: s.call_tool(body.tool, resolved))
    ms = round((time.perf_counter() - t0) * 1000, 1)
    out = st.payload(res)
    if isinstance(out.get("result"), (dict, list)):
        with _ws_lock:
            ws.objects[f"{body.tool}_result"] = out["result"]       # reusable as $ref:<tool>_result
    return {"tool": body.tool, "transport": "MCP over stdio", "raw_args": body.args, "args": resolved,
            "ms": ms, "is_error": _is_error(res), "response": out}
