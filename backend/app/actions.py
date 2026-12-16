"""Every action a user can take in Glasshouse. Each endpoint applies the same rule as the prototype, on the server,
with role checks, and records the notices the prototype sends. Grouped in Swagger by user type."""
import hashlib
import os
import secrets
from datetime import date, datetime, timedelta
from typing import Optional

import httpx
from dateutil.relativedelta import relativedelta
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import models as M
from .db import get_db
from .security import hash_secret
from .state import CAIRO, today

BUFFER = 14      # days after a planned date before the owner is told (write-up A1)
CODE_DAYS = 30   # access codes last one month
OPTS = [("Work started on this milestone", 10), ("About a quarter done", 25), ("About half done", 50),
        ("About three quarters done", 75), ("Milestone complete, ready for the Chief Engineer", 100)]

router = APIRouter()


def now():
    return datetime.now(CAIRO).replace(tzinfo=None, microsecond=0)


# ---------- helpers ----------
def notify(db, owner_id, unit_id, k, p=None, kind=None):
    t = now()
    while db.get(M.Notification, (owner_id, t, (kind or k)[:30])):
        t += timedelta(seconds=1)
    db.add(M.Notification(owner_id=owner_id, sent_at=t, kind=(kind or k)[:30], unit_id=unit_id, text=k, params=p or {}, channels="app"))


def staff_note(db, to, k, p=None):
    if to:
        db.add(M.StaffNote(to=to, text=k, params=p or {}, sent_on=today()))


def ms_name(db, unit: M.Unit, seq):
    m = db.get(M.StandardMilestone, (unit.type_id, seq))
    return m.name if m else f"Milestone {seq + 1}"


def unit_ms(db, unit_id):
    return db.scalars(select(M.UnitMilestone).where(M.UnitMilestone.unit_id == unit_id).order_by(M.UnitMilestone.seq)).all()


def cur_index(ms):
    return next((m.seq for m in ms if m.status != "done"), len(ms) - 1)


def pct_of(db, unit):
    w = {m.seq: m.weight_pct for m in db.scalars(select(M.StandardMilestone).where(M.StandardMilestone.type_id == unit.type_id))}
    return sum(w.get(m.seq, 0) for m in unit_ms(db, unit.unit_id) if m.status == "done")


def get_or_404(db, model, key, what):
    x = db.get(model, key)
    if not x:
        raise HTTPException(404, f"{what} not found.")
    return x


def new_code():
    return f"{secrets.randbelow(900000) + 100000}"


def send_email(db, to, subject, html, secret=None):
    """Real email through Brevo. Demo addresses (@example.com) are logged but never sent."""
    status = "skipped (example.com demo address)" if (not to or to.endswith("@example.com")) else "sent"
    if status == "sent":
        key, sender = os.environ.get("BREVO_API_KEY"), os.environ.get("BREVO_SENDER")
        if not key or not sender:
            status = "not sent (email not configured)"
        else:
            try:
                r = httpx.post("https://api.brevo.com/v3/smtp/email", timeout=15, headers={"api-key": key},
                               json={"sender": {"name": "Glasshouse – Kandil Properties", "email": sender}, "to": [{"email": to}],
                                     "subject": subject, "htmlContent": html})
                status = "sent" if r.status_code < 300 else f"failed ({r.status_code})"
            except Exception as e:  # never break the user's action because email failed
                status = f"failed ({type(e).__name__})"
    logged = html.replace(secret, "••••" + secret[-2:]) if secret else html  # never store access codes in clear
    db.add(M.Outbox(channel="email", to_addr=to, subject=subject, body=logged, status=status, sent_at=now()))
    return status


def send_sms(db, to, text, secret=None):
    text = text.replace(secret, "••••" + secret[-2:]) if secret else text
    db.add(M.Outbox(channel="sms", to_addr=to, subject=None, body=text, status="simulated (SMS costs money)", sent_at=now()))


def access_code_message(db, o: M.Owner, unit: M.Unit | None, code: str, again=False):
    contract = db.scalar(select(M.Contract.contract_no).where(M.Contract.unit_id == unit.unit_id)) if unit else None
    site = os.environ.get("APP_URL", "")
    html = (f"<p>Dear {o.name},</p><p>{'Here is your new access code' if again else 'Welcome to Glasshouse, where you follow your home being built'}"
            f" with Kandil Properties.</p><p>Owner ID: <b>{o.owner_id}</b><br>Access code: <b style='font-size:20px'>{code}</b>"
            f"{f'<br>Unit: {unit.unit_id}' if unit else ''}{f'<br>Contract: {contract}' if contract else ''}</p>"
            f"<p>Open Glasshouse{f' at <a href={site}>{site}</a>' if site else ''}, press <b>Sign up</b> under the login, choose "
            f"<b>New property owner</b> and enter your owner ID and this code. The code works once and expires in one month.</p>"
            f"<p>Kandil Properties</p>")
    st = send_email(db, o.email, "Your Glasshouse access code" + (" (new)" if again else ""), html, secret=code)
    send_sms(db, o.mobile, f"Glasshouse: owner ID {o.owner_id}, access code {code}. Valid 1 month.", secret=code)
    return st


# ---------- automatic jobs (run daily by cron and whenever a user opens the app) ----------
def planned_end(db, unit, seq):
    m = db.get(M.UnitMilestone, (unit.unit_id, unit.type_id, seq))
    return m.planned_date if m else None


def recompute_plan(db, unit: M.Unit):
    sm = db.scalars(select(M.StandardMilestone).where(M.StandardMilestone.type_id == unit.type_id).order_by(M.StandardMilestone.seq)).all()
    c = 0
    for m in unit_ms(db, unit.unit_id):
        months = next((s.months for s in sm if s.seq == m.seq), 1)
        m.planned_start = unit.start_date + relativedelta(months=c); c += months
        m.planned_date = unit.start_date + relativedelta(months=c)
    unit.delivery_date = unit.start_date + relativedelta(months=c)


def auto_jobs(db: Session, force=False):
    t = today()
    last = db.get(M.Setting, "auto_jobs_ran")
    if last and last.value == str(t) and not force:
        return
    _auto_codes(db, t)
    _auto_delays(db, t)
    _auto_installment_notices(db, t)
    if last:
        last.value = str(t)
    else:
        db.add(M.Setting(key="auto_jobs_ran", value=str(t)))
    db.commit()


def _auto_codes(db, t):
    for o in db.scalars(select(M.Owner).where(M.Owner.active == False, M.Owner.code_sent_on != None)):  # noqa: E712
        if (t - o.code_sent_on).days <= CODE_DAYS:
            continue
        code = new_code(); o.access_code_hash = hash_secret(code); o.code_sent_on = t
        u = db.scalar(select(M.Unit).where(M.Unit.owner_id == o.owner_id))
        access_code_message(db, o, u, code, again=True)
        notify(db, o.owner_id, u.unit_id if u else None, "Your access code expired, so Glasshouse sent you a new one by email and SMS. The old code no longer works.")


