"""E-mail transport abstraction. OWNER: Mahak.

SimulatedEmailTransport (DEFAULT): fictional supplier inbox/outbox. Outbound messages are stored; inbound replies are
replayed from data/demo/supplier_scenarios/*.json when the simulated project clock reaches sent_day + delay_days.
Every simulated message is labelled `simulated=True` and says SIMULATED in its body.

LiveEmailTransport: deliberately disabled unless LIVE_EMAIL_ENABLED=true AND the recipient is allow-listed.
It is not implemented for the hackathon (no real vendor is ever contacted; no real PO is ever sent).
"""
from __future__ import annotations

import hashlib
import json
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from sqlmodel import select

from equiva import config, db
from equiva.schemas import EmailMessage

SCENARIO_DIR = config.DEMO_DIR / "supplier_scenarios"


def content_hash(subject: str, body: str, sender: str) -> str:
    return hashlib.sha256(f"{sender}\n{subject}\n{body}".encode("utf-8")).hexdigest()[:24]


class EmailTransport(ABC):
    @abstractmethod
    def send(self, msg: EmailMessage) -> EmailMessage: ...

    @abstractmethod
    def poll(self, current_day: int) -> list[str]:
        """Deliver due inbound messages; return new inbound message ids."""


class LiveEmailTransport(EmailTransport):
    def send(self, msg: EmailMessage) -> EmailMessage:
        if not config.LIVE_EMAIL_ENABLED:
            raise PermissionError("Live e-mail is disabled (LIVE_EMAIL_ENABLED=false).")
        bad = [r for r in msg.recipients if r not in config.LIVE_EMAIL_ALLOWLIST]
        if bad:
            raise PermissionError(f"Recipients not on the verified allow-list: {bad}")
        raise NotImplementedError("Live sending (Gmail API) is a post-hackathon extension.")

    def poll(self, current_day: int) -> list[str]:
        raise NotImplementedError


def _scenario(vendor_id: str) -> Optional[dict]:
    for f in Path(SCENARIO_DIR).glob("*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("vendor_id") == vendor_id:
            d["_file"] = f"data/demo/supplier_scenarios/{f.name}"
            return d
    return None


class SimulatedEmailTransport(EmailTransport):
    def send(self, msg: EmailMessage) -> EmailMessage:
        with db.session() as s:
            if msg.idempotency_key:
                existing = s.exec(select(db.Message).where(db.Message.direction == "outbound")).all()
                for m in existing:
                    if m.payload.get("idempotency_key") == msg.idempotency_key:
                        return EmailMessage.model_validate(m.payload)   # retry/restart -> no duplicate send
            msg.simulated = True
            s.add(db.Message(id=msg.id, rfq_id=msg.rfq_id, direction="outbound", processed=True,
                             content_hash=content_hash(msg.subject, msg.body, msg.sender),
                             payload=msg.model_dump(mode="json")))
            s.commit()
        return msg

    def _deliver(self, s, rfq: db.RFQ, resp: dict, idx: int, day: int, dup: bool = False) -> Optional[str]:
        mid = f"in-{rfq.id}-{resp['trigger']}-{idx}" + ("-dup" if dup else "")
        if s.get(db.Message, mid):
            return None
        vendor = s.get(db.VendorRow, rfq.vendor_id)
        sender = (vendor.payload.get("contact_email") if vendor else None) or f"{rfq.vendor_id}@demo.invalid"
        subject = resp["subject"].format(rfq_id=rfq.parent_rfq_id or rfq.id)
        body = resp["body"].format(rfq_id=rfq.parent_rfq_id or rfq.id)
        em = EmailMessage(id=mid, rfq_id=rfq.id, thread_id=rfq.parent_rfq_id or rfq.id, direction="inbound",
                          sender=sender, recipients=["procurement@equiva-demo.invalid"], subject=subject, body=body,
                          attachments=[f"data/demo/{a}" for a in resp.get("attachments", [])], sim_day=day,
                          simulated=True, generated_by="SIMULATED_SUPPLIER_SCRIPT")
        s.add(db.Message(id=mid, rfq_id=rfq.id, direction="inbound", processed=False,
                         content_hash=content_hash(subject, body, sender), payload=em.model_dump(mode="json")))
        return mid

    def poll(self, current_day: int, case_id: Optional[str] = None) -> list[str]:
        new: list[str] = []
        with db.session() as s:
            q = select(db.RFQ).where(db.RFQ.status.in_(["SENT", "WAITING"]))
            if case_id:
                q = q.where(db.RFQ.case_id == case_id)
            for rfq in s.exec(q).all():
                sc = _scenario(rfq.vendor_id)
                if not sc:
                    continue
                trigger = "rfq" if rfq.kind in ("rfq", "followup") else rfq.kind
                sent_day = rfq.payload.get("sent_day", 0)
                for idx, resp in enumerate(sc["responses"]):
                    if resp["trigger"] != trigger:
                        continue
                    if current_day >= sent_day + resp.get("delay_days", 0):
                        mid = self._deliver(s, rfq, resp, idx, current_day)
                        if mid:
                            new.append(mid)
                            if resp.get("duplicate"):
                                d = self._deliver(s, rfq, resp, idx, current_day, dup=True)
                                if d:
                                    new.append(d)
            s.commit()
        return new

    def push_event(self, rfq_id: str, trigger: str, current_day: int) -> list[str]:
        """Demo control: deliver a scripted unsolicited supplier message now (e.g. post_approval_change)."""
        with db.session() as s:
            rfq = s.get(db.RFQ, rfq_id)
            sc = _scenario(rfq.vendor_id) if rfq else None
            out = []
            for idx, resp in enumerate((sc or {}).get("responses", [])):
                if resp["trigger"] == trigger:
                    mid = self._deliver(s, rfq, resp, idx, current_day)
                    if mid:
                        out.append(mid)
            s.commit()
            return out


def scenario_expected(vendor_id: str) -> Optional[dict]:
    sc = _scenario(vendor_id)
    return sc.get("expected_extraction") if sc else None


def get_transport() -> EmailTransport:
    return LiveEmailTransport() if config.LIVE_EMAIL_ENABLED else SimulatedEmailTransport()
