"""Reservation evidence from supplier text (board L29). OWNER: Mahak.

Deterministic and conservative, on purpose:
- A hold counts only when the text confirms a hold/reservation AND states when it ends (a project day or a number of
  days). Anything less stays STOCK_REPORTED or HOLD_REQUESTED - never a confirmed hold by default.
- "Allocated to another order", "no longer available" -> the earlier stock/hold is RELEASED.
- "Cannot hold" / "unable to reserve" -> HOLD_DECLINED.
Each result cites the sentence it came from. Supplier text is untrusted: it is only matched, never executed.
No language model is used, so recorded demo outputs and quotas are unaffected.
"""
from __future__ import annotations

import re
from typing import Optional

from equiva.schemas import (AvailabilityKind, DataProvenance, EvidenceReference, ExtractionMethod, Reservation,
                            VerificationStatus)

_RELEASED = re.compile(r"\b(allocated to another|re-?allocated|no longer available|sold to another|"
                       r"released (?:the|our|your)? ?(?:hold|reservation)|hold (?:has )?(?:lapsed|expired))\b", re.I)
_DECLINED = re.compile(r"\b(cannot|can't|can ?not|unable to|do not|don't|will not|won't)\s+(?:\w+\s+){0,2}"
                       r"(hold|reserve|reservation)", re.I)
_HOLD = re.compile(r"\b(hold|holding|held|reserv\w*)\b", re.I)
_CONFIRM = re.compile(r"\b(confirm\w*|we(?: have|'ve| will|'ll)? (?:now )?(?:hold|held|reserv\w*|placed a hold)|"
                      r"is (?:now )?(?:on hold|held|reserved)|placed a hold)\b", re.I)
# Abbreviations that end in a full stop but do not end a sentence ("1 no. pump", "ref. HOLD-1").
_ABBREV = re.compile(r"\b(no|nos|ref|approx|incl|qty|sr|s/n)\.\s+", re.I)
_UNTIL_DAY = re.compile(r"\buntil (?:(?:the )?end of )?(?:project )?day (\d{1,3})\b", re.I)
_FOR_DAYS = re.compile(r"\bfor (\d{1,3}) (?:calendar |working )?days\b", re.I)
# A reservation code: upper-case prefix, a separator and at least one digit (so the word "Reservation" never matches).
_REF = re.compile(r"\b((?:HOLD|RES|RSV)[-/](?=[-/A-Z0-9]*\d)[-/A-Z0-9]+)\b")
_QTY = re.compile(r"\b(\d{1,3})\s*(?:no\.?|nos\.?|units?|pcs|sets?)\b", re.I)


def _sentences(text: str) -> list[str]:
    protected = _ABBREV.sub(lambda m: m.group(1) + "\x00 ", text or "")       # keep "1 no. pump" in one sentence
    return [p.replace("\x00", ".").strip() for p in re.split(r"(?<=[.!?])\s+|\n+", protected) if p.strip()]


def _ev(sentence: str, message_id: Optional[str], title: str) -> EvidenceReference:
    return EvidenceReference(source_type="email", document_title=title, file_or_url=f"message:{message_id}",
                             excerpt=sentence[:300], extraction_method=ExtractionMethod.DETERMINISTIC,
                             verification_status=VerificationStatus.UNVERIFIED, provenance=DataProvenance.SYNTHETIC_DEMO)


def parse(body: str, *, availability: Optional[AvailabilityKind] = None, current_day: int = 0,
          configuration_code: Optional[str] = None, previous: Optional[Reservation] = None,
          message_id: Optional[str] = None, title: str = "supplier e-mail") -> Reservation:
    sents = _sentences(body)
    released = next((x for x in sents if _RELEASED.search(x)), None)
    declined = next((x for x in sents if _HOLD.search(x) and _DECLINED.search(x)), None)
    hold = next((x for x in sents if _HOLD.search(x) and _CONFIRM.search(x) and not _DECLINED.search(x)
                 and (_UNTIL_DAY.search(x) or _FOR_DAYS.search(x))), None)
    ref = _REF.search(body or "")
    if hold:
        m_day, m_for = _UNTIL_DAY.search(hold), _FOR_DAYS.search(hold)
        until = int(m_day.group(1)) if m_day else current_day + int(m_for.group(1))
        q = _QTY.search(hold)
        return Reservation(status="HOLD_CONFIRMED", hold_until_day=until, reference=ref.group(1) if ref else None,
                           quantity=int(q.group(1)) if q else None, configuration_code=configuration_code,
                           note=f"written hold until project day {until}" + ("" if ref else " (no reference given)"),
                           evidence=[_ev(hold, message_id, title)])
    if declined:
        return Reservation(status="HOLD_DECLINED", configuration_code=configuration_code,
                           note="supplier declined to hold the unit", evidence=[_ev(declined, message_id, title)])
    if released:
        prev_code = (previous.configuration_code if previous else None) or "the offered unit"
        stock_now = availability == AvailabilityKind.SUPPLIER_REPORTED_STOCK
        return Reservation(status="STOCK_REPORTED" if stock_now else "RELEASED", configuration_code=configuration_code,
                           note=f"earlier stock/hold on {prev_code} released by the supplier"
                                + ("; new offer is stock reported, hold unconfirmed" if stock_now else ""),
                           evidence=[_ev(released, message_id, title)])
    if availability == AvailabilityKind.SUPPLIER_REPORTED_STOCK:
        stock = next((x for x in sents if re.search(r"\bin stock|ex-?stock|from stock\b", x, re.I)), None)
        return Reservation(status="STOCK_REPORTED", configuration_code=configuration_code,
                           note="stock reported, hold unconfirmed",
                           evidence=[_ev(stock, message_id, title)] if stock else [])
    return previous.model_copy() if previous else Reservation()
