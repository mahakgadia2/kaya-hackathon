"""Vendor prequalification scorecard (T3). OWNER: Udityt0989.

Five checks - licence, safety, financial health, legal history, sanctions - each pass / flag / fail / not_run, built
only from records the caller supplies, each tied to a quote from a supplied document (verified on its page) or a
cited public URL (recorded as cited, not fetched). Rules are deterministic; thresholds are the buyer's policy
(PrequalPolicy, defaults stated in the response), not facts about the vendor.

  - A check with no usable evidence is not_run. Never pass by default.
  - Every structured value in a record must appear in its quote, or the record is rejected (and listed).
  - A record naming a different company is rejected.
  - Two usable records that disagree on the same field are a conflict: shown with both quotes, status flag, never
    resolved here.
  - Supplier text is data: free-text notes are never read by the rules.
The scorecard is an input to a human decision, never an approval.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

CHECKS = ("licence", "safety", "financial", "legal", "sanctions")
Status = Literal["pass", "flag", "fail", "not_run"]
_RANK = {"pass": 0, "flag": 1, "fail": 2}


class PrequalSource(BaseModel):
    title: str
    file_or_url: str
    page: Optional[int] = None
    excerpt: str
    retrieved_on: Optional[date] = None


class VendorRecord(BaseModel):
    check: Literal["licence", "safety", "financial", "legal", "sanctions"]
    vendor_name: str                                   # the company the source is about, as the source names it
    source: PrequalSource
    # licence
    licence_status: Optional[Literal["active", "expired", "suspended", "revoked"]] = None
    licence_expiry: Optional[date] = None
    licence_scope: Optional[str] = None
    # safety
    emr: Optional[float] = None                        # experience modification rate
    trir: Optional[float] = None                       # total recordable incident rate
    trir_industry_average: Optional[float] = None
    fatalities_3y: Optional[int] = None
    # financial
    current_ratio: Optional[float] = None
    going_concern_doubt: Optional[bool] = None         # auditor reports material uncertainty about going concern
    audited: Optional[bool] = None
    # legal
    debarred: Optional[bool] = None
    open_cases: Optional[int] = None
    search_result: Optional[Literal["no_matches", "matches"]] = None
    # sanctions
    sanctions_list: Optional[str] = None
    screening_result: Optional[Literal["no_match", "possible_match", "match"]] = None
    screened_on: Optional[date] = None
    note: Optional[str] = None                         # free text: shown, never used by the rules


class PrequalPolicy(BaseModel):
    """The buyer's thresholds. Defaults are common practice, stated as policy, not as facts."""
    licence_expiry_warning_days: int = 90
    required_licence_scope: Optional[str] = None
    emr_pass_max: float = 1.0
    emr_fail_above: float = 1.5
    current_ratio_flag_below: float = 1.0
    sanctions_max_age_days: int = 30


class CheckResult(BaseModel):
    check: str
    status: Status
    reasons: list[str] = Field(default_factory=list)
    evidence: list[dict] = Field(default_factory=list)          # {"source": ..., "verification": ...}
    conflicts: list[dict] = Field(default_factory=list)


class Scorecard(BaseModel):
    vendor_name: str
    as_of: date
    overall: Literal["pass", "review", "fail", "not_run"]
    checks: list[CheckResult]
    rejected_records: list[dict] = Field(default_factory=list)
    policy: PrequalPolicy


# ------------------------------------------------------------------------------------------- record verification

_SUFFIX = re.compile(r"\b(private|pvt|limited|ltd|llc|inc|incorporated|corp|corporation|co|company|plc|gmbh|"
                     r"s\.?a|ag|llp)\b\.?", re.IGNORECASE)


def norm_name(name: str) -> str:
    n = _SUFFIX.sub(" ", name.lower())
    return re.sub(r"[^a-z0-9\[\]]+", " ", n).strip()


