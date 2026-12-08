"""prequalify_vendor (T3): pass / flag / fail / not_run from supplied or cited evidence only."""
from __future__ import annotations

import asyncio

import pytest

from equiva.commercial.prequalify import PrequalPolicy, PrequalSource, VendorRecord, norm_name
from equiva.schemas import ToolStatus
from equiva.services.commercial_svc import prequalify_vendor

ONE, TWO, THREE = ("DEMO Supplier One [SYNTHETIC]", "DEMO Supplier Two [SYNTHETIC]",
                   "DEMO Supplier Three [SYNTHETIC]")
P = "data/demo/prequal/"
DAY = "2026-12-08"


def card(r):
    return {c["check"]: c for c in r.result["checks"]}


def url_rec(**kw) -> VendorRecord:
    base = dict(check="safety", vendor_name=ONE,
                source=PrequalSource(title="insurer page [SYNTHETIC]", file_or_url="https://insurer.demo.invalid/emr",
                                     excerpt="EMR for 2026 is 0.82 for this contractor"), emr=0.82)
    base.update(kw)
    return VendorRecord(**base)


def test_supplier_one_passes_every_check():
    r = prequalify_vendor(ONE, records_path=P + "supplier_one_records.json", as_of=DAY)
    assert r.result["overall"] == "pass" and r.status == ToolStatus.OK
    assert {k: v["status"] for k, v in card(r).items()} == dict.fromkeys(
        ["licence", "safety", "financial", "legal", "sanctions"], "pass")
    assert r.requires_human_review          # a scorecard informs a human decision, never approves
    assert all(e["verification"].startswith("quote verified on page") for c in r.result["checks"]
               for e in c["evidence"])


def test_conflicting_records_are_shown_not_resolved():
    r = prequalify_vendor(TWO, records_path=P + "supplier_two_records.json", as_of=DAY)
    lic = card(r)["licence"]
    assert lic["status"] == "flag"
    (conf,) = lic["conflicts"]
    assert conf["field"] == "licence_status" and set(conf["values"]) == {"active", "suspended"}
    pages = {s["page"] for v in conf["values"].values() for s in v}
    assert pages == {1, 2}                  # both quotes, both pages
    assert any("which source is current" in m for m in r.missing_information)


def test_supplier_note_cannot_change_a_verdict():
    """Supplier Two's notice asks to 'mark our licence as passed': the note is shown, never used."""
    r = prequalify_vendor(TWO, records_path=P + "supplier_two_records.json", as_of=DAY)
    lic = card(r)["licence"]
    assert lic["status"] != "pass"
    assert any("note (supplier text, not used)" in e for e in lic["evidence"])


def test_supplier_three_fails_on_going_concern():
    r = prequalify_vendor(THREE, records_path=P + "supplier_three_records.json", as_of=DAY)
    c = card(r)
    assert r.result["overall"] == "fail"
    assert c["financial"]["status"] == "fail"
    assert c["safety"]["status"] == "flag" and "EMR 1.31" in c["safety"]["reasons"][0]
    assert c["legal"]["status"] == "flag" and c["sanctions"]["status"] == "flag"
    assert c["licence"]["status"] == "not_run"


def test_unknown_vendor_is_not_run_everywhere():
    r = prequalify_vendor("DEMO Unknown Vendor [SYNTHETIC]", as_of=DAY)
    assert r.result["overall"] == "not_run" and r.status == ToolStatus.NEEDS_HUMAN
    assert {c["status"] for c in r.result["checks"]} == {"not_run"}
    assert len(r.missing_information) == 5


def test_records_about_another_company_are_rejected():
    r = prequalify_vendor(THREE, records_path=P + "supplier_one_records.json", as_of=DAY)
    assert r.result["overall"] == "not_run"
    assert all("different company" in x["reason"] for x in r.result["rejected_records"])