def _auto_delays(db, t):
    for u in db.scalars(select(M.Unit)):
        ms = unit_ms(db, u.unit_id)
        if not ms or all(m.status == "done" for m in ms):
            continue
        i = cur_index(ms); m = ms[i]
        if not m.planned_date or m.status == "review":
            continue
        over = (t - m.planned_date).days
        if over <= 0:
            continue
        d = db.scalars(select(M.Delay).where(M.Delay.unit_id == u.unit_id, M.Delay.seq == i).order_by(M.Delay.detected_on.desc())).first()
        name = ms_name(db, u, i)
        if not d:
            d = M.Delay(unit_id=u.unit_id, type_id=u.type_id, seq=i, detected_on=t, days_late=over)
            db.add(d)
            staff_note(db, "mgmt", "Delay detected on {v}: milestone {n}, {s}, {d} days late. The owner will be told automatically after the {b}-day buffer unless it is finished first.",
                       {"v": u.unit_id, "n": i + 1, "s": name, "d": over, "b": BUFFER})
            staff_note(db, u.engineer_no, "Delay detected on {v}: milestone {n}, {s}, {d} days late. Choose the reason in Delays.",
                       {"v": u.unit_id, "n": i + 1, "s": name, "d": over})
        d.days_late = over
        if over > BUFFER and u.owner_id and not d.owner_notified_on:
            d.owner_notified_on = t
            if d.reason:
                notify(db, u.owner_id, u.unit_id, "Milestone {n}, {s}, of unit {v} passed its planned date {d} days ago and is not finished yet. Reason: {r}. New expected date for this milestone: {e}.",
                       {"n": i + 1, "s": name, "v": u.unit_id, "d": over, "r": d.reason, "e": "@d:" + str(d.detected_on + timedelta(days=d.extra_days or 0))})
            else:
                notify(db, u.owner_id, u.unit_id, "Milestone {n}, {s}, of unit {v} passed its planned date {d} days ago and is not finished yet. The site team is confirming the reason. You will be told within 48 hours.",
                       {"n": i + 1, "s": name, "v": u.unit_id, "d": over})
            staff_note(db, "mgmt", "The owner of {v} was told about the delay on milestone {n}, {s}, now {d} days late.",
                       {"v": u.unit_id, "n": i + 1, "s": name, "d": over})
        db.flush()


def _auto_installment_notices(db, t):
    company = (db.get(M.Setting, "company").value if db.get(M.Setting, "company") else {})
    for i in db.scalars(select(M.Installment).where(M.Installment.status == "due")):
        d = (i.due_date - t).days
        sent = list(i.notices_sent or [])
        c = db.get(M.Contract, i.contract_no)
        plan = db.get(M.PaymentPlan, c.plan_id) if c else None
        of = plan.max_installments if plan else None
        if 5 < d <= 30 and "30" not in sent:
            sent.append("30")
            notify(db, c.owner_id, c.unit_id, "In one month: installment {n} of {of} for unit {v} is due on {d}. Amount: {a}.",
                   {"n": i.seq, "of": of, "v": c.unit_id, "d": "@d:" + str(i.due_date), "a": int(i.amount)}, kind=f"inst30:{i.contract_no}:{i.seq}")
        if 0 <= d <= 5 and "5" not in sent:
            sent.append("5")
            if i.method == "cheque":
                notify(db, c.owner_id, c.unit_id, "In {x} days: cheque {c} ({b}) for unit {v} will be presented on {d}. Amount: {a}. Please make sure the funds are in your account.",
                       {"x": d, "c": i.cheque_no, "b": i.bank, "v": c.unit_id, "d": "@d:" + str(i.due_date), "a": int(i.amount)}, kind=f"inst5:{i.contract_no}:{i.seq}")
            else:
                notify(db, c.owner_id, c.unit_id, "In {x} days: installment {n} for unit {v} is due on {d}. Amount: {a}. Transfer to {h}, {bk}, account {ac}, IBAN {ib}.",
                       {"x": d, "n": i.seq, "v": c.unit_id, "d": "@d:" + str(i.due_date), "a": int(i.amount), "h": company.get("holder"),
                        "bk": company.get("bank"), "ac": company.get("account"), "ib": company.get("iban")}, kind=f"inst5:{i.contract_no}:{i.seq}")
        i.notices_sent = sent


# ======================================================================================
# Endpoints. `user` comes from main.require(...); imported lazily to avoid a cycle.
# ======================================================================================
def _req(*roles):
    from .main import require
    return require(*roles)


OWNER, SALES, ENG, CHIEF, FIN, MGMT = "owner", "sales", "engineer", "chief", "finance", "mgmt"
STAFF = (SALES, ENG, CHIEF, FIN, MGMT)


def split_ticket(tid):
    owner, opened = tid.split("|", 1)
    return owner, datetime.fromisoformat(opened)


def load_request(db, tid, u):
    o, op = split_ticket(tid)
    r = get_or_404(db, M.Request, (o, op), "Request")
    if u.role == OWNER and r.owner_id != u.id:
        raise HTTPException(403, "This request belongs to another owner.")
    return r


def add_message(db, r: M.Request, sender, text, internal=False, to_role=None):
    t = now()
    while db.get(M.Message, (r.owner_id, r.opened_at, t)):
        t += timedelta(seconds=1)
    db.add(M.Message(owner_id=r.owner_id, opened_at=r.opened_at, sent_at=t, sender_no=sender, text=text, internal=internal, to_role=to_role))


# ---------- Owner ----------
class TicketIn(BaseModel):
    unit: str = Field(..., examples=["KH-V07"])
    type: str = Field(..., examples=["question"], description="question | complaint | change")
    subject: str = Field(..., examples=["When does plastering finish?"])
    text: str = Field(..., examples=["I would like to know when the first floor will be plastered."])


@router.post("/owner/requests", tags=["Owner"], summary="Contact company: send a question, complaint or change request")
def owner_new_request(b: TicketIn, u=Depends(_req(OWNER)), db: Session = Depends(get_db)):
    unit = get_or_404(db, M.Unit, b.unit, "Unit")
    if unit.owner_id != u.id:
        raise HTTPException(403, "You can only write about your own units.")
    if b.type not in ("question", "complaint", "change") or not b.subject.strip() or not b.text.strip():
        raise HTTPException(400, "Choose the type and write a subject and a message.")
    r = M.Request(owner_id=u.id, opened_at=now(), unit_id=unit.unit_id, type=b.type, subject=b.subject.strip(), status="open")
    db.add(r); db.flush()
    add_message(db, r, u.id, b.text.strip())
    if b.type == "change":
        db.add(M.ChangeRequest(owner_id=u.id, opened_at=r.opened_at, title=b.subject.strip(), decision="pending", owner_answer="na"))
        staff_note(db, MGMT, "New change request on {v}: {t}.", {"v": unit.unit_id, "t": b.subject.strip()})
    staff_note(db, SALES, "New message from {n}: {s}.", {"n": u.name, "s": b.subject.strip()})
    db.commit()
    from .state import ticket_id
    return {"id": ticket_id(r)}


class ReplyIn(BaseModel):
    text: str = Field(..., examples=["Thank you, that answers my question."])


@router.post("/requests/{tid}/reply", tags=["Owner", "Sales"], summary="Reply in a request (owner or customer service)")
def request_reply(tid: str, b: ReplyIn, u=Depends(_req(OWNER, SALES)), db: Session = Depends(get_db)):
    r = load_request(db, tid, u)
    if not b.text.strip():
        raise HTTPException(400, "Write a message.")
    if r.status == "closed":
        raise HTTPException(400, "This request is closed.")
    add_message(db, r, u.id, b.text.strip())
    if u.role == OWNER:
        r.status = "open"
        staff_note(db, SALES, "New message from {n}: {s}.", {"n": u.name, "s": r.subject})
    else:
        r.status = "replied"
        if not r.first_reply_at:
            r.first_reply_at = now()
        notify(db, r.owner_id, r.unit_id, "Customer service replied: {s}.", {"s": r.subject})
    db.commit()
    return {"status": r.status}


@router.post("/requests/{tid}/close", tags=["Owner"], summary="Close a request (ONLY the owner can close it)")
def request_close(tid: str, u=Depends(_req(OWNER)), db: Session = Depends(get_db)):
    r = load_request(db, tid, u)
    r.status, r.closed_at = "closed", now()
    staff_note(db, SALES, "{n} closed the request: {s}.", {"n": u.name, "s": r.subject})
    db.commit()
    return {"status": "closed"}


class AnswerIn(BaseModel):
    answer: str = Field(..., examples=["approved"], description="approved | rejected")