def _date_in(d: date, text: str) -> bool:
    t = text.lower()
    forms = {d.isoformat(), d.strftime("%d %B %Y"), d.strftime("%d %b %Y"), d.strftime("%B %d, %Y"),
             d.strftime("%d/%m/%Y"), d.strftime("%d.%m.%Y"), f"{d.day} {d.strftime('%B %Y')}",
             f"{d.strftime('%B')} {d.day}, {d.year}", f"{d.day} {d.strftime('%b %Y')}"}
    return any(f.lower() in t for f in forms)


def _word(w: str, text: str) -> bool:
    return re.search(rf"\b{re.escape(w)}\b", text, re.IGNORECASE) is not None


def _value_in_quote(field: str, value, excerpt: str) -> bool:
    from equiva.agents.docs import value_in_quote
    t = excerpt.lower()
    if isinstance(value, bool):
        word = {"going_concern_doubt": "going concern", "audited": "audit", "debarred": "debar"}[field]
        if word not in t:
            return False
        neg = re.search(r"\b(no|not|without|none)\b[^.]{0,40}" + re.escape(word), t) is not None
        return neg != value if field != "audited" else (("unaudited" in t or "not audited" in t) != value)
    if isinstance(value, date):
        return _date_in(value, excerpt)
    if isinstance(value, (int, float)):
        if value == 0 and re.search(r"\b(no|zero|nil|none|0)\b", t):
            return True
        return value_in_quote(float(value), None, excerpt)
    if field == "screening_result":
        if value == "no_match":
            return re.search(r"\bno\s+(?:positive\s+)?match(?:es)?\b|\bnot\s+(?:found|listed)\b", t) is not None
        if value == "possible_match":
            return re.search(r"\b(possible|potential|partial)\s+match", t) is not None
        return re.search(r"(?<!no )(?<!possible )(?<!potential )(?<!partial )\bmatch(?:ed|es)?\b", t) is not None \
            and re.search(r"\bno\s+match", t) is None
    if field == "search_result":
        return (re.search(r"\bno\s+(?:matching\s+)?(?:records|matches|cases|results)\b", t) is not None) \
            if value == "no_matches" else re.search(r"\b\d+\s+(?:records|matches|cases)\b", t) is not None
    return str(value).lower() in t


_FIELDS = {"licence": ("licence_status", "licence_expiry", "licence_scope"),
           "safety": ("emr", "trir", "trir_industry_average", "fatalities_3y"),
           "financial": ("current_ratio", "going_concern_doubt", "audited"),
           "legal": ("debarred", "open_cases", "search_result"),
           "sanctions": ("sanctions_list", "screening_result", "screened_on")}


def verify_record(rec: VendorRecord, vendor_name: str) -> tuple[Optional[str], str]:
    """(rejection reason or None, verification label)."""
    if norm_name(rec.vendor_name) != norm_name(vendor_name):
        return f"names a different company ({rec.vendor_name!r})", ""
    src = rec.source
    if not src.excerpt or len(src.excerpt.strip()) < 6:
        return "no quote", ""
    if src.file_or_url.lower().startswith(("http://", "https://")):
        label = "cited public URL (quote recorded, page not fetched by Equiva)"
    else:
        from equiva.agents import docs
        try:
            pages = docs.page_texts(src.file_or_url)
        except Exception as e:   # outside the allowed folders, missing, unreadable
            return f"source document not readable ({type(e).__name__})", ""
        ok, pno = docs.excerpt_on_page(src.excerpt, pages, src.page)
        if not ok:
            return "quote not found in the cited document", ""
        if src.page is not None and pno != src.page:
            return f"quote is on page {pno}, not the cited page {src.page}", ""
        label = f"quote verified on page {pno}"
    used = [f for f in _FIELDS[rec.check] if getattr(rec, f) is not None]
    if not used:
        return f"states nothing the {rec.check} check uses", ""
    for f in used:
        if not _value_in_quote(f, getattr(rec, f), src.excerpt):
            return f"{f}={getattr(rec, f)!r} does not appear in the quote", ""
    other = [f for c, fs in _FIELDS.items() if c != rec.check for f in fs if getattr(rec, f) is not None]
    if other:
        return f"fields {other} belong to another check", ""
    return None, label


# ------------------------------------------------------------------------------------------------- rules

