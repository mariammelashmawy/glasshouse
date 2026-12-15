"""Builds the data the prototype's screens read (its `S` object), from the database, filtered by role.
Owners only receive their own units, payments, requests and notices; guests only Available units.
Passwords and access codes are never sent."""
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as M

CAIRO = ZoneInfo("Africa/Cairo")


def today() -> date:
    return datetime.now(CAIRO).date()


def ds(d):  # date -> "YYYY-MM-DD"
    return d.isoformat()[:10] if d else None


def ts(d):  # datetime -> "YYYY-MM-DD HH:MM"
    return d.strftime("%Y-%m-%d %H:%M") if d else None


# ids the screens pass back to the API (composite keys joined with |)
def ticket_id(r): return f"{r.owner_id}|{r.opened_at.isoformat()}"
def report_id(r): return f"{r.unit_id}|{r.seq}|{r.sent_at.isoformat()}"
def inst_id(i): return f"{i.contract_no}|{i.seq}"
def alert_id(d): return f"{d.unit_id}|{d.seq}|{d.detected_on.isoformat()}"


def build_state(db: Session, role: str, uid: str | None) -> dict:
    all_ = lambda m: db.scalars(select(m)).all()
    setting = lambda k, dflt=None: (db.get(M.Setting, k).value if db.get(M.Setting, k) else dflt)

    units = all_(M.Unit)
    contracts = {c.unit_id: c for c in all_(M.Contract)}
    ums = {}
    for m in db.scalars(select(M.UnitMilestone).order_by(M.UnitMilestone.unit_id, M.UnitMilestone.seq)):
        ums.setdefault(m.unit_id, []).append(m)
    if role == "owner":
        units = [u for u in units if u.owner_id == uid]
    elif role == "guest":
        units = [u for u in units if u.status == "available"]
    unit_ids = {u.unit_id for u in units}
    mine = lambda unit_id: unit_id in unit_ids

    villas = []
    for u in units:
        c = contracts.get(u.unit_id)
        villas.append({"id": u.unit_id, "contract": c.contract_no if c else _crm_contract(db, u.unit_id),
                       "project": u.project_id, "type": u.type_id, "eng": u.engineer_no, "owner": u.owner_id,
                       "ms": [m.status for m in ums.get(u.unit_id, [])], "cpct": u.current_pct, "start": ds(u.start_date),
                       "slip": u.slip_days, "planned": u.planned_pct, "delivery": ds(u.delivery_date),
                       "price": int(c.price if c else u.list_price or 0), "plan": c.plan_id if c else None,
                       "status": u.status, "branch": u.branch_id, "lat": u.latitude, "lng": u.longitude, "plot": u.plot_no})

    types = {}
    for t in all_(M.UnitType):
        sm = db.scalars(select(M.StandardMilestone).where(M.StandardMilestone.type_id == t.type_id).order_by(M.StandardMilestone.seq)).all()
        types[t.type_id] = {"name": t.name, "desc": t.description, "area": f"{t.area_m2} m²", "version": t.version,
                            "w": [m.weight_pct for m in sm], "dur": [m.months for m in sm], "names": [m.name for m in sm],
                            "specs": t.specs or []}

    pb = {}
    for x in all_(M.ProjectBranch):
        pb.setdefault(x.project_id, []).append(x.branch_id)
    pt = {}
    for x in all_(M.ProjectType):
        pt.setdefault(x.project_id, []).append(x.type_id)
    projects = [{"id": p.project_id, "name": p.name, "loc": p.city, "branches": pb.get(p.project_id, []),
                 "types": sorted(pt.get(p.project_id, [])), "start": ds(p.start_date), "delivery": ds(p.delivery_date),
                 "lat": p.latitude, "lng": p.longitude, "addedBy": p.added_by} for p in all_(M.Project)]
    branches = [{"id": b.branch_id, "name": b.name, "addr": b.address, "project": next((p for p, bs in pb.items() if b.branch_id in bs), None),
                 "lat": b.latitude, "lng": b.longitude} for b in all_(M.Branch)]

    plan_types = {}
    for x in all_(M.PlanType):
        plan_types.setdefault(x.plan_id, []).append(x.type_id)
    plans = [{"id": p.plan_id, "name": p.name, "down": p.down_pct, "years": p.years, "every": p.every_months,
              "max": p.max_installments, "grace": p.grace_days, "types": sorted(plan_types.get(p.plan_id, [])), "source": p.source}
             for p in all_(M.PaymentPlan)]

    staff_rows = all_(M.Staff)
    staff = [{"emp": s.employee_no, "name": s.name, "role": s.role_id, "branch": s.branch_id, "email": s.email, "phone": s.mobile,
              "project": s.project_id, "active": s.active, "face": s.face_enrolled, "last": ds(s.last_login)}
             for s in staff_rows if s.active or not s.requested_on]
    pending = [{"id": s.employee_no, "emp": s.employee_no, "name": s.name, "email": s.email, "role": s.role_id, "date": ds(s.requested_on)}
               for s in staff_rows if not s.active and s.requested_on] if role == "mgmt" else []

    owners = []
    for o in all_(M.Owner):
        if role == "owner" and o.owner_id != uid:
            continue
        if role == "guest":
            continue
        owners.append({"id": o.owner_id, "name": o.name, "nid": o.national_id, "phone": o.mobile, "email": o.email,
                       "active": o.active, "face": o.face_enrolled, "codeSent": ds(o.code_sent_on), "since": ds(o.since),
                       "last": ds(o.last_login), "onb": o.onboarding or {}})

    unit_of_contract = {c.contract_no: c for c in contracts.values()}
    inst = []
    for i in db.scalars(select(M.Installment).order_by(M.Installment.contract_no, M.Installment.seq)):
        c = unit_of_contract.get(i.contract_no)
        if not c or (role in ("owner", "guest") and not mine(c.unit_id)) or role == "guest":
            continue
        plan = next((p for p in plans if p["id"] == c.plan_id), None)
        inst.append({"id": inst_id(i), "owner": c.owner_id, "villa": c.unit_id, "n": i.seq, "of": plan["max"] if plan else None,
                     "due": ds(i.due_date), "amount": int(i.amount), "method": i.method, "chequeNo": i.cheque_no, "bank": i.bank,
                     "status": i.status, "paidOn": ds(i.received_on), "receipt": i.receipt_no, "sent": i.notices_sent or []})

    tickets, extras = [], []
    if role != "guest":
        for r in db.scalars(select(M.Request).order_by(M.Request.opened_at.desc())):
            if role == "owner" and r.owner_id != uid:
                continue
            msgs = db.scalars(select(M.Message).where(M.Message.owner_id == r.owner_id, M.Message.opened_at == r.opened_at).order_by(M.Message.sent_at)).all()
            cr = db.get(M.ChangeRequest, (r.owner_id, r.opened_at))
            tid = ticket_id(r)
            tickets.append({"id": tid, "owner": r.owner_id, "villa": r.unit_id, "type": r.type, "subject": r.subject,
                            "thread": [{"from": "owner" if m.sender_no == r.owner_id else "cs", "by": None if m.sender_no == r.owner_id else m.sender_no,
                                        "text": m.text, "time": ts(m.sent_at)} for m in msgs if not m.internal],
                            "fwd": [] if role == "owner" else [{"to": m.to_role, "text": m.text, "date": ds(m.sent_at), "by": m.sender_no} for m in msgs if m.internal],
                            "status": r.status, "date": ds(r.opened_at), "first": ds(r.first_reply_at), "closed": ds(r.closed_at),
                            "x": ("x:" + tid) if cr else None})
            if cr:
                first = next((m.text for m in msgs if m.sender_no == r.owner_id), "")
                extras.append({"id": "x:" + tid, "villa": r.unit_id, "owner": r.owner_id, "title": cr.title, "reason": first, "ticket": tid,
                               "date": ds(r.opened_at), "mgmt": cr.decision, "amount": int(cr.extra_cost) if cr.extra_cost is not None else None,
                               "note": cr.note, "decided": ds(cr.decided_on), "by": cr.decided_by, "cust": cr.owner_answer, "cdate": ds(cr.answered_on)})

    reports = []
    if role != "guest":
        for r in db.scalars(select(M.ProgressReport).order_by(M.ProgressReport.sent_at.desc())):
            if role == "owner" and (not mine(r.unit_id) or r.status != "confirmed"):
                continue
            photos = db.scalars(select(M.Photo).where(M.Photo.unit_id == r.unit_id, M.Photo.seq == r.seq, M.Photo.sent_at == r.sent_at).order_by(M.Photo.photo_no)).all()
            reports.append({"id": report_id(r), "villa": r.unit_id, "ms": r.seq, "kind": r.option, "pct": r.pct, "note": r.note,
                            "photos": [p.file_url for p in photos if p.file_url], "seals": [p.sha256 for p in photos],
                            "count": max(len(photos), 2), "date": ds(r.sent_at), "status": r.status, "by": r.engineer_no,
                            "confirmed": ds(r.reviewed_on) if r.status == "confirmed" else None, "comment": r.comment})

    alerts, delay_log = [], {}
    for d in db.scalars(select(M.Delay).order_by(M.Delay.detected_on)):
        if role in ("owner", "guest") and not mine(d.unit_id):
            continue
        if d.reason:
            alerts.append({"id": alert_id(d), "villa": d.unit_id, "ms": d.seq, "reason": d.reason, "days": d.extra_days or d.days_late,
                           "date": ds(d.detected_on), "status": "new", "by": d.reason_by})
        delay_log[f"{d.unit_id}:{d.seq}"] = {"date": ds(d.detected_on), "days": d.days_late, "told": bool(d.owner_notified_on)}

    compliance = {}
    for c in all_(M.Compliance):
        if role in ("owner", "guest") and not mine(c.unit_id):
            continue
        compliance.setdefault(c.unit_id, {})[f"{c.seq}.{c.check_no}"] = True
    for u in units:
        compliance.setdefault(u.unit_id, {})

    notices = []
    if role == "owner":
        notices = [{"to": n.owner_id, "villa": n.unit_id, "k": n.text, "p": n.params or {}, "date": ds(n.sent_at), "read": n.read}
                   for n in db.scalars(select(M.Notification).where(M.Notification.owner_id == uid).order_by(M.Notification.sent_at.desc()))]
    staff_notes = []
    if role not in ("owner", "guest"):
        staff_notes = [{"to": n.to, "k": n.text, "p": n.params or {}, "date": ds(n.sent_on)}
                       for n in db.scalars(select(M.StaffNote).order_by(M.StaffNote.id.desc())) if n.to in (role, uid)]

    surveys = []
    for s in db.scalars(select(M.Survey).order_by(M.Survey.answered_at)):
        if role == "guest" or (role == "owner" and s.owner_id != uid):
            continue
        surveys.append({"id": f"{s.survey_id}|{s.answered_at.isoformat()}", "owner": s.owner_id, "villa": s.unit_id, "ms": s.seq,
                        "score": s.score, "comment": s.comment or "", "date": ds(s.answered_at), "followed": bool(s.followed_up_by)})
    survey_due = [x for x in setting("survey_due", []) if role != "owner" or x["owner"] == uid] if role != "guest" else []
    survey_due = [{"owner": x["owner"], "villa": x["unit"], "ms": x["seq"]} for x in survey_due]

    chief_chat = []
    if role in ("engineer", "chief"):
        chief_chat = [{"eng": c.engineer_no, "from": c.sender, "kind": c.kind, "text": c.text, "dur": c.duration, "time": ts(c.sent_at)}
                      for c in db.scalars(select(M.ChiefChat).order_by(M.ChiefChat.sent_at)) if role == "chief" or c.engineer_no == uid]

    crm = []
    if role in ("sales", "mgmt"):
        crm = [{"id": c.crm_id, "name": c.name, "nid": c.national_id, "phone": c.mobile, "email": c.email, "villa": c.unit_id,
                "contract": c.contract_no, "signed": ds(c.signed_on)} for c in all_(M.CrmContract)]

    return {"today": ds(today()), "seq": 0, "projects": projects, "branches": branches, "integration": setting("integration", {}),
            "company": setting("company", {}), "plans": plans, "types": types, "staff": staff, "pendingStaff": pending,
            "villas": villas, "owners": owners, "crm": crm, "inst": inst, "notices": notices, "staffNotes": staff_notes,
            "reports": reports, "extras": extras, "tickets": tickets, "alerts": alerts, "delayLog": delay_log,
            "chiefChat": chief_chat, "compliance": compliance, "surveys": surveys, "surveyDue": survey_due,
            "scheduled": setting("scheduled", []), "messages": [], "complaints": []}


def _crm_contract(db, unit_id):
    c = db.scalar(select(M.CrmContract).where(M.CrmContract.unit_id == unit_id))
    return c.contract_no if c else None