@router.post("/change-requests/{tid}/owner-answer", tags=["Owner"], summary="Owner accepts or declines the extra cost of an approved change")
def change_owner_answer(tid: str, b: AnswerIn, u=Depends(_req(OWNER)), db: Session = Depends(get_db)):
    tid = tid.removeprefix("x:")
    r = load_request(db, tid, u)
    cr = get_or_404(db, M.ChangeRequest, (r.owner_id, r.opened_at), "Change request")
    if cr.owner_answer != "pending" or b.answer not in ("approved", "rejected"):
        raise HTTPException(400, "There is no extra cost waiting for your answer.")
    cr.owner_answer, cr.answered_on = b.answer, today()
    unit = db.get(M.Unit, r.unit_id)
    p = {"d": b.answer, "v": r.unit_id, "t": cr.title}
    staff_note(db, MGMT, "Owner {d} the extra cost on {v}: {t}.", p)
    staff_note(db, SALES, "Owner {d} the extra cost on {v}: {t}.", p)
    if b.answer == "approved":
        staff_note(db, CHIEF, "Approved change on {v}: {t}. Add it to the site plan.", {"v": r.unit_id, "t": cr.title})
        staff_note(db, unit.engineer_no, "Approved change on {v}: {t}. Add it to the site plan.", {"v": r.unit_id, "t": cr.title})
    db.commit()
    return {"owner_answer": cr.owner_answer}


class SurveyIn(BaseModel):
    unit: str = Field(..., examples=["KH-V07"])
    milestone: int = Field(..., examples=[4], description="0-based milestone number")
    score: int = Field(..., ge=1, le=5, examples=[5])
    comment: str = ""


@router.post("/owner/surveys", tags=["Owner"], summary="Rate a confirmed milestone (1–5 stars)")
def owner_survey(b: SurveyIn, u=Depends(_req(OWNER)), db: Session = Depends(get_db)):
    unit = get_or_404(db, M.Unit, b.unit, "Unit")
    if unit.owner_id != u.id:
        raise HTTPException(403, "You can only rate your own units.")
    nxt = (db.scalar(select(func.max(M.Survey.survey_id))) or 0) + 1
    db.add(M.Survey(survey_id=nxt, answered_at=now(), unit_id=unit.unit_id, type_id=unit.type_id, seq=b.milestone, owner_id=u.id,
                    score=b.score, comment=b.comment))
    s = db.get(M.Setting, "survey_due")
    if s:
        s.value = [x for x in s.value if not (x["owner"] == u.id and x["unit"] == b.unit and x["seq"] == b.milestone)]
    staff_note(db, SALES, "New rating from {n}: {r} stars for {s} ({v}).", {"n": u.name, "r": b.score, "s": ms_name(db, unit, b.milestone), "v": b.unit})
    db.commit()
    return {"status": "thank you"}


@router.post("/notifications/read", tags=["Owner"], summary="Mark my notifications as read")
def notes_read(u=Depends(_req(OWNER, *STAFF)), db: Session = Depends(get_db)):
    if u.role == OWNER:
        for n in db.scalars(select(M.Notification).where(M.Notification.owner_id == u.id, M.Notification.read == False)):  # noqa: E712
            n.read = True
        db.commit()
    return {"status": "ok"}


class AddUnitIn(BaseModel):
    unit: str = Field(..., examples=["TG-V15"])
    contract: str = Field(..., examples=["KP-2026-0731"])
    code: str = Field(..., examples=["317205"], description="Code from Sales for this unit")


@router.post("/owner/add-unit", tags=["Owner"], summary="Add another unit I bought to my account (contract signed in the CRM)")
def owner_add_unit(b: AddUnitIn, u=Depends(_req(OWNER)), db: Session = Depends(get_db)):
    from .security import check_secret
    o = db.get(M.Owner, u.id)
    unit = db.get(M.Unit, b.unit.strip().upper())
    if unit and unit.owner_id == o.owner_id:
        raise HTTPException(400, "This unit is already in your account.")
    cr = db.scalar(select(M.CrmContract).where(M.CrmContract.unit_id == b.unit.strip().upper()))
    if not cr or cr.contract_no != b.contract.strip().upper() or not check_secret(b.code.strip(), cr.code_hash):
        raise HTTPException(400, "These details don't match a unit waiting for you. Check the unit number, contract number and code from Sales.")
    if cr.national_id != o.national_id:
        raise HTTPException(400, "This unit is registered under a different national ID. Contact Sales.")
    return _link_crm(db, cr, o, None, by=None)


# ---------- Sales ----------
def _link_crm(db, cr: M.CrmContract, o: M.Owner, plan_id, by):
    unit = db.get(M.Unit, cr.unit_id)
    price = int(unit.list_price or 0)
    db.add(M.Contract(contract_no=cr.contract_no, unit_id=unit.unit_id, owner_id=o.owner_id, plan_id=plan_id or _default_plan(db, unit),
                      price=price, signed_on=cr.signed_on, added_by=by, source="crm"))
    unit.owner_id, unit.status = o.owner_id, "sold"
    db.delete(cr)
    notify(db, o.owner_id, unit.unit_id, "Unit {v} was added to your account.", {"v": unit.unit_id})
    staff_note(db, unit.engineer_no, "{n} is now connected to {v}.", {"n": o.name, "v": unit.unit_id})
    staff_note(db, FIN, "New contract {c} on {v}: record the cheques.", {"c": cr.contract_no, "v": unit.unit_id})
    db.commit()
    return {"owner_id": o.owner_id, "unit": unit.unit_id, "added_to_existing_account": True}


def _default_plan(db, unit):
    pt = db.scalars(select(M.PlanType.plan_id).where(M.PlanType.type_id == unit.type_id)).all()
    return "P6Q" if "P6Q" in pt else (pt[0] if pt else None)


def _new_owner(db, name, nid, phone, email):
    n = (db.scalar(select(func.count()).select_from(M.Owner)) or 0) + 1081
    oid = f"OWN-{n}"
    while db.get(M.Owner, oid):
        n += 1; oid = f"OWN-{n}"
    code = new_code()
    o = M.Owner(owner_id=oid, name=name, national_id=nid, mobile=phone, email=email.lower(), active=False, access_code_hash=hash_secret(code),
                code_sent_on=today(), since=today(), onboarding={"call": False, "walk": False, "first": False, "face": False})
    db.add(o); db.flush()
    return o, code


class CrmLinkIn(BaseModel):
    plan: Optional[str] = Field(None, examples=["P6Q"])


@router.post("/sales/crm/{crm_id}/create-owner", tags=["Sales"], summary="New owners: give a CRM-signed customer Glasshouse access (emails the access code)")
def sales_crm_create(crm_id: str, b: CrmLinkIn, u=Depends(_req(SALES)), db: Session = Depends(get_db)):
    cr = get_or_404(db, M.CrmContract, crm_id, "Signed contract")
    unit = db.get(M.Unit, cr.unit_id)
    if b.plan:
        _check_plan(db, b.plan, unit)
    ex = db.scalar(select(M.Owner).where(M.Owner.national_id == cr.national_id))
    if ex:
        return _link_crm(db, cr, ex, b.plan, u.id)
    o, code = _new_owner(db, cr.name, cr.national_id, cr.mobile, cr.email)
    db.add(M.Contract(contract_no=cr.contract_no, unit_id=unit.unit_id, owner_id=o.owner_id, plan_id=b.plan or _default_plan(db, unit),
                      price=unit.list_price, signed_on=cr.signed_on, added_by=u.id, source="crm"))
    unit.owner_id, unit.status = o.owner_id, "sold"
    db.delete(cr)
    staff_note(db, unit.engineer_no, "{n} is now connected to {v}.", {"n": o.name, "v": unit.unit_id})
    email = access_code_message(db, o, unit, code)
    db.commit()
    return {"owner_id": o.owner_id, "name": o.name, "email": o.email, "unit": unit.unit_id, "contract": cr.contract_no,
            "access_code": code, "email_status": email, "note": "The code is shown once here; Glasshouse stores only its hash."}


def _check_plan(db, plan_id, unit):
    p = get_or_404(db, M.PaymentPlan, plan_id, "Payment plan")
    if not db.get(M.PlanType, (plan_id, unit.type_id)):
        t = db.get(M.UnitType, unit.type_id)
        raise HTTPException(400, f"The {p.name} plan is not allowed for {t.name} units. Choose another plan.")
    return p