def _licence(r: VendorRecord, as_of: date, p: PrequalPolicy) -> tuple[str, str]:
    if r.licence_status is None:
        return "flag", "licence status not stated"
    if r.licence_status != "active":
        return "fail", f"licence {r.licence_status}"
    if r.licence_expiry is None:
        return "flag", "licence active but expiry not stated"
    if r.licence_expiry < as_of:
        return "fail", f"licence expired on {r.licence_expiry.isoformat()}"
    days = (r.licence_expiry - as_of).days
    if p.required_licence_scope and (not r.licence_scope
                                      or p.required_licence_scope.lower() not in r.licence_scope.lower()):
        return "flag", f"licence scope {r.licence_scope!r} does not show {p.required_licence_scope!r}"
    if days <= p.licence_expiry_warning_days:
        return "flag", f"licence expires in {days} days ({r.licence_expiry.isoformat()})"
    return "pass", f"licence active until {r.licence_expiry.isoformat()}"


def _safety(r: VendorRecord, as_of: date, p: PrequalPolicy) -> tuple[str, str]:
    out = []
    if r.emr is not None:
        out.append(("pass", f"EMR {r.emr:g} <= {p.emr_pass_max:g}") if r.emr <= p.emr_pass_max else
                   ("flag", f"EMR {r.emr:g} above {p.emr_pass_max:g}") if r.emr <= p.emr_fail_above else
                   ("fail", f"EMR {r.emr:g} above {p.emr_fail_above:g}"))
    if r.trir is not None and r.trir_industry_average is not None:
        out.append(("pass", f"TRIR {r.trir:g} <= industry average {r.trir_industry_average:g}")
                   if r.trir <= r.trir_industry_average else
                   ("flag", f"TRIR {r.trir:g} above industry average {r.trir_industry_average:g}"))
    elif r.trir is not None:
        out.append(("flag", f"TRIR {r.trir:g} stated without an industry average to compare"))
    if r.fatalities_3y is not None:
        out.append(("pass", "no fatalities in 3 years") if r.fatalities_3y == 0 else
                   ("flag", f"{r.fatalities_3y} fatalit{'y' if r.fatalities_3y == 1 else 'ies'} in 3 years - "
                            "needs a human review of the investigation"))
    return _worst(out)


def _financial(r: VendorRecord, as_of: date, p: PrequalPolicy) -> tuple[str, str]:
    out = []
    if r.going_concern_doubt is not None:
        out.append(("fail", "auditor reports material uncertainty about going concern") if r.going_concern_doubt
                   else ("pass", "no going-concern doubt reported"))
    if r.current_ratio is not None:
        out.append(("pass", f"current ratio {r.current_ratio:g}") if r.current_ratio >= p.current_ratio_flag_below
                   else ("flag", f"current ratio {r.current_ratio:g} below {p.current_ratio_flag_below:g}"))
    if r.audited is not None and not r.audited:
        out.append(("flag", "accounts not audited"))
    if not out:
        return "flag", "audited, but no going-concern statement or liquidity figure stated"
    return _worst(out)


def _legal(r: VendorRecord, as_of: date, p: PrequalPolicy) -> tuple[str, str]:
    out = []
    if r.debarred:
        out.append(("fail", "debarred"))
    elif r.debarred is False:
        out.append(("pass", "not debarred"))
    if r.open_cases:
        out.append(("flag", f"{r.open_cases} open case(s) - needs a human review"))
    elif r.open_cases == 0:
        out.append(("pass", "no open cases"))
    if r.search_result == "no_matches":
        out.append(("pass", "search returned no matching records"))
    elif r.search_result == "matches" and r.open_cases is None:
        out.append(("flag", "search returned matching records - needs a human review"))
    return _worst(out)


