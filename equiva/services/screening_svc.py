"""One-call substitution screening: documents in, verdict out. OWNER: engineering teammate (Udityt0989).

    screen_substitution(spec_path, datasheet_path, curve_table_path?, configuration_id?, project_data_path?,
                        equipment_type?)

Runs, in order, the same specialists the web app runs (so the verdict matches it):
  0. scope gate — centrifugal pumps run the steps below; low-voltage switchgear / switchboards (equipment_type, or a
     spec that names a switchboard, gives a main bus rating and never mentions a pump) run _screen_switchgear;
     anything else is handed to a human, never guessed
  1. extract_requirements (spec -> requirements, scenarios, suction; page-cited)
  2. system model = spec values (cited) + project data for what a spec rarely states (suction pipe ID, ...)
  3. candidate configuration = catalogue entry or the datasheet's own values, + a curve table (CSV) if given,
     + datasheet values from submittal review (which also lists deviations from the spec)
  4. verify_candidate (deterministic physics in every scenario)
  5. if INCOMPATIBLE: screen_speed_or_impeller_change (an estimate to ask the manufacturer about, not evidence)

Language steps (1, 3) use the model when a key is set, recorded/cached outputs when available, else labelled
rule-based FIXTURE extraction. Every step's mode and time is reported. Numbers come only from steps 4-5.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Optional

from equiva.agents import docs
from equiva.engineering import curve_table
from equiva.schemas import (Classification, DataProvenance, EvidenceReference, ExtractionMethod, Finding,
                            OperatingScenario, PerformanceCurve, ProjectSystemModel, PumpConfiguration, Requirement,
                            SuctionConditions, ToolResponse, ToolStatus)
from equiva.services import engineering_svc, product_svc

OUT_OF_SCOPE = "OUT_OF_SCOPE"
_OTHER_EQUIPMENT = ["transformer", "switchgear", "generator", "ups", "chiller", "cooling tower", "air handling",
                    "compressor", "busbar", "cable", "valve", "fan coil", "boiler", "motor control centre"]
_NOT_CENTRIFUGAL = ["positive displacement", "screw pump", "gear pump", "diaphragm pump", "piston pump",
                    "peristaltic"]

_PLAIN = {
    "DIRECT_EQUIVALENT": "works in this system in every operating scenario checked; engineering sign-off is still "
                         "needed for the analyses Equiva does not perform",
    "CONDITIONAL_EQUIVALENT": "can work, but only with the listed modification, evidence or approvals",
    "INSUFFICIENT_EVIDENCE": "cannot be judged yet: critical data is missing (listed below)",
    "INCOMPATIBLE": "does not work in this system as offered",
}


def _scope(spec_path: str, equipment_type: Optional[str]) -> Optional[str]:
    """Reason the request is out of scope, or None. Deterministic keyword rules, stated in the response."""
    if equipment_type:
        t = equipment_type.lower()
        if any(k in t for k in _NOT_CENTRIFUGAL):
            return f"equipment type '{equipment_type}' is not a centrifugal pump"
        if "pump" not in t:
            return f"equipment type '{equipment_type}' is not a pump"
    text = " ".join(t for _, t in docs.page_texts(spec_path)).lower()
    if "pump" not in text:
        hits = [k for k in _OTHER_EQUIPMENT if re.search(rf"\b{re.escape(k)}\b", text)]
        return "the specification never mentions a pump" + (f" (it mentions: {', '.join(hits[:4])})" if hits else "")
    nc = [k for k in _NOT_CENTRIFUGAL if k in text]
    if nc:
        return f"the specification describes a non-centrifugal pump ({nc[0]})"
    return None


class InputProblem(ValueError):
    """An input the caller must fix (missing/unreadable file, unknown id, malformed project data). Reported as an
    ERROR response with the reason, never raised to the caller and never guessed around."""


_PROJECT_KEYS = ("suction", "scenarios", "static_pressure_kpa", "discharge_pipe_id_mm")
_SUCTION_KEYS = tuple(k for k in SuctionConditions.model_fields if k != "evidence")


def _check_document(label: str, path: str) -> None:
    """The file is in an allowed folder, has an allowed type, exists, and (for a PDF) opens."""
    try:
        p = docs.resolve(path)
    except docs.DocumentAccessDenied as e:
        raise InputProblem(f"{label}: {e}") from None
    if not p.is_file():
        raise InputProblem(f"{label}: file not found ({path})")
    if p.suffix.lower() == ".pdf":
        try:
            docs.page_texts(path)
        except Exception as e:   # PyMuPDF raises several types for a damaged or non-PDF file
            raise InputProblem(f"{label}: not a readable PDF ({type(e).__name__})") from None


def _number(label: str, v) -> None:
    if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float))):
        raise InputProblem(f"project data: {label} must be a number, got {v!r}")


def _project_data(path: Optional[str]) -> dict:
    if not path:
        return {}
    try:
        raw = json.loads(docs.resolve(path).read_text(encoding="utf-8-sig"))
    except docs.DocumentAccessDenied as e:
        raise InputProblem(f"project_data_path: {e}") from None
    except FileNotFoundError:
        raise InputProblem(f"project_data_path: file not found ({path})") from None
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise InputProblem(f"project_data_path: not valid JSON ({e})") from None
    if not isinstance(raw, dict):
        raise InputProblem("project data must be a JSON object (see data/screen_your_own/project_data.example.json)")
    raw = raw.get("system_model", raw)       # accepts data/demo/project_alpha.json or a flat file
    if not isinstance(raw, dict):
        raise InputProblem("project data: 'system_model' must be a JSON object")
    unknown = [k for k in raw if not k.startswith("_") and k not in _PROJECT_KEYS]
    if unknown:   # a misplaced key would otherwise be ignored without a word
        hint = " (suction values go under \"suction\")" if set(unknown) & set(_SUCTION_KEYS) else ""
        raise InputProblem(f"project data: unknown key(s) {', '.join(unknown)}{hint}; allowed: "
                           f"{', '.join(_PROJECT_KEYS)}")
    suction = raw.get("suction") or {}
    if not isinstance(suction, dict):
        raise InputProblem("project data: 'suction' must be a JSON object")
    bad = [k for k in suction if not k.startswith("_") and k not in _SUCTION_KEYS]
    if bad:
        raise InputProblem(f"project data: unknown suction key(s) {', '.join(bad)}; allowed: {', '.join(_SUCTION_KEYS)}")
    for k, v in suction.items():
        if not k.startswith("_"):
            _number(f"suction.{k}", v)
    for k in ("static_pressure_kpa", "discharge_pipe_id_mm"):
        _number(k, raw.get(k))
    sc = raw.get("scenarios")
    if sc is not None and not (isinstance(sc, list) and all(isinstance(s, dict) for s in sc)):
        raise InputProblem("project data: 'scenarios' must be a list of objects")
    return raw


def _system(extracted: dict, project: dict, warnings: list[str], project_path: Optional[str]) -> ProjectSystemModel:
    reqs = [Requirement.model_validate(r) for r in extracted["requirements"]]
    scen = [OperatingScenario.model_validate(s) for s in extracted["scenarios"]]
    suction = SuctionConditions.model_validate(extracted["suction"])
    pev = EvidenceReference(source_type="user_input", document_title=Path(project_path or "project data").name,
                            file_or_url=project_path or "(no project data file)",
                            excerpt="project data (fills values the spec does not state)",
                            extraction_method=ExtractionMethod.MANUAL, provenance=DataProvenance.USER_PROVIDED)
    for k, v in (project.get("suction") or {}).items():
        if not hasattr(suction, k) or k == "evidence" or v is None:
            continue
        cur = getattr(suction, k)
        if cur is None:
            setattr(suction, k, v)
        elif isinstance(cur, (int, float)) and abs(float(cur) - float(v)) > 1e-9:
            warnings.append(f"suction {k}: spec says {cur:g}, project data says {v:g} — spec value kept; confirm")
    if project.get("suction"):
        suction.evidence = list(suction.evidence) + [pev]
    if not scen and project.get("scenarios"):
        scen = [OperatingScenario(**{k: v for k, v in s.items() if not k.startswith("_")}, evidence=[pev])
                for s in project["scenarios"]]
        warnings.append("operating scenarios taken from project data (the spec states none)")
    static = next((r for r in reqs if r.key == "static_pressure"), None)
    static_kpa = static.value if static and isinstance(static.value, (int, float)) else project.get("static_pressure_kpa")
    return ProjectSystemModel(scenarios=scen, suction=suction, requirements=reqs, static_pressure_kpa=static_kpa,
                              discharge_pipe_id_mm=project.get("discharge_pipe_id_mm"))


def _base_configuration(configuration_id: Optional[str], datasheet: Optional[str]) -> PumpConfiguration:
    if configuration_id:
        from equiva.agents.catalogue import get_entry, load_catalogue, to_configuration
        try:
            return to_configuration(get_entry(configuration_id))
        except KeyError:
            known = ", ".join(e["id"] for e in load_catalogue())
            raise InputProblem(f"configuration_id '{configuration_id}' is not in the catalogue (known: {known})") \
                from None
    stem = Path(datasheet).stem if datasheet else "candidate"
    cid = "ds_" + re.sub(r"[^A-Za-z0-9]+", "_", stem).strip("_")
    return PumpConfiguration(id=cid, manufacturer="(as stated in the datasheet)", model=stem,
                             configuration_code=stem, provenance=DataProvenance.USER_PROVIDED)


def _apply_datasheet(cfg: PumpConfiguration, sub: dict) -> PumpConfiguration:
    """Same rule as the web app (workflow/orchestrator._apply_submittal): datasheet values override."""
    updates = dict(sub.get("config_updates") or {})
    npshr = updates.pop("_npshr_points", None)
    new = cfg.model_copy(update={k: v for k, v in updates.items() if hasattr(cfg, k) and v is not None})
    if npshr and not any(cv.kind == "npshr" for cv in new.curves):
        new.curves = list(new.curves) + [PerformanceCurve(
            configuration_id=new.id, kind="npshr", q_points=npshr["q"], y_points=npshr["y"],
            q_min_valid=min(npshr["q"]), q_max_valid=max(npshr["q"]), speed_rpm=new.speed_rpm,
            impeller_mm=new.impeller_mm, frequency_hz=new.frequency_hz,
            evidence=[EvidenceReference.model_validate(npshr["evidence"])])]
    return new


def _step(steps: list, tool: str, r: ToolResponse, mode: Optional[str] = None) -> None:
    steps.append({"tool": tool, "status": r.status.value, "mode": mode, "ms": r.execution_time_ms,
                  "model_used": r.model_used})


def screen_substitution(spec_path: str, datasheet_path: Optional[str] = None, curve_table_path: Optional[str] = None,
                        configuration_id: Optional[str] = None, project_data_path: Optional[str] = None,
                        equipment_type: Optional[str] = None) -> ToolResponse:
    """Documents in, verdict out, in one call. spec_path: specification PDF. datasheet_path: supplier datasheet
    PDF(s), ';'-separated. curve_table_path: CSV of the pump's curves (see data/screen_your_own/README.md).
    configuration_id: a catalogue entry instead of building the pump from the datasheet. project_data_path:
    JSON with what specs rarely state (suction pipe ID, discharge pipe ID, fluid density...).
    result = {"verdict", "plain_summary", "steps", "system_model", "configuration", "engineering_result",
              "submittal", "speed_or_impeller", "warnings"}"""
    t0 = time.perf_counter()
    steps: list[dict] = []
    warnings: list[str] = []

    def done(status: ToolStatus, result: dict, findings: list[Finding], **kw) -> ToolResponse:
        return ToolResponse(tool_name="screen_substitution", status=status, result=result, findings=findings,
                            requires_human_review=True,
                            execution_time_ms=round((time.perf_counter() - t0) * 1000, 2), **kw)

    def refuse(msg: str) -> ToolResponse:
        return done(ToolStatus.ERROR, {"verdict": None, "plain_summary": msg, "steps": steps},
                    [Finding(severity="blocking", message=msg, business_message=msg)], errors=[msg],
                    missing_information=[f"corrected input: {msg}"])

    try:   # inputs first: a bad file is reported plainly, before any specialist runs
        _check_document("spec_path", spec_path)
        for ds in [d.strip() for d in (datasheet_path or "").split(";") if d.strip()]:
            _check_document("datasheet_path", ds)
        if _is_switchgear(spec_path, equipment_type):
            return _screen_switchgear(spec_path, datasheet_path, project_data_path, equipment_type, steps, warnings,
                                      done, refuse)
        project = _project_data(project_data_path)
    except InputProblem as e:
        return refuse(str(e))

    reason = _scope(spec_path, equipment_type)
    if reason:
        msg = (f"Out of scope: {reason}. Equiva verifies centrifugal pumps and low-voltage switchgear only; this "
               "request needs a human engineer or a specialist for that equipment type. Nothing was screened.")
        return done(ToolStatus.NEEDS_HUMAN, {"verdict": OUT_OF_SCOPE, "plain_summary": msg, "steps": []},
                    [Finding(severity="blocking", message=msg, business_message=msg)],
                    missing_information=["a human engineer or a specialist for this equipment type"])

    ext = product_svc.extract_requirements(spec_path)
    _step(steps, "extract_requirements", ext, (ext.result or {}).get("extraction_mode"))
    if ext.status == ToolStatus.ERROR:
        return done(ToolStatus.ERROR, {"verdict": None, "steps": steps}, [], errors=ext.errors)
    try:
        system = _system(ext.result, project, warnings, project_data_path)
        cfg = _base_configuration(configuration_id, datasheet_path)
    except InputProblem as e:
        return refuse(str(e))
    except (TypeError, ValueError) as e:   # e.g. a project-data scenario missing a field
        return refuse(f"project data could not be applied: {type(e).__name__}: {e}")
    if curve_table_path:
        try:
            curves, w = curve_table.load(curve_table_path, cfg.id)
        except UnicodeDecodeError:
            return refuse("Curve table not usable: not a UTF-8 text CSV")
        except (curve_table.CurveTableError, PermissionError, OSError) as e:
            return refuse(f"Curve table not usable: {e}")
        kinds = {c.kind for c in curves}
        replaced = sorted(kinds & {c.kind for c in cfg.curves})
        if replaced:
            warnings.append(f"curve table replaces the catalogue's {', '.join(replaced)} curve(s)")
        cfg = cfg.model_copy(update={"curves": [c for c in cfg.curves if c.kind not in kinds] + curves})
        warnings += w
        steps.append({"tool": "curve_table.load", "status": "OK", "mode": "DETERMINISTIC", "ms": None,
                      "model_used": None})
    sub_result = None
    if datasheet_path:
        sub = product_svc.review_submittal(system.requirements, datasheet_path, configuration_id=cfg.id)
        _step(steps, "review_submittal", sub, (sub.result or {}).get("extraction_mode"))
        sub_result = sub.result
        if sub.status != ToolStatus.ERROR and sub_result:
            cfg = _apply_datasheet(cfg, sub_result)

    ver = engineering_svc.verify_candidate(cfg, system)
    _step(steps, "verify_candidate", ver, "DETERMINISTIC")
    er = ver.result or {}
    verdict = getattr(er.get("classification"), "value", er.get("classification"))
    aff, aff_msg = None, None
    if verdict == Classification.INCOMPATIBLE.value:
        a = engineering_svc.screen_speed_or_impeller_change(cfg, system)
        _step(steps, "screen_speed_or_impeller_change", a, "DETERMINISTIC")
        aff = a.result
        aff_msg = a.findings[0].business_message if a.findings else None

    label = f"{cfg.manufacturer} {cfg.model}".strip()
    flows = {op["scenario"]: op.get("q_m3h") for op in er.get("operating_points", [])}
    parts = [f"{label}: {verdict} — {_PLAIN.get(verdict, 'see findings')}."]
    if flows:
        parts.append("Operating flow by scenario: " + "; ".join(
            f"{k} {'no valid operating point' if v is None else f'{v:.2f} m3/h'}" for k, v in flows.items()) + ".")
    fails = [f"{c['requirement_key']}{' [' + c['scenario'] + ']' if c.get('scenario') else ''}"
             for c in er.get("checks", []) if c["status"] == "FAIL" and c["mandatory"]]
    unknown = [f"{c['requirement_key']}{' [' + c['scenario'] + ']' if c.get('scenario') else ''}"
               for c in er.get("checks", []) if c["status"] == "UNKNOWN" and c["mandatory"]
               and c["category"] != "unsupported"]
    if fails:
        parts.append("Fails: " + ", ".join(fails) + ".")
    if unknown:
        parts.append("Cannot be checked yet: " + ", ".join(unknown) + ".")
        need = [m for m in dict.fromkeys(ver.missing_information) if m][:4]
        if need:
            parts.append("Needed: " + "; ".join(need) + ".")
    if sub_result and sub_result.get("undeclared_deviations"):
        parts.append(f"{len(sub_result['undeclared_deviations'])} deviation(s) from the spec were not declared by "
                     "the supplier.")
    if aff and aff.get("clarification_questions"):
        parts.append("Estimate (not evidence): " + aff["clarification_questions"][0])
    elif aff_msg:
        parts.append("Speed/impeller change: " + aff_msg)
    parts.append(engineering_svc.SCREENING_NOTE)
    modes = {s["mode"] for s in steps if s["tool"] in ("extract_requirements", "review_submittal")}
    findings = [Finding(severity="info" if verdict == "DIRECT_EQUIVALENT" else "warning",
                        message=f"Verdict: {verdict}", business_message=" ".join(parts))] + list(ver.findings)
    return done(
        ToolStatus.OK if verdict == "DIRECT_EQUIVALENT" else ToolStatus.NEEDS_HUMAN,
        {"verdict": verdict, "plain_summary": " ".join(parts), "steps": steps,
         "system_model": system.model_dump(mode="json"), "configuration": cfg.model_dump(mode="json"),
         "engineering_result": er, "submittal": sub_result, "speed_or_impeller": aff, "warnings": warnings},
        findings, candidate_id=cfg.id, configuration_revision=cfg.revision,
        calculated_values=ver.calculated_values, evidence=ver.evidence, confidence_score=ver.confidence_score,
        assumptions=list(ver.assumptions) + [f"Language steps ran in mode(s): {', '.join(sorted(m for m in modes if m))}"
                                             if modes else "No language steps were needed"],
        missing_information=list(ver.missing_information),
        model_used=next((s["model_used"] for s in steps if s["model_used"]), None))


# ----------------------------------------------------------------------------- low-voltage switchgear (T1)

_SWGR_WORDS = ("switchgear", "switchboard")
_NOT_LV = ("medium voltage", "medium-voltage", "high voltage", "high-voltage", "mv ", "hv ")


def _is_switchgear(spec_path: str, equipment_type: Optional[str]) -> bool:
    if equipment_type:
        return any(w in equipment_type.lower() for w in _SWGR_WORDS)
    from equiva.engineering.equipment.switchgear_reader import looks_like_switchgear
    return looks_like_switchgear(spec_path)


def _screen_switchgear(spec_path: str, datasheet_path: Optional[str], project_data_path: Optional[str],
                       equipment_type: Optional[str], steps: list, warnings: list[str], done, refuse) -> ToolResponse:
    """Spec + one datasheet + project data (single-line sources, operating states, room) -> verdict. The reader is
    rule-based (no model); the numbers come from engineering/equipment/switchgear.py."""
    from equiva.engineering.equipment.switchgear_reader import (MODE, ProjectDataError, build_system,
                                                                read_datasheet)
    t = (equipment_type or "").lower() + " "
    if any(k in t for k in _NOT_LV):
        msg = (f"Out of scope: equipment type '{equipment_type}' is not low-voltage switchgear. Equiva screens "
               "switchgear up to 600 V only; this needs a specialist engineer. Nothing was screened.")
        return done(ToolStatus.NEEDS_HUMAN, {"verdict": OUT_OF_SCOPE, "plain_summary": msg, "steps": []},
                    [Finding(severity="blocking", message=msg, business_message=msg)],
                    missing_information=["a specialist engineer for this equipment type"])
    sheets = [d.strip() for d in (datasheet_path or "").split(";") if d.strip()]
    if len(sheets) != 1:
        return refuse("switchgear screening needs exactly one supplier datasheet PDF (datasheet_path); "
                      f"got {len(sheets)}")
    t0 = time.perf_counter()
    try:
        system, w = build_system(spec_path, project_data_path)
    except ProjectDataError as e:
        return refuse(str(e))
    warnings += w
    steps.append({"tool": "switchgear_reader.read_spec+project_data", "status": "OK", "mode": MODE,
                  "ms": round((time.perf_counter() - t0) * 1000, 2), "model_used": None})
    if system.nominal_voltage_v is not None and system.nominal_voltage_v > 600:
        msg = (f"Out of scope: the specification states {system.nominal_voltage_v:g} V, above the 600 V class "
               "Equiva screens. Nothing was screened.")
        return done(ToolStatus.NEEDS_HUMAN, {"verdict": OUT_OF_SCOPE, "plain_summary": msg, "steps": steps},
                    [Finding(severity="blocking", message=msg, business_message=msg)],
                    missing_information=["a specialist engineer for medium-voltage switchgear"])
    t0 = time.perf_counter()
    cfg, w = read_datasheet(sheets[0])
    warnings += w
    steps.append({"tool": "switchgear_reader.read_datasheet", "status": "OK", "mode": MODE,
                  "ms": round((time.perf_counter() - t0) * 1000, 2), "model_used": None})
    ver = engineering_svc.verify_switchgear(cfg, system)
    _step(steps, "verify_switchgear", ver, "DETERMINISTIC")
    er = ver.result or {}
    verdict = getattr(er.get("classification"), "value", er.get("classification"))
    from equiva.engineering.equipment import get_class
    implemented = get_class("lv_switchgear").implemented_repairs()
    repairs = sorted({c["resolvable_by_modification"] for c in er.get("checks", [])
                      if c["status"] == "FAIL" and c["resolvable_by_modification"] in implemented})
    after = None
    if repairs:
        rep = engineering_svc.verify_switchgear(cfg, system, repair_id=repairs[0])
        _step(steps, f"verify_switchgear[{repairs[0]}]", rep, "DETERMINISTIC")
        after = {"repair_id": repairs[0], "engineering_result": rep.result,
                 "verdict": getattr((rep.result or {}).get("classification"), "value",
                                    (rep.result or {}).get("classification"))}
    label = f"{cfg.manufacturer} {cfg.model}".strip()
    if after and verdict == Classification.CONDITIONAL_EQUIVALENT.value and after["verdict"] in (
            Classification.INCOMPATIBLE.value, Classification.INSUFFICIENT_EVIDENCE.value):
        # the repair is the only route to CONDITIONAL; if the repaired line-up fails (or cannot be checked), so
        # does the candidate
        warnings.append(f"as offered: CONDITIONAL_EQUIVALENT only through {after['repair_id']}; with it: "
                        f"{after['verdict']} - the verdict is the repaired one")
        verdict = after["verdict"]
        er = after["engineering_result"] or er

    def where(c: dict) -> str:
        return c["requirement_key"] + (f" [{c['scenario']}]" if c.get("scenario") else "")

    parts = [f"{label}: {verdict} — {_PLAIN.get(verdict, 'see findings')}."]
    faults = {k.split("[", 1)[1].rstrip("]"): v for k, v in er.get("calculated_values", {}).items()
              if k.startswith("available_fault_ka[")}
    if faults:
        parts.append("Available fault current by operating state: "
                     + "; ".join(f"{k} {v:.2f} kA" for k, v in faults.items()) + ".")
    fails = [c for c in er.get("checks", []) if c["status"] == "FAIL" and c["mandatory"]]
    if fails:
        parts.append("Fails: " + "; ".join(f"{where(c)}: {c['message']}" for c in fails) + ".")
    unknown = [where(c) for c in er.get("checks", []) if c["status"] == "UNKNOWN" and c["mandatory"]
               and c["category"] != "unsupported"]
    if unknown:
        parts.append("Cannot be checked yet: " + ", ".join(unknown) + ".")
    if after:
        parts.append(f"With {after['repair_id']}: {after['verdict']}.")
    parts.append("Protection coordination, arc flash, X/R asymmetry, seismic anchorage and heat dissipation are "
                 "not computed and need a named engineer.")
    parts.append(engineering_svc.SCREENING_NOTE)
    findings = [Finding(severity="info" if verdict == "DIRECT_EQUIVALENT" else "warning",
                        message=f"Verdict: {verdict}", business_message=" ".join(parts))] + list(ver.findings)
    return done(
        ToolStatus.OK if verdict == "DIRECT_EQUIVALENT" else ToolStatus.NEEDS_HUMAN,
        {"verdict": verdict, "equipment_class": "lv_switchgear", "plain_summary": " ".join(parts), "steps": steps,
         "system_model": system.model_dump(mode="json"), "configuration": cfg.model_dump(mode="json"),
         "engineering_result": er, "repair": after, "warnings": warnings},
        findings, candidate_id=cfg.id, configuration_revision=cfg.revision,
        calculated_values=ver.calculated_values, evidence=ver.evidence, confidence_score=ver.confidence_score,
        assumptions=list(ver.assumptions) + [f"Documents read in mode {MODE} (regular expressions, quotes verified "
                                             "against the page; no model)"],
        missing_information=list(ver.missing_information), model_used=None)