class SellIn(BaseModel):
    unit: str = Field(..., examples=["KH-V10"])
    contract: str = Field(..., examples=["KP-2026-0901"])
    plan: str = Field(..., examples=["P6Q"])
    price: int = Field(..., gt=0, examples=[7650000])
    owner: str = Field("new", description="An existing owner ID, or 'new'")
    name: str = Field("", examples=["Laila Hamdy"])
    national_id: str = Field("", examples=["29801010112345"])
    mobile: str = Field("", examples=["01001112233"])
    email: str = Field("", examples=["your.name@example.com"])


@router.post("/sales/sell", tags=["Sales"], summary="Add owner: link a sale to an Available unit (new owners get the access code by email)")
def sales_sell(b: SellIn, u=Depends(_req(SALES)), db: Session = Depends(get_db)):
    unit = get_or_404(db, M.Unit, b.unit, "Unit")
    if unit.status == "sold":
        raise HTTPException(400, "This unit is already sold.")
    con = b.contract.strip().upper()
    if db.get(M.Contract, con) or db.scalar(select(M.CrmContract).where(M.CrmContract.contract_no == con)):
        raise HTTPException(400, "This contract number is already linked to another unit.")
    _check_plan(db, b.plan, unit)
    code = None
    if b.owner == "new":
        nid = "".join(ch for ch in b.national_id if ch.isdigit())
        if len(b.name.split()) < 2 or len(nid) != 14 or "@" not in b.email:
            raise HTTPException(400, "Enter the new customer's full name, 14-digit national ID and email.")
        o = db.scalar(select(M.Owner).where(M.Owner.national_id == nid))
        if not o:
            o, code = _new_owner(db, b.name.strip(), nid, "".join(ch for ch in b.mobile if ch.isdigit()), b.email.strip())
    else:
        o = get_or_404(db, M.Owner, b.owner, "Owner")
    db.add(M.Contract(contract_no=con, unit_id=unit.unit_id, owner_id=o.owner_id, plan_id=b.plan, price=b.price, signed_on=today(), added_by=u.id, source="glasshouse"))
    unit.owner_id, unit.status = o.owner_id, "sold"
    staff_note(db, unit.engineer_no, "{n} is now connected to {v}.", {"n": o.name, "v": unit.unit_id})
    staff_note(db, FIN, "New contract {c} on {v}: record the cheques.", {"c": con, "v": unit.unit_id})
    email = None
    if code:
        db.flush()
        email = access_code_message(db, o, unit, code)
    else:
        notify(db, o.owner_id, unit.unit_id, "Unit {v} was added to your account.", {"v": unit.unit_id})
    db.commit()
    return {"owner_id": o.owner_id, "name": o.name, "email": o.email, "unit": unit.unit_id, "contract": con, "plan": b.plan,
            "access_code": code, "email_status": email, "added_to_existing_account": code is None}


@router.post("/sales/owners/{owner_id}/resend-code", tags=["Sales"], summary="Send a new access code (the old one stops working)")
def sales_resend(owner_id: str, u=Depends(_req(SALES)), db: Session = Depends(get_db)):
    o = get_or_404(db, M.Owner, owner_id, "Owner")
    if o.active:
        raise HTTPException(400, "This owner already activated the account.")
    code = new_code(); o.access_code_hash, o.code_sent_on = hash_secret(code), today()
    unit = db.scalar(select(M.Unit).where(M.Unit.owner_id == o.owner_id))
    st = access_code_message(db, o, unit, code, again=True)
    staff_note(db, SALES, "New access code sent to {n}. The old code no longer works.", {"n": o.name})
    db.commit()
    c = db.scalar(select(M.Contract.contract_no).where(M.Contract.unit_id == unit.unit_id)) if unit else None
    return {"owner_id": o.owner_id, "name": o.name, "unit": unit.unit_id if unit else None, "contract": c, "national_id": o.national_id,
            "mobile": o.mobile, "access_code": code, "email_status": st}


@router.post("/sales/owners/{owner_id}/password-reset", tags=["Sales"], summary="Email the owner a password reset link")
def sales_pw_reset(owner_id: str, u=Depends(_req(SALES)), db: Session = Depends(get_db)):
    o = get_or_404(db, M.Owner, owner_id, "Owner")
    st = send_email(db, o.email, "Reset your Glasshouse password",
                    f"<p>Dear {o.name},</p><p>Kandil Properties Sales asked Glasshouse to reset your password. Ask Sales for a new access code to set a new password.</p>")
    db.commit()
    return {"email_status": st}


class OnbIn(BaseModel):
    step: str = Field(..., examples=["call"], description="call | walk | first | face")
    done: bool


@router.post("/sales/owners/{owner_id}/onboarding", tags=["Sales"], summary="Tick an onboarding step (welcome call, app walkthrough…)")
def sales_onb(owner_id: str, b: OnbIn, u=Depends(_req(SALES)), db: Session = Depends(get_db)):
    o = get_or_404(db, M.Owner, owner_id, "Owner")
    o.onboarding = {**(o.onboarding or {}), b.step: b.done}
    db.commit()
    return o.onboarding


class FwdIn(BaseModel):
    to: str = Field(..., examples=["finance"], description="finance | engineer | chief | mgmt")
    text: str = Field(..., examples=["Please confirm the restart date for TG-V03."])


@router.post("/requests/{tid}/internal-note", tags=["Sales"], summary="Internal note to a colleague (the owner does not see it)")
def request_fwd(tid: str, b: FwdIn, u=Depends(_req(SALES)), db: Session = Depends(get_db)):
    r = load_request(db, tid, u)
    add_message(db, r, u.id, b.text.strip(), internal=True, to_role=b.to)
    unit = db.get(M.Unit, r.unit_id)
    staff_note(db, unit.engineer_no if b.to == "engineer" else b.to, "Customer service needs your input on {v}: {t}", {"v": unit.unit_id, "t": b.text.strip()})
    db.commit()
    return {"status": "sent"}


class FollowIn(BaseModel):
    done: bool


@router.post("/sales/surveys/{sid}/followed", tags=["Sales"], summary="Tick 'Follow-up done' on a low rating")
def sales_followed(sid: str, b: FollowIn, u=Depends(_req(SALES)), db: Session = Depends(get_db)):
    i, at = sid.split("|", 1)
    s = get_or_404(db, M.Survey, (int(i), datetime.fromisoformat(at)), "Rating")
    s.followed_up_by = u.id if b.done else None
    db.commit()
    return {"followed": b.done}


class PlanIn(BaseModel):
    down: int = Field(..., ge=0, le=100); years: int = Field(..., ge=0, le=15); every: int = Field(..., ge=1, le=12)
    grace: int = Field(..., ge=0, le=60); types: list[str] = Field(default_factory=list); name: Optional[str] = None


def _save_plan(db, p: M.PaymentPlan, b: PlanIn):
    p.down_pct, p.years, p.every_months, p.grace_days = b.down, b.years, b.every, b.grace
    p.max_installments = round(b.years * 12 / b.every) if b.years else 0
    if b.types:
        db.execute(delete(M.PlanType).where(M.PlanType.plan_id == p.plan_id))
        for t in b.types:
            db.add(M.PlanType(plan_id=p.plan_id, type_id=t))


@router.put("/sales/plans/{plan_id}", tags=["Sales"], summary="Payment terms: edit a plan (only when terms are entered in Glasshouse, not from the ERP)")
def sales_plan_edit(plan_id: str, b: PlanIn, u=Depends(_req(SALES)), db: Session = Depends(get_db)):
    p = get_or_404(db, M.PaymentPlan, plan_id, "Plan")
    _save_plan(db, p, b); db.commit()
    return {"plan": plan_id, "max_installments": p.max_installments}


