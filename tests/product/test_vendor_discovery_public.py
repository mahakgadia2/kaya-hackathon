"""T4: opt-in public vendor discovery. Real companies only, each with an official URL and a verbatim quote; never a
price, lead time or qualification; the synthetic path is unchanged when the option is off."""
import json
import re

from equiva.config import REPO_ROOT
from equiva.services import product_svc

DATA = json.loads((REPO_ROOT / "data" / "vendors_public.json").read_text(encoding="utf-8"))
FORBIDDEN = re.compile(r"price|inr|usd|lead_time|availability|qualified_status|weeks", re.I)


def test_registry_records_are_cited_and_carry_no_commercial_claims():
    vs = DATA["vendors"]
    assert len(vs) >= 10 and len({v["id"] for v in vs}) == len(vs)
    for v in vs:
        assert v["url"].startswith("https://")
        assert 8 <= len(v["quote"].split()) <= 45
        assert v["equipment_class"] in ("centrifugal_pump", "lv_switchgear")
        assert v["quote_check"] in ("script", "fetch_tool")
        if v["quote_check"] == "script":
            assert re.fullmatch(r"[0-9a-f]{64}", v["page_sha256"]) and v["checked_on"]
        assert not any(FORBIDDEN.search(k) for k in v), v["name"]      # no price / lead-time / availability fields
    assert "not an endorsement or a pre-qualification" in DATA["_note"]


def test_opt_in_off_keeps_the_synthetic_output_unchanged():
    r = product_svc.discover_vendors(["cfg_C"])
    assert "public_vendors" not in r.result
    r2 = product_svc.discover_vendors(["cfg_C"], include_public=False)
    assert r2.result == r.result


def test_opt_in_ranks_by_what_the_quote_says_and_filters_by_class():
    r = product_svc.discover_vendors(["cfg_C"], include_public=True, equipment_class="lv_switchgear")
    pv = r.result["public_vendors"]
    assert pv and all(v["equipment_class"] == "lv_switchgear" for v in pv)
    # ranking is deterministic: more matched terms first, then machine-checked quotes, then name
    keys = [(-len(v["matched_terms"]), v["quote_check"] != "script", v["name"].lower()) for v in pv]
    assert keys == sorted(keys) and [v["rank"] for v in pv] == list(range(1, len(pv) + 1))
    for v in pv:
        assert all(t in v["quote"].lower() for t in v["matched_terms"])        # every matched term is in the quote
        assert v["evidence"]["file_or_url"] == v["url"] and v["evidence"]["excerpt"] == v["quote"]
        assert "not qualified" in v["label"]
    # a data-centre quote outranks a quote that only names the product
    top = pv[0]["matched_terms"]
    assert len(top) >= 2
    both = product_svc.discover_vendors([], include_public=True).result["public_vendors"]
    assert {v["equipment_class"] for v in both} == {"centrifugal_pump", "lv_switchgear"}
    assert product_svc.discover_vendors([], include_public=True).result == product_svc.discover_vendors([], include_public=True).result


def test_public_vendors_api_matches_the_service():
    from fastapi.testclient import TestClient
    from equiva import config, db
    config.GEMINI_API_KEY = ""
    db.set_engine(db.get_engine("sqlite://"))
    from equiva.api.main import app
    c = TestClient(app)
    r = c.get("/api/vendors/public?equipment_class=lv_switchgear")
    assert r.status_code == 200
    assert [v["id"] for v in r.json()] == [v["id"] for v in product_svc.public_vendor_candidates("lv_switchgear")]