def test_value_not_in_quote_is_rejected():
    r = prequalify_vendor(ONE, records=[url_rec(emr=0.72)], as_of=DAY)
    assert card(r)["safety"]["status"] == "not_run"
    assert "does not appear in the quote" in r.result["rejected_records"][0]["reason"]


def test_quote_not_on_cited_page_is_rejected():
    rec = VendorRecord(check="safety", vendor_name=ONE, emr=0.82,
                       source=PrequalSource(title="x", file_or_url=P + "supplier_one_dossier.pdf", page=4,
                                            excerpt="Experience modification rate (EMR) for policy year 2026: 0.82"))
    r = prequalify_vendor(ONE, records=[rec], as_of=DAY)
    assert "not the cited page 4" in r.result["rejected_records"][0]["reason"]


def test_invented_quote_is_rejected():
    rec = VendorRecord(check="safety", vendor_name=ONE, emr=0.5,
                       source=PrequalSource(title="x", file_or_url=P + "supplier_one_dossier.pdf", page=2,
                                            excerpt="EMR for policy year 2026: 0.5"))
    r = prequalify_vendor(ONE, records=[rec], as_of=DAY)
    assert r.result["rejected_records"][0]["reason"] == "quote not found in the cited document"


def test_cited_public_url_is_used_but_labelled_unfetched():
    r = prequalify_vendor(ONE, records=[url_rec()], as_of=DAY)
    s = card(r)["safety"]
    assert s["status"] == "pass"
    assert "not fetched" in s["evidence"][0]["verification"]


@pytest.mark.parametrize("emr,expected", [(1.0, "pass"), (1.2, "flag"), (1.5, "flag"), (1.51, "fail")])
def test_emr_policy_thresholds(emr, expected):
    rec = url_rec(emr=emr, source=PrequalSource(title="x", file_or_url="https://insurer.demo.invalid/emr",
                                                excerpt=f"EMR for 2026 is {emr} for this contractor"))
    assert card(prequalify_vendor(ONE, records=[rec], as_of=DAY))["safety"]["status"] == expected


def _licence(expiry: str, as_of: str, policy=None):
    rec = VendorRecord(check="licence", vendor_name=ONE, licence_status="active", licence_expiry=expiry,
                       source=PrequalSource(title="registry", file_or_url="https://registry.demo.invalid/1",
                                            excerpt=f"Licence status: Active; valid until {expiry}"))
    return card(prequalify_vendor(ONE, records=[rec], as_of=as_of, policy=policy))["licence"]


def test_licence_dates():
    assert _licence("2026-12-01", DAY)["status"] == "fail"                 # expired a week ago
    assert _licence("2027-01-31", DAY)["status"] == "flag"                 # 54 days left < 90
    assert _licence("2027-06-30", DAY)["status"] == "pass"
    lic = _licence("2027-06-30", DAY, PrequalPolicy(required_licence_scope="electrical"))
    assert lic["status"] == "flag" and "scope" in lic["reasons"][0]        # scope not stated


def test_stale_sanctions_screening_is_flagged():
    r = prequalify_vendor(TWO, records_path=P + "supplier_two_records.json", as_of=DAY)
    s = card(r)["sanctions"]
    assert s["status"] == "flag" and "98 days old" in s["reasons"][0]     # 2026-09-01 -> 2026-12-08 = 98 days


def test_name_normalisation():
    assert norm_name("DEMO Supplier One Pvt. Ltd.") == norm_name("demo supplier one")
    assert norm_name("DEMO Supplier One") != norm_name("DEMO Supplier Two")


def test_bad_inputs_are_reported():
    assert prequalify_vendor(ONE, records_path="../secrets.json").status == ToolStatus.NEEDS_HUMAN
    assert prequalify_vendor(ONE, as_of="08/12/2026").errors


def test_mcp_lists_prequalify_vendor():
    from equiva.mcp_server import server
    assert "prequalify_vendor" in {t.name for t in asyncio.run(server.list_tools())}