@router.post("/sales/plans", tags=["Sales"], summary="Payment terms: add a plan")
def sales_plan_new(b: PlanIn, u=Depends(_req(SALES)), db: Session = Depends(get_db)):
    if not b.name:
        raise HTTPException(400, "Give the plan a name.")
    n = (db.scalar(select(func.count()).select_from(M.PaymentPlan)) or 0) + 1
    pid = f"P{n}"
    while db.get(M.PaymentPlan, pid):
        n += 1; pid = f"P{n}"
    p = M.PaymentPlan(plan_id=pid, name=b.name, source="glasshouse"); db.add(p); db.flush()
    _save_plan(db, p, b); db.commit()
    return {"plan": pid}


class TermSrcIn(BaseModel):
    source: str = Field(..., examples=["glasshouse"], description="erp | glasshouse")


@router.put("/sales/terms-source", tags=["Sales"], summary="Where payment terms come from: the ERP or entered in Glasshouse")
def sales_term_src(b: TermSrcIn, u=Depends(_req(SALES)), db: Session = Depends(get_db)):
    s = db.get(M.Setting, "integration")
    s.value = {**s.value, "erp": b.source == "erp"}
    db.commit()
    return s.value


# ---------- Engineer on site ----------
@router.post("/engineer/reports", tags=["Engineer on site"], summary="Report progress for one or more same-type units, with the quality checks done and sealed photos")
async def engineer_report(unit: str = Form(..., examples=["KH-V07"]), option: int = Form(..., ge=0, le=4, description="0 started, 1 quarter, 2 half, 3 three quarters, 4 complete"),
                          also: list[str] = Form(default=[]), latitude: Optional[float] = Form(None), longitude: Optional[float] = Form(None),
                          checks: str = Form("", description="Quality checks of the stage the engineer did, as check numbers, e.g. 0,1,2. Glasshouse checks every report automatically: all checks done for a finished stage, sealed photos, GPS on the project site, the current standard version and the previous milestone confirmed."),
                          photos: list[UploadFile] = File(default=[]), u=Depends(_req(ENG)), db: Session = Depends(get_db)):
    from .storage import save_photo
    note, pct = OPTS[option]
    ids = [unit] + [x for x in also if x != unit]
    units = [get_or_404(db, M.Unit, x, "Unit") for x in ids]
    if any(x.engineer_no != u.id for x in units):
        raise HTTPException(403, "You can only report on your own units.")
    if len({x.type_id for x in units}) > 1:
        raise HTTPException(400, "Report several units at once only when they are the same type.")
    files = [(await p.read(), p.filename, p.content_type) for p in photos if p.filename]
    t = now()
    for x in units:
        ms = unit_ms(db, x.unit_id); i = cur_index(ms)
        db.add(M.ProgressReport(unit_id=x.unit_id, type_id=x.type_id, seq=i, sent_at=t, engineer_no=u.id, option="complete" if pct == 100 else "update",
                                pct=pct, note=note, status="review"))
        db.flush()
        for k, (data, fname, ctype) in enumerate(files):
            url = save_photo(data, f"{x.unit_id}/{t:%Y%m%d%H%M%S}-{k}-{fname}", ctype)
            db.add(M.Photo(unit_id=x.unit_id, type_id=x.type_id, seq=i, sent_at=t, photo_no=k, file_url=url, taken_at=t,
                           latitude=latitude, longitude=longitude, sha256=hashlib.sha256(data).hexdigest()))
        if pct == 100:
            ms[i].status = "review"
    staff_note(db, CHIEF, "New report to review: {v}, {s}.", {"v": ", ".join(ids), "s": ms_name(db, units[0], cur_index(unit_ms(db, units[0].unit_id)))})
    db.commit()
    return {"reports": len(units), "photos_sealed": len(files)}


class DelayReasonIn(BaseModel):
    reason: str = Field(..., examples=["Material supply delay"])
    extra_days: int = Field(..., ge=0, le=365, examples=[21])


@router.post("/engineer/units/{unit_id}/delay-reason", tags=["Engineer on site"], summary="Give the reason and extra time for a late milestone")
def engineer_delay_reason(unit_id: str, b: DelayReasonIn, u=Depends(_req(ENG)), db: Session = Depends(get_db)):
    unit = get_or_404(db, M.Unit, unit_id, "Unit")
    if unit.engineer_no != u.id:
        raise HTTPException(403, "You can only report on your own units.")
    ms = unit_ms(db, unit_id); i = cur_index(ms)
    d = db.scalars(select(M.Delay).where(M.Delay.unit_id == unit_id, M.Delay.seq == i).order_by(M.Delay.detected_on.desc())).first()
    over = max(0, (today() - ms[i].planned_date).days) if ms[i].planned_date else 0
    if not d:
        d = M.Delay(unit_id=unit_id, type_id=unit.type_id, seq=i, detected_on=today(), days_late=over); db.add(d)
    d.reason, d.extra_days, d.reason_by = b.reason, b.extra_days, u.id
    if unit.owner_id and over > BUFFER:
        notify(db, unit.owner_id, unit_id, "Update on the delay of unit {v}, milestone {n}, {s}. Reason: {r}. New expected date for this milestone: {e}.",
               {"v": unit_id, "n": i + 1, "s": ms_name(db, unit, i), "r": b.reason, "e": "@d:" + str(today() + timedelta(days=b.extra_days))})
    staff_note(db, MGMT, "Delay reason on {v}: {r}, {d} more days.", {"v": unit_id, "r": b.reason, "d": b.extra_days})
    db.commit()
    return {"status": "sent"}


class ChatIn(BaseModel):
    text: str = Field(..., examples=["KH-V08 is ready for your review."])


@router.post("/chief-chat/{engineer_no}", tags=["Engineer on site", "Chief Engineer"], summary="Message between the Chief Engineer and a site engineer")
def chief_chat(engineer_no: str, b: ChatIn, u=Depends(_req(ENG, CHIEF)), db: Session = Depends(get_db)):
    if u.role == ENG and engineer_no != u.id:
        raise HTTPException(403, "Engineers can only use their own chat.")
    db.add(M.ChiefChat(engineer_no=engineer_no, sender="engineer" if u.role == ENG else "chief", kind="text", text=b.text.strip(), sent_at=now()))
    staff_note(db, CHIEF if u.role == ENG else engineer_no, "New message from {n}.", {"n": u.name})
    db.commit()
    return {"status": "sent"}


class CallIn(BaseModel):
    seconds: int = Field(..., ge=0, examples=[240])


@router.post("/chief-chat/{engineer_no}/call", tags=["Engineer on site", "Chief Engineer"], summary="Log a call between the Chief Engineer and a site engineer")
def chief_call(engineer_no: str, b: CallIn, u=Depends(_req(ENG, CHIEF)), db: Session = Depends(get_db)):
    dur = f"{b.seconds} s" if b.seconds < 60 else f"{round(b.seconds / 60)} min"
    db.add(M.ChiefChat(engineer_no=engineer_no, sender="engineer" if u.role == ENG else "chief", kind="call", duration=dur, sent_at=now()))
    db.commit()
    return {"duration": dur}


# ---------- Chief Engineer ----------
def split_report(rid):
    unit, seq, at = rid.split("|", 2)
    return unit, int(seq), datetime.fromisoformat(at)


