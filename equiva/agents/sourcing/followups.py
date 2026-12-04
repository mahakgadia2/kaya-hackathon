"""Simulated project clock, inbox polling, bounded follow-ups and escalation. OWNER: Mahak.

There is NO unattended background scheduler: time advances only when a user (or test) calls advance(), which
is shown in the UI as "Advance simulated clock". Each advance: deliver due supplier replies, then chase overdue
RFQs (at most max_followups reminders), then escalate to a human.
"""
from __future__ import annotations

from sqlmodel import select

from equiva import db
from equiva.agents.sourcing.transport import SimulatedEmailTransport, get_transport
from equiva.schemas import EmailMessage


def _has_reply(s, rfq_id: str) -> bool:
    return s.exec(select(db.Message).where(db.Message.rfq_id == rfq_id, db.Message.direction == "inbound")).first() is not None


def advance(project_id: str, days: int = 1, case_id: str | None = None, reply_window_days: int = 3) -> dict:
    with db.session() as s:
        p = s.get(db.Project, project_id)
        p.sim_day += max(0, days)
        day = p.sim_day
        s.add(p)
        db.audit(s, "sim_clock_advanced", case_id=case_id, days=days, sim_day=day)
        s.commit()
    tr = get_transport()
    delivered = tr.poll(day, case_id=case_id) if isinstance(tr, SimulatedEmailTransport) else tr.poll(day)
    followups, escalations = [], []
    with db.session() as s:
        q = select(db.RFQ).where(db.RFQ.status.in_(["SENT", "WAITING"]))
        if case_id:
            q = q.where(db.RFQ.case_id == case_id)
        for rfq in s.exec(q).all():
            if _has_reply(s, rfq.id) or rfq.deadline_day is None or day <= rfq.deadline_day:
                continue
            if rfq.followups_sent < rfq.max_followups:
                n = rfq.followups_sent + 1
                msg = EmailMessage(id=f"out-{rfq.id}-fu{n}", rfq_id=rfq.id, thread_id=rfq.parent_rfq_id or rfq.id,
                                   direction="outbound", sender="procurement@equiva-demo.invalid",
                                   recipients=rfq.payload.get("to", []),
                                   subject=f"Reminder {n}: {rfq.payload.get('subject', rfq.id)}",
                                   body=(f"Dear Supplier,\n\nWe have not yet received your reply to {rfq.id} "
                                         f"(sent on project day {rfq.payload.get('sent_day')}). Please respond by project "
                                         f"day {day + reply_window_days}.\n\nSIMULATED DEMONSTRATION MESSAGE."),
                                   sim_day=day, idempotency_key=f"{rfq.id}:followup:{n}",
                                   generated_by="TEMPLATE (follow-up policy)")
                followups.append(msg)
                rfq.followups_sent = n
                rfq.deadline_day = day + reply_window_days
                db.audit(s, "rfq_followup_sent", case_id=rfq.case_id, rfq_id=rfq.id, n=n, sim_day=day)
            else:
                rfq.status = "ESCALATED"
                escalations.append(rfq.id)
                s.add(db.Notification(case_id=rfq.case_id, role="PROCUREMENT",
                                      message=f"{rfq.id}: no reply after {rfq.max_followups} follow-ups - "
                                              "human action needed (call the supplier or drop it)."))
                db.audit(s, "rfq_escalated", case_id=rfq.case_id, rfq_id=rfq.id, sim_day=day)
            s.add(rfq)
        s.commit()
    for m in followups:
        tr.send(m)
    return {"sim_day": day, "delivered": delivered, "followups": [m.id for m in followups], "escalated": escalations}
