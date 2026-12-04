"""Shared smoke tests: contracts import, DB creates, MCP server registers tools."""
import json
from pathlib import Path

from equiva import db
from equiva.schemas import ProjectSystemModel, PumpConfiguration

ROOT = Path(__file__).resolve().parent.parent


def test_demo_fixtures_validate_against_contract():
    cat = json.loads((ROOT / "data/demo/catalogue.json").read_text())
    for c in cat["configurations"]:
        c = {k: v for k, v in c.items() if not k.startswith("_") and k not in ("datasheet", "distributors")}
        c["curves"] = [dict(cv, configuration_id=c["id"]) for cv in c["curves"]]
        PumpConfiguration.model_validate(c)
    proj = json.loads((ROOT / "data/demo/project_alpha.json").read_text())
    sm = {k: v for k, v in proj["system_model"].items() if not k.startswith("_")}
    assert len(ProjectSystemModel.model_validate(sm).scenarios) == 3


def test_db_in_memory_roundtrip():
    eng = db.get_engine("sqlite://")
    db.set_engine(eng)
    with db.session() as s:
        p = db.Project(name="t")
        s.add(p)
        s.commit()
        assert s.get(db.Project, p.id).name == "t"


def test_mcp_server_registers_all_tools():
    from equiva.mcp_server import TOOLS
    names = {f.__name__ for f in TOOLS}
    assert {"verify_operating_envelope", "evaluate_modification", "level_bids", "forecast_readiness",
            "extract_requirements", "review_submittal", "read_nameplate", "process_supplier_reply"} <= names