@router.post("/chief/reports/{rid}/confirm", tags=["Chief Engineer"], summary="Confirm a compliant report: owners see it; a finished milestone adds its weight. A report that fails the automatic compliance check is refused (400): send the comment instead.")
def chief_confirm(rid: str, u=Depends(_req(CHIEF)), db: Session = Depends(get_db)):
    unit_id, seq, at = split_report(rid)
    unit = get_or_404(db, M.Unit, unit_id, "Unit")
    r = get_or_404(db, M.ProgressReport, (unit_id, unit.type_id, seq, at), "Report")
    if r.status != "review":
        raise HTTPException(400, "This report was already reviewed.")
    r.status, r.reviewed_by, r.reviewed_on = "confirmed", u.id, today()
    ms = unit_ms(db, unit_id)
    if r.option == "complete":
        ms[seq].status, ms[seq].pct_done, ms[seq].actual_end = "done", 100, today()
        for c in db.scalars(select(M.CheckItem).where(M.CheckItem.type_id == unit.type_id, M.CheckItem.seq == seq)):
            if not db.get(M.Compliance, (unit_id, unit.type_id, seq, c.check_no)):
                db.add(M.Compliance(unit_id=unit_id, type_id=unit.type_id, seq=seq, check_no=c.check_no, ticked_by=u.id, ticked_on=today()))
        if seq + 1 < len(ms) and ms[seq + 1].status == "todo":
            ms[seq + 1].status, ms[seq + 1].actual_start = "progress", today()
            unit.current_pct = 0
        if unit.owner_id:
            s = db.get(M.Setting, "survey_due")
            s.value = (s.value or []) + [{"owner": unit.owner_id, "unit": unit_id, "seq": seq}]
    else:
        unit.current_pct = r.pct
        ms[seq].pct_done = r.pct
    db.flush()
    if unit.owner_id:
        if r.option == "complete":
            notify(db, unit.owner_id, unit_id, "Stage confirmed: {s}. Your villa is now {p}% complete.", {"s": ms_name(db, unit, seq), "p": pct_of(db, unit)})
        else:
            notify(db, unit.owner_id, unit_id, "New update on {s}: {t}", {"s": ms_name(db, unit, seq), "t": (r.note or "")[:80]})
    staff_note(db, r.engineer_no, "Confirmed: {v}, {s}.", {"v": unit_id, "s": ms_name(db, unit, seq)})
    db.commit()
    return {"status": "confirmed", "progress_pct": pct_of(db, unit)}


class ReturnIn(BaseModel):
    comment: str = Field(..., examples=["Add the cube test results for the last pour."])


@router.post("/chief/reports/{rid}/return", tags=["Chief Engineer"], summary="Send the comment to the engineer (for a non-compliant report Glasshouse writes it; the Chief Engineer can edit it)")
def chief_return(rid: str, b: ReturnIn, u=Depends(_req(CHIEF)), db: Session = Depends(get_db)):
    unit_id, seq, at = split_report(rid)
    unit = get_or_404(db, M.Unit, unit_id, "Unit")
    r = get_or_404(db, M.ProgressReport, (unit_id, unit.type_id, seq, at), "Report")
    r.status, r.comment, r.reviewed_by, r.reviewed_on = "returned", b.comment, u.id, today()
    m = db.get(M.UnitMilestone, (unit_id, unit.type_id, seq))
    if r.option == "complete" and m.status == "review":
        m.status = "progress"
    staff_note(db, r.engineer_no, "Returned: {v}, {s}. {c}", {"v": unit_id, "s": ms_name(db, unit, seq), "c": b.comment})
    db.commit()
    return {"status": "returned"}


class TickIn(BaseModel):
    key: str = Field(..., examples=["5.0"], description="'<milestone>.<check>'")
    passed: bool


@router.post("/chief/units/{unit_id}/compliance", tags=["Chief Engineer"], summary="Tick or untick a quality check on a unit")
def chief_tick(unit_id: str, b: TickIn, u=Depends(_req(CHIEF)), db: Session = Depends(get_db)):
    unit = get_or_404(db, M.Unit, unit_id, "Unit")
    seq, k = map(int, b.key.split("."))
    row = db.get(M.Compliance, (unit_id, unit.type_id, seq, k))
    if b.passed and not row:
        db.add(M.Compliance(unit_id=unit_id, type_id=unit.type_id, seq=seq, check_no=k, ticked_by=u.id, ticked_on=today()))
    elif not b.passed and row:
        db.delete(row)
    db.commit()
    return {"passed": b.passed}


@router.post("/chief/units/{unit_id}/compliance/{seq}/all", tags=["Chief Engineer"], summary="Mark all checks of a milestone as passed")
def chief_tick_all(unit_id: str, seq: int, u=Depends(_req(CHIEF)), db: Session = Depends(get_db)):
    unit = get_or_404(db, M.Unit, unit_id, "Unit")
    for c in db.scalars(select(M.CheckItem).where(M.CheckItem.type_id == unit.type_id, M.CheckItem.seq == seq)):
        if not db.get(M.Compliance, (unit_id, unit.type_id, seq, c.check_no)):
            db.add(M.Compliance(unit_id=unit_id, type_id=unit.type_id, seq=seq, check_no=c.check_no, ticked_by=u.id, ticked_on=today()))
    db.commit()
    return {"status": "ok"}


class SpecIn(BaseModel):
    spec: str = Field(..., examples=["Skirting in matching marble"])


@router.post("/chief/standards/{type_id}/specs", tags=["Chief Engineer"], summary="Add a spec line to a standard")
def chief_spec_add(type_id: str, b: SpecIn, u=Depends(_req(CHIEF)), db: Session = Depends(get_db)):
    t = get_or_404(db, M.UnitType, type_id, "Standard")
    t.specs = (t.specs or []) + [b.spec.strip()]
    db.commit()
    return t.specs


@router.delete("/chief/standards/{type_id}/specs/{index}", tags=["Chief Engineer"], summary="Remove a spec line from a standard")
def chief_spec_del(type_id: str, index: int, u=Depends(_req(CHIEF)), db: Session = Depends(get_db)):
    t = get_or_404(db, M.UnitType, type_id, "Standard")
    specs = list(t.specs or [])
    if 0 <= index < len(specs):
        specs.pop(index)
    t.specs = specs
    db.commit()
    return specs


@router.post("/chief/standards/{type_id}/publish", tags=["Chief Engineer"], summary="Publish the next version of a standard to engineers")
def chief_publish(type_id: str, u=Depends(_req(CHIEF)), db: Session = Depends(get_db)):
    t = get_or_404(db, M.UnitType, type_id, "Standard")
    t.version += 1
    staff_note(db, ENG, "{t} standard updated to version {n}.", {"t": t.name, "n": t.version})
    db.commit()
    return {"version": t.version}


class WeightsIn(BaseModel):
    names: list[str] = Field(..., examples=[["Excavation", "Foundations"]])
    weights: list[int]
    months: list[int]


@router.put("/chief/standards/{type_id}/milestones", tags=["Chief Engineer"], summary="Set each milestone's name, weight and months (weights must total 100%)")
def chief_weights(type_id: str, b: WeightsIn, u=Depends(_req(CHIEF)), db: Session = Depends(get_db)):
    t = get_or_404(db, M.UnitType, type_id, "Standard")
    n = len(b.names)
    if not n or len(b.weights) != n or len(b.months) != n:
        raise HTTPException(400, "Give every milestone a name, a weight and a number of months.")
    if any(not x.strip() for x in b.names):
        raise HTTPException(400, "Give every milestone a name.")
    if sum(b.weights) != 100:
        raise HTTPException(400, f"The weights add up to {sum(b.weights)}%. They must add up to 100%.")
    if any(w < 0 for w in b.weights) or any(m < 1 for m in b.months):
        raise HTTPException(400, "Weights can't be negative and each milestone needs at least 1 month.")
    old = db.scalars(select(M.StandardMilestone).where(M.StandardMilestone.type_id == type_id).order_by(M.StandardMilestone.seq)).all()
    units = db.scalars(select(M.Unit).where(M.Unit.type_id == type_id)).all()
    for i in range(n):
        sm = next((o for o in old if o.seq == i), None)
        if sm:
            sm.name, sm.weight_pct, sm.months = b.names[i].strip(), b.weights[i], b.months[i]
        else:
            db.add(M.StandardMilestone(type_id=type_id, seq=i, name=b.names[i].strip(), weight_pct=b.weights[i], months=b.months[i])); db.flush()
            for k, txt in enumerate(["Work matches the specs in the standard", "Photos show the finished work", "Site is clean and safe"]):
                db.add(M.CheckItem(type_id=type_id, seq=i, check_no=k, text=txt))
            db.flush()
            for x in units:
                ms = unit_ms(db, x.unit_id)
                st = "progress" if ms and all(m.status == "done" for m in ms) else "todo"
                db.add(M.UnitMilestone(unit_id=x.unit_id, type_id=type_id, seq=i, status=st, pct_done=0))
    db.flush()
    for o in old:
        if o.seq >= n:
            for model in (M.Compliance, M.Photo, M.ProgressReport, M.Delay, M.Survey, M.UnitMilestone, M.CheckItem):
                db.execute(delete(model).where(model.type_id == type_id, model.seq == o.seq))
            db.delete(o)
    t.version += 1
    db.flush()
    for x in units:
        recompute_plan(db, x)
    staff_note(db, ENG, "{t} standard updated to version {n}.", {"t": t.name, "n": t.version})
    staff_note(db, SALES, "{t} standard updated: expected delivery is now {m} months after start.", {"t": t.name, "m": sum(b.months)})
    db.commit()
    return {"version": t.version, "delivery_months": sum(b.months)}