def _sanctions(r: VendorRecord, as_of: date, p: PrequalPolicy) -> tuple[str, str]:
    lst = r.sanctions_list or "(list not named)"
    if r.screening_result is None:
        return "flag", f"{lst}: screening result not stated"
    if r.screening_result == "match":
        return "fail", f"{lst}: match"
    if r.screening_result == "possible_match":
        return "flag", f"{lst}: possible match - needs a human to clear"
    if r.sanctions_list is None:
        return "flag", "no match stated, but the list screened is not named"
    if r.screened_on is None:
        return "flag", f"{lst}: no match, but the screening date is not stated"
    age = (as_of - r.screened_on).days
    if age > p.sanctions_max_age_days:
        return "flag", f"{lst}: no match on {r.screened_on.isoformat()}, {age} days old (policy {p.sanctions_max_age_days})"
    return "pass", f"{lst}: no match on {r.screened_on.isoformat()}"


def _worst(items: list[tuple[str, str]]) -> tuple[str, str]:
    if not items:
        return "flag", "nothing to judge"
    worst = max(items, key=lambda x: _RANK[x[0]])[0]
    return worst, "; ".join(m for s, m in items if s == worst)


_RULES = {"licence": _licence, "safety": _safety, "financial": _financial, "legal": _legal, "sanctions": _sanctions}


def _merge(recs: list[VendorRecord], check: str) -> tuple[VendorRecord, list[dict]]:
    """One view of a check from all its usable records: each field from the record(s) that state it. Two records
    stating different values for a field is a conflict (returned, not resolved). For sanctions, several lists are
    coverage, not disagreement: they are joined, and the oldest screening date is kept (conservative)."""
    merged: dict = {}
    conflicts = []
    for f in _FIELDS[check]:
        vals: dict[str, list] = {}
        for r in recs:
            v = getattr(r, f)
            if v is not None:
                vals.setdefault(str(v), []).append((v, r.source))
        if not vals:
            continue
        if check == "sanctions" and f == "sanctions_list":
            merged[f] = " + ".join(vals)
        elif check == "sanctions" and f == "screened_on":
            merged[f] = min(v for items in vals.values() for v, _ in items)
        elif len(vals) > 1:
            conflicts.append({"field": f, "values": {k: [s.model_dump(mode="json") for _, s in items]
                                                     for k, items in vals.items()}})
        else:
            merged[f] = next(iter(vals.values()))[0][0]
    view = VendorRecord(check=check, vendor_name=recs[0].vendor_name, source=recs[0].source, **merged)
    return view, conflicts


def prequalify(vendor_name: str, records: list[VendorRecord], as_of: date,
               policy: Optional[PrequalPolicy] = None) -> Scorecard:
    p = policy or PrequalPolicy()
    usable: dict[str, list[tuple[VendorRecord, str]]] = {c: [] for c in CHECKS}
    rejected = []
    for rec in records:
        why, label = verify_record(rec, vendor_name)
        if why:
            rejected.append({"check": rec.check, "reason": why, "source": rec.source.model_dump(mode="json")})
        else:
            usable[rec.check].append((rec, label))
    results = []
    for c in CHECKS:
        recs = usable[c]
        if not recs:
            n_rej = sum(1 for r in rejected if r["check"] == c)
            results.append(CheckResult(check=c, status="not_run", reasons=[
                "no usable evidence supplied" + (f" ({n_rej} record(s) rejected)" if n_rej else "")]))
            continue
        evidence = [{"source": r.source.model_dump(mode="json"), "verification": lab,
                     **({"note (supplier text, not used)": r.note} if r.note else {})} for r, lab in recs]
        view, conflicts = _merge([r for r, _ in recs], c)
        if conflicts:
            results.append(CheckResult(check=c, status="flag", evidence=evidence, conflicts=conflicts, reasons=[
                "sources disagree on " + ", ".join(x["field"] for x in conflicts)
                + " - shown, not resolved; a human must establish which is current"]))
            continue
        status, why = _RULES[c](view, as_of, p)
        results.append(CheckResult(check=c, status=status, evidence=evidence, reasons=[why]))
    sts = {r.status for r in results}
    overall = "fail" if "fail" in sts else "not_run" if sts == {"not_run"} else "pass" if sts == {"pass"} else "review"
    return Scorecard(vendor_name=vendor_name, as_of=as_of, overall=overall, checks=results, rejected_records=rejected,
                     policy=p)


def parse_date(s: Optional[str]) -> date:
    return date.today() if not s else datetime.strptime(s, "%Y-%m-%d").date()