class TypeIn(BaseModel):
    name: str = Field(..., examples=["Type D"]); description: str = Field(..., examples=["Apartment"]); area_m2: int = Field(..., gt=0, examples=[180])


@router.post("/chief/standards", tags=["Chief Engineer"], summary="Create a new unit-type standard (starts from the default 10 milestones)")
def chief_new_type(b: TypeIn, u=Depends(_req(CHIEF)), db: Session = Depends(get_db)):
    used = set(db.scalars(select(M.UnitType.type_id)))
    tid = next(c for c in "DEFGHIJKLMNOPQRSTUVWXYZ" if c not in used)
    from .seed import CHECKS, MS
    W, DUR = [5, 10, 20, 10, 10, 10, 10, 15, 5, 5], [2, 4, 8, 4, 4, 4, 4, 6, 3, 3]
    db.add(M.UnitType(type_id=tid, name=b.name, description=b.description, area_m2=b.area_m2, version=1, specs=[])); db.flush()
    for i, m in enumerate(MS):
        db.add(M.StandardMilestone(type_id=tid, seq=i, name=m, weight_pct=W[i], months=DUR[i]))
    db.flush()
    for i, cs in CHECKS.items():
        for k, c in enumerate(cs):
            db.add(M.CheckItem(type_id=tid, seq=i, check_no=k, text=c))
    db.commit()
    return {"type_id": tid}


class BlueprintIn(BaseModel):
    type_id: str = Field(..., examples=["B"]); count: int = Field(..., ge=1, le=50, examples=[5]); first_plot: int = Field(1, ge=1, examples=[20])
    start: date = Field(..., examples=["2027-01-15"])


@router.post("/chief/projects/{project_id}/blueprint", tags=["Chief Engineer"], summary="Project blueprint: enter units (all Available) with their milestone plan")
def chief_blueprint(project_id: str, b: BlueprintIn, u=Depends(_req(CHIEF)), db: Session = Depends(get_db)):
    p = get_or_404(db, M.Project, project_id, "Project")
    get_or_404(db, M.UnitType, b.type_id, "Standard")
    eng = db.scalar(select(M.Staff.employee_no).where(M.Staff.role_id == ENG, M.Staff.project_id == project_id, M.Staff.active == True)) or \
        db.scalar(select(M.Staff.employee_no).where(M.Staff.role_id == ENG, M.Staff.active == True))  # noqa: E712
    br = db.scalar(select(M.ProjectBranch.branch_id).where(M.ProjectBranch.project_id == project_id))
    sm = db.scalars(select(M.StandardMilestone).where(M.StandardMilestone.type_id == b.type_id).order_by(M.StandardMilestone.seq)).all()
    base = [p.latitude or 30.03, p.longitude or 31.2]
    added = 0
    for k in range(b.count):
        n = b.first_plot + k
        uid = f"{project_id}-V{n:02d}"
        if db.get(M.Unit, uid):
            continue
        unit = M.Unit(unit_id=uid, project_id=project_id, type_id=b.type_id, engineer_no=eng, branch_id=br, plot_no=f"V{n:02d}", status="available",
                      start_date=b.start, latitude=round(base[0] + (n % 3) * 0.00042 - (n // 3) * 0.00038, 5), longitude=round(base[1] + (n % 3) * 0.00051, 5),
                      current_pct=0, slip_days=0, planned_pct=0)
        db.add(unit); db.flush()
        for m in sm:
            db.add(M.UnitMilestone(unit_id=uid, type_id=b.type_id, seq=m.seq, status="todo", pct_done=0))
        db.flush()
        recompute_plan(db, unit)
        added += 1
    if not db.get(M.ProjectType, (project_id, b.type_id)):
        db.add(M.ProjectType(project_id=project_id, type_id=b.type_id))
    staff_note(db, SALES, "{n} new units in {p} are available to sell.", {"n": added, "p": p.name})
    db.commit()
    return {"added": added}


# ---------- Finance ----------
def split_inst(iid):
    c, s = iid.split("|", 1)
    return c, int(s)


def load_inst(db, iid):
    c, s = split_inst(iid)
    i = get_or_404(db, M.Installment, (c, s), "Installment")
    return i, db.get(M.Contract, c)


@router.post("/finance/installments/{iid}/received", tags=["Finance"], summary="Mark an installment received (the owner gets a receipt)")
def fin_received(iid: str, u=Depends(_req(FIN)), db: Session = Depends(get_db)):
    i, c = load_inst(db, iid)
    n = (db.scalar(select(func.count()).select_from(M.Installment).where(M.Installment.receipt_no != None)) or 0) + 5001  # noqa: E711
    i.status, i.received_on, i.receipt_no, i.recorded_by = "paid", today(), f"GH-RC-{n}", u.id
    notify(db, c.owner_id, c.unit_id, "Payment received: installment {n} for unit {v}, {a}. Your receipt {r} is in Payments.",
           {"n": i.seq, "v": c.unit_id, "a": int(i.amount), "r": i.receipt_no})
    db.commit()
    return {"receipt": i.receipt_no}


@router.post("/finance/installments/{iid}/not-covered", tags=["Finance"], summary="Mark a cheque not covered (the owner is told the same day)")
def fin_notcovered(iid: str, u=Depends(_req(FIN)), db: Session = Depends(get_db)):
    i, c = load_inst(db, iid)
    i.status, i.recorded_by = "notcovered", u.id
    notify(db, c.owner_id, c.unit_id, "Cheque {c} was not covered. Please arrange the payment; for any question, use Contact company.", {"c": i.cheque_no or c.unit_id})
    db.commit()
    return {"status": "notcovered"}


class NoticeIn(BaseModel):
    type: str = Field("remind", examples=["remind"], description="remind | bank | nc (not covered)")
    when: str = Field("now", examples=["now"], description="now, or a date YYYY-MM-DD to schedule it")


@router.post("/finance/installments/{iid}/notice", tags=["Finance"], summary="Send (or schedule) a reminder notice to the owner")
def fin_notice(iid: str, b: NoticeIn, u=Depends(_req(FIN)), db: Session = Depends(get_db)):
    i, c = load_inst(db, iid)
    co = db.get(M.Setting, "company").value
    k, p = {"remind": ("Reminder: installment {n} for unit {v} is due on {d}. Amount: {a}.", {"n": i.seq, "v": c.unit_id, "d": "@d:" + str(i.due_date), "a": int(i.amount)}),
            "bank": ("Reminder: installment {n} for unit {v} is due on {d}. Amount: {a}. Transfer to {h}, {bk}, account {ac}, IBAN {ib}.",
                     {"n": i.seq, "v": c.unit_id, "d": "@d:" + str(i.due_date), "a": int(i.amount), "h": co["holder"], "bk": co["bank"], "ac": co["account"], "ib": co["iban"]}),
            "nc": ("Payment for installment {n} of unit {v} was not covered. Please arrange the payment; for any question, use Contact company.", {"n": i.seq, "v": c.unit_id})}.get(b.type, (None, None))
    if not k:
        raise HTTPException(400, "Unknown notice type.")
    if b.when == "now" or b.when <= str(today()):
        notify(db, c.owner_id, c.unit_id, k, p)
        i.notices_sent = list(i.notices_sent or []) + ["r"]
    else:
        s = db.get(M.Setting, "scheduled") or M.Setting(key="scheduled", value=[])
        if not db.get(M.Setting, "scheduled"):
            db.add(s)
        s.value = (s.value or []) + [{"to": c.owner_id, "villa": c.unit_id, "k": k, "p": p, "date": b.when, "done": False}]
    db.commit()
    return {"status": "sent" if b.when == "now" else "scheduled"}


class ChequesIn(BaseModel):
    unit: str = Field(..., examples=["KH-V03"]); bank: str = Field(..., examples=["Banque du Caire"])
    first_number: str = Field(..., examples=["660121"]); amount: int = Field(..., gt=0); first_date: date; count: int = Field(..., ge=1, le=60)


@router.post("/finance/cheques", tags=["Finance"], summary="Record post-dated cheques an owner handed over (capped by the plan)")
def fin_cheques(b: ChequesIn, u=Depends(_req(FIN)), db: Session = Depends(get_db)):
    c = db.scalar(select(M.Contract).where(M.Contract.unit_id == b.unit))
    if not c:
        raise HTTPException(400, "This unit has no contract yet.")
    p = db.get(M.PaymentPlan, c.plan_id)
    have = db.scalar(select(func.count()).select_from(M.Installment).where(M.Installment.contract_no == c.contract_no, M.Installment.method == "cheque")) or 0
    left = max(0, (p.max_installments or 0) - have)
    if b.count > left:
        raise HTTPException(400, f"This plan allows up to {p.max_installments} cheques. {have} are recorded, so you can add up to {left}.")
    start_seq = (db.scalar(select(func.max(M.Installment.seq)).where(M.Installment.contract_no == c.contract_no)) or 0) + 1
    num = int("".join(ch for ch in b.first_number if ch.isdigit()) or 0)
    for k in range(b.count):
        db.add(M.Installment(contract_no=c.contract_no, seq=start_seq + k, due_date=b.first_date + relativedelta(months=p.every_months * k), amount=b.amount,
                             method="cheque", bank=b.bank, cheque_no=str(num + k), status="due", recorded_by=u.id, notices_sent=[]))
    notify(db, c.owner_id, c.unit_id, "{n} post-dated cheques were recorded for unit {v}.", {"n": b.count, "v": c.unit_id})
    db.commit()
    auto_jobs(db, force=True)
    return {"added": b.count}


# ---------- Management ----------
class DecisionIn(BaseModel):
    decision: str = Field(..., examples=["approved"], description="approved | rejected")
    extra_cost: int = Field(0, ge=0, examples=[22000])
    note: str = ""


@router.post("/mgmt/change-requests/{tid}/decide", tags=["Management"], summary="Decide a change request; any extra cost needs the owner's acceptance")
def mgmt_decide(tid: str, b: DecisionIn, u=Depends(_req(MGMT)), db: Session = Depends(get_db)):
    tid = tid.removeprefix("x:")
    r = load_request(db, tid, u)
    cr = get_or_404(db, M.ChangeRequest, (r.owner_id, r.opened_at), "Change request")
    if b.decision not in ("approved", "rejected"):
        raise HTTPException(400, "Choose approve or reject.")
    amt = b.extra_cost if b.decision == "approved" else None
    cr.decision, cr.extra_cost, cr.note, cr.decided_on, cr.decided_by = b.decision, amt, b.note, today(), u.id
    cr.owner_answer = "pending" if b.decision == "approved" and (amt or 0) > 0 else "na"
    if b.decision == "rejected":
        k, p = "Your change request \"{t}\" was not approved. {r}", {"t": cr.title, "r": b.note}
        txt = f"Your change request \"{cr.title}\" was not approved. {b.note}"
    elif amt:
        k, p = "Your change request \"{t}\" was approved. Extra cost: {a}. Please accept or decline it in Approvals.", {"t": cr.title, "a": amt}
        txt = f"Your change request \"{cr.title}\" was approved. Extra cost: EGP {amt:,}. Please accept or decline it in Approvals."
    else:
        k, p = "Your change request \"{t}\" was approved at no extra cost.", {"t": cr.title}
        txt = f"Your change request \"{cr.title}\" was approved at no extra cost."
    notify(db, r.owner_id, r.unit_id, k, p)
    add_message(db, r, u.id, txt)
    r.status = "replied"
    if not r.first_reply_at:
        r.first_reply_at = now()
    staff_note(db, SALES, "Management {d} the change request on {v}: {t}.", {"d": b.decision, "v": r.unit_id, "t": cr.title})
    db.commit()
    return {"decision": cr.decision, "owner_answer": cr.owner_answer}


class ProjectIn(BaseModel):
    name: str = Field(..., examples=["Kandil Bay"]); city: str = Field(..., examples=["North Coast"])
    branch_name: str = Field(..., examples=["North Coast branch"]); branch_address: str = Field(..., examples=["Sidi Abdel Rahman"])
    start: date; delivery: date; latitude: float = 30.9; longitude: float = 28.9; types: list[str] = Field(..., examples=[["A", "B"]])


@router.post("/mgmt/projects", tags=["Management"], summary="Add a new project (only Management); the Chief Engineer and Sales are told")
def mgmt_project(b: ProjectIn, u=Depends(_req(MGMT)), db: Session = Depends(get_db)):
    if not b.types:
        raise HTTPException(400, "Choose at least one standard.")
    letters = "".join(ch for ch in b.name if ch.isalpha())[:2].upper() or "PR"
    n = (db.scalar(select(func.count()).select_from(M.Project)) or 0) + 1
    pid = f"{letters}{n}"
    bid = f"B{(db.scalar(select(func.count()).select_from(M.Branch)) or 0) + 1}"
    db.add(M.Branch(branch_id=bid, name=b.branch_name, address=b.branch_address, latitude=b.latitude, longitude=b.longitude))
    db.add(M.Project(project_id=pid, name=b.name, city=b.city, start_date=b.start, delivery_date=b.delivery, latitude=b.latitude, longitude=b.longitude, added_by=u.id))
    db.flush()
    db.add(M.ProjectBranch(project_id=pid, branch_id=bid, since=today()))
    for t in b.types:
        get_or_404(db, M.UnitType, t, "Standard")
        db.add(M.ProjectType(project_id=pid, type_id=t))
    staff_note(db, SALES, "New project {p} added. Units will appear in Units once the blueprint is entered.", {"p": b.name})
    staff_note(db, CHIEF, "Management added the project {p}. Enter its units in Project blueprints.", {"p": b.name})
    db.commit()
    return {"project_id": pid, "branch_id": bid}


class ApproveIn(BaseModel):
    role: str = Field(..., examples=["engineer"])


@router.post("/mgmt/staff/{emp}/approve", tags=["Management"], summary="Approve a staff access request and set the role")
def mgmt_approve(emp: str, b: ApproveIn, u=Depends(_req(MGMT)), db: Session = Depends(get_db)):
    s = get_or_404(db, M.Staff, emp, "Staff request")
    s.role_id, s.active, s.requested_on = b.role, True, None
    if b.role == ENG and not s.project_id:
        s.project_id = "TG"
    db.commit()
    return {"status": "approved"}


@router.post("/mgmt/staff/{emp}/reject", tags=["Management"], summary="Reject a staff access request")
def mgmt_reject(emp: str, u=Depends(_req(MGMT)), db: Session = Depends(get_db)):
    s = get_or_404(db, M.Staff, emp, "Staff request")
    if s.active:
        raise HTTPException(400, "This employee already has access.")
    db.delete(s); db.commit()
    return {"status": "rejected"}


@router.post("/mgmt/staff/{emp}/toggle", tags=["Management"], summary="Suspend or restore an employee's access")
def mgmt_toggle(emp: str, u=Depends(_req(MGMT)), db: Session = Depends(get_db)):
    s = get_or_404(db, M.Staff, emp, "Employee")
    if emp == u.id:
        raise HTTPException(400, "You can't suspend your own access.")
    s.active = not s.active
    if not s.active:
        s.requested_on = None
    db.commit()
    return {"active": s.active}
