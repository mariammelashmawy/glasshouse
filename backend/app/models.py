"""Glasshouse database: the 27 entities of the write-up's ERD (section 5), with its composite keys,
plus a few supporting tables the prototype's screens need (marked SUPPORT)."""
from sqlalchemy import (Boolean, Column, Date, DateTime, Float, ForeignKey, ForeignKeyConstraint, Integer,
                        Numeric, String, Text, UniqueConstraint, JSON)
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


# ---------- Projects and branches ----------
class Branch(Base):
    __tablename__ = "branch"
    branch_id = Column(String(10), primary_key=True)
    name = Column(String(120), nullable=False)
    address = Column(String(200))
    latitude = Column(Float)
    longitude = Column(Float)


class Project(Base):
    __tablename__ = "project"
    project_id = Column(String(10), primary_key=True)
    name = Column(String(120), nullable=False)
    city = Column(String(120))
    start_date = Column(Date)
    delivery_date = Column(Date)
    latitude = Column(Float)
    longitude = Column(Float)
    added_by = Column(String(20), ForeignKey("staff.employee_no"))


class ProjectBranch(Base):
    __tablename__ = "project_branch"
    project_id = Column(String(10), ForeignKey("project.project_id"), primary_key=True)
    branch_id = Column(String(10), ForeignKey("branch.branch_id"), primary_key=True)
    since = Column(Date)


# ---------- Engineering and progress ----------
class UnitType(Base):
    __tablename__ = "unit_type"
    type_id = Column(String(10), primary_key=True)
    name = Column(String(80), nullable=False)
    description = Column(String(200))
    area_m2 = Column(Integer)
    version = Column(Integer, default=1)
    specs = Column(JSON, default=list)  # list of spec lines shown in Standards


class ProjectType(Base):
    __tablename__ = "project_type"
    project_id = Column(String(10), ForeignKey("project.project_id"), primary_key=True)
    type_id = Column(String(10), ForeignKey("unit_type.type_id"), primary_key=True)


class StandardMilestone(Base):
    __tablename__ = "standard_milestone"
    type_id = Column(String(10), ForeignKey("unit_type.type_id"), primary_key=True)
    seq = Column(Integer, primary_key=True)  # 0..9
    name = Column(String(80), nullable=False)
    weight_pct = Column(Integer, nullable=False)
    months = Column(Integer, nullable=False)


class CheckItem(Base):
    __tablename__ = "check_item"
    type_id = Column(String(10), primary_key=True)
    seq = Column(Integer, primary_key=True)
    check_no = Column(Integer, primary_key=True)
    text = Column(String(200), nullable=False)
    __table_args__ = (ForeignKeyConstraint(["type_id", "seq"], ["standard_milestone.type_id", "standard_milestone.seq"]),)


class Unit(Base):
    __tablename__ = "unit"
    unit_id = Column(String(20), primary_key=True)
    project_id = Column(String(10), ForeignKey("project.project_id"), nullable=False)
    type_id = Column(String(10), ForeignKey("unit_type.type_id"), nullable=False)
    owner_id = Column(String(20), ForeignKey("owner.owner_id"))
    engineer_no = Column(String(20), ForeignKey("staff.employee_no"))
    branch_id = Column(String(10), ForeignKey("branch.branch_id"))
    plot_no = Column(String(20))
    status = Column(String(12), default="available")  # available | sold
    start_date = Column(Date)
    delivery_date = Column(Date)
    latitude = Column(Float)
    longitude = Column(Float)
    list_price = Column(Numeric(14, 0))
    current_pct = Column(Integer, default=0)  # % done of the current milestone (last confirmed report)
    slip_days = Column(Integer, default=0)    # demo: how far behind plan the unit runs
    planned_pct = Column(Integer, default=0)


class UnitMilestone(Base):
    __tablename__ = "unit_milestone"
    unit_id = Column(String(20), ForeignKey("unit.unit_id"), primary_key=True)
    type_id = Column(String(10), primary_key=True)
    seq = Column(Integer, primary_key=True)
    planned_start = Column(Date)
    planned_date = Column(Date)  # planned end
    status = Column(String(12), default="todo")  # todo | progress | review | done
    pct_done = Column(Integer, default=0)
    actual_start = Column(Date)
    actual_end = Column(Date)
    __table_args__ = (ForeignKeyConstraint(["type_id", "seq"], ["standard_milestone.type_id", "standard_milestone.seq"]),)


class Compliance(Base):
    __tablename__ = "compliance"
    unit_id = Column(String(20), primary_key=True)
    type_id = Column(String(10), primary_key=True)
    seq = Column(Integer, primary_key=True)
    check_no = Column(Integer, primary_key=True)
    ticked_by = Column(String(20), ForeignKey("staff.employee_no"))
    ticked_on = Column(Date)
    __table_args__ = (
        ForeignKeyConstraint(["unit_id", "type_id", "seq"], ["unit_milestone.unit_id", "unit_milestone.type_id", "unit_milestone.seq"]),
        ForeignKeyConstraint(["type_id", "seq", "check_no"], ["check_item.type_id", "check_item.seq", "check_item.check_no"]),
    )


class ProgressReport(Base):
    __tablename__ = "progress_report"
    unit_id = Column(String(20), primary_key=True)
    type_id = Column(String(10), primary_key=True)
    seq = Column(Integer, primary_key=True)
    sent_at = Column(DateTime, primary_key=True)
    engineer_no = Column(String(20), ForeignKey("staff.employee_no"))
    option = Column(String(20))  # started | quarter | half | three_quarters | complete (or update/complete)
    pct = Column(Integer)
    note = Column(Text)
    status = Column(String(12), default="review")  # review | confirmed | returned
    reviewed_by = Column(String(20), ForeignKey("staff.employee_no"))
    reviewed_on = Column(Date)
    comment = Column(Text)
    checks_done = Column(JSON, default=list)  # quality checks of the stage the engineer ticked (check_no list)
    std_version = Column(Integer)  # version of the unit-type standard the report was made against
    __table_args__ = (ForeignKeyConstraint(["unit_id", "type_id", "seq"], ["unit_milestone.unit_id", "unit_milestone.type_id", "unit_milestone.seq"]),)


class Photo(Base):
    __tablename__ = "photo"
    unit_id = Column(String(20), primary_key=True)
    type_id = Column(String(10), primary_key=True)
    seq = Column(Integer, primary_key=True)
    sent_at = Column(DateTime, primary_key=True)
    photo_no = Column(Integer, primary_key=True)
    file_url = Column(String(400))
    taken_at = Column(DateTime)
    latitude = Column(Float)
    longitude = Column(Float)
    sha256 = Column(String(64))
    __table_args__ = (ForeignKeyConstraint(["unit_id", "type_id", "seq", "sent_at"],
                                           ["progress_report.unit_id", "progress_report.type_id", "progress_report.seq", "progress_report.sent_at"]),)


class SiteCapture(Base):
    __tablename__ = "site_capture"
    project_id = Column(String(10), ForeignKey("project.project_id"), primary_key=True)
    captured_at = Column(DateTime, primary_key=True)
    kind = Column(String(10), primary_key=True)  # 360 | drone
    unit_id = Column(String(20), ForeignKey("unit.unit_id"))
    captured_by = Column(String(20), ForeignKey("staff.employee_no"))
    file_url = Column(String(400))


class Delay(Base):
    __tablename__ = "delay"
    unit_id = Column(String(20), primary_key=True)
    type_id = Column(String(10), primary_key=True)
    seq = Column(Integer, primary_key=True)
    detected_on = Column(Date, primary_key=True)
    days_late = Column(Integer, default=0)
    reason = Column(String(60))
    extra_days = Column(Integer)
    reason_by = Column(String(20), ForeignKey("staff.employee_no"))
    owner_notified_on = Column(Date)
    __table_args__ = (ForeignKeyConstraint(["unit_id", "type_id", "seq"], ["unit_milestone.unit_id", "unit_milestone.type_id", "unit_milestone.seq"]),)


class Survey(Base):
    __tablename__ = "survey"
    survey_id = Column(Integer, primary_key=True)
    answered_at = Column(DateTime, primary_key=True)
    unit_id = Column(String(20))
    type_id = Column(String(10))
    seq = Column(Integer)
    owner_id = Column(String(20), ForeignKey("owner.owner_id"))
    score = Column(Integer)
    comment = Column(Text)
    followed_up_by = Column(String(20), ForeignKey("staff.employee_no"))
    __table_args__ = (ForeignKeyConstraint(["unit_id", "type_id", "seq"], ["unit_milestone.unit_id", "unit_milestone.type_id", "unit_milestone.seq"]),)


# ---------- Owners, contracts and payment terms ----------
class Owner(Base):
    __tablename__ = "owner"
    owner_id = Column(String(20), primary_key=True)
    national_id = Column(String(14), unique=True, nullable=False)
    name = Column(String(120), nullable=False)
    mobile = Column(String(20))
    email = Column(String(160))
    language = Column(String(2), default="en")
    password_hash = Column(String(100))
    face_enrolled = Column(Boolean, default=False)
    access_code_hash = Column(String(100))
    code_sent_on = Column(Date)
    active = Column(Boolean, default=False)
    since = Column(Date)
    last_login = Column(Date)
    onboarding = Column(JSON, default=dict)  # welcome call, walkthrough, first login, Face ID


class PaymentPlan(Base):
    __tablename__ = "payment_plan"
    plan_id = Column(String(10), primary_key=True)
    name = Column(String(80), nullable=False)
    down_pct = Column(Integer)
    years = Column(Integer)
    every_months = Column(Integer)
    grace_days = Column(Integer)
    max_installments = Column(Integer)
    source = Column(String(12), default="glasshouse")  # glasshouse | erp


class PlanType(Base):
    __tablename__ = "plan_type"
    plan_id = Column(String(10), ForeignKey("payment_plan.plan_id"), primary_key=True)
    type_id = Column(String(10), ForeignKey("unit_type.type_id"), primary_key=True)


class Contract(Base):
    __tablename__ = "contract"
    contract_no = Column(String(20), primary_key=True)
    unit_id = Column(String(20), ForeignKey("unit.unit_id"), unique=True, nullable=False)
    owner_id = Column(String(20), ForeignKey("owner.owner_id"), nullable=False)
    plan_id = Column(String(10), ForeignKey("payment_plan.plan_id"))
    price = Column(Numeric(14, 0))
    signed_on = Column(Date)
    added_by = Column(String(20), ForeignKey("staff.employee_no"))
    source = Column(String(12), default="glasshouse")  # crm | glasshouse


# ---------- Finance ----------
class Installment(Base):
    __tablename__ = "installment"
    contract_no = Column(String(20), ForeignKey("contract.contract_no"), primary_key=True)
    seq = Column(Integer, primary_key=True)
    due_date = Column(Date, nullable=False)
    amount = Column(Numeric(14, 0), nullable=False)
    method = Column(String(10))  # cheque | transfer
    bank = Column(String(80))
    cheque_no = Column(String(20))
    status = Column(String(12), default="due")  # due | paid | notcovered
    received_on = Column(Date)
    receipt_no = Column(String(20))
    recorded_by = Column(String(20), ForeignKey("staff.employee_no"))
    notices_sent = Column(JSON, default=list)  # ["30","5", ...]


# ---------- Owner contact and notifications ----------
class Request(Base):
    __tablename__ = "request"
    owner_id = Column(String(20), ForeignKey("owner.owner_id"), primary_key=True)
    opened_at = Column(DateTime, primary_key=True)
    unit_id = Column(String(20), ForeignKey("unit.unit_id"))
    type = Column(String(12))  # question | complaint | change
    subject = Column(String(200))
    status = Column(String(12), default="open")  # open | replied | closed
    first_reply_at = Column(DateTime)
    closed_at = Column(DateTime)


class Message(Base):
    __tablename__ = "message"
    owner_id = Column(String(20), primary_key=True)
    opened_at = Column(DateTime, primary_key=True)
    sent_at = Column(DateTime, primary_key=True)
    sender_no = Column(String(20))  # owner id or employee no
    text = Column(Text)
    internal = Column(Boolean, default=False)
    to_role = Column(String(12))
    __table_args__ = (ForeignKeyConstraint(["owner_id", "opened_at"], ["request.owner_id", "request.opened_at"]),)


class ChangeRequest(Base):
    __tablename__ = "change_request"
    owner_id = Column(String(20), primary_key=True)
    opened_at = Column(DateTime, primary_key=True)
    title = Column(String(200))
    decision = Column(String(12), default="pending")  # pending | approved | rejected
    extra_cost = Column(Numeric(14, 0))
    note = Column(Text)
    decided_by = Column(String(20), ForeignKey("staff.employee_no"))
    decided_on = Column(Date)
    owner_answer = Column(String(12), default="na")  # na | pending | approved | rejected
    answered_on = Column(Date)
    sent_to_owner_on = Column(Date)  # Sales passes Management's decision to the owner (Sales is the link to owners)
    __table_args__ = (ForeignKeyConstraint(["owner_id", "opened_at"], ["request.owner_id", "request.opened_at"]),)


class Notification(Base):
    __tablename__ = "notification"
    owner_id = Column(String(20), ForeignKey("owner.owner_id"), primary_key=True)
    sent_at = Column(DateTime, primary_key=True)
    kind = Column(String(30), primary_key=True)
    unit_id = Column(String(20), ForeignKey("unit.unit_id"))
    text = Column(Text)        # message key (translated on screen)
    params = Column(JSON, default=dict)
    channels = Column(String(40), default="app")
    read = Column(Boolean, default=False)


# ---------- Staff and access ----------
class Role(Base):
    __tablename__ = "role"
    role_id = Column(String(10), primary_key=True)  # owner | sales | engineer | chief | finance | mgmt
    name_en = Column(String(40))
    name_ar = Column(String(40))


class RolePermission(Base):
    __tablename__ = "role_permission"
    role_id = Column(String(10), ForeignKey("role.role_id"), primary_key=True)
    module = Column(String(40), primary_key=True)
    level = Column(String(10))  # full | view | own | none


class Staff(Base):
    __tablename__ = "staff"
    employee_no = Column(String(20), primary_key=True)
    name = Column(String(120), nullable=False)
    email = Column(String(160), unique=True)
    mobile = Column(String(20))
    role_id = Column(String(10), ForeignKey("role.role_id"))
    branch_id = Column(String(10), ForeignKey("branch.branch_id"))
    project_id = Column(String(10))  # engineer's site
    password_hash = Column(String(100))
    face_enrolled = Column(Boolean, default=False)
    active = Column(Boolean, default=True)
    requested_on = Column(Date)  # staff access requests waiting for Management
    last_login = Column(Date)


# ---------- SUPPORT tables (not entities of the ERD; needed by the prototype's screens) ----------
class CrmContract(Base):
    """SUPPORT: signed contracts read from Kandil's CRM, waiting in Sales > New owners."""
    __tablename__ = "crm_contract"
    crm_id = Column(String(20), primary_key=True)
    name = Column(String(120))
    national_id = Column(String(14))
    mobile = Column(String(20))
    email = Column(String(160))
    unit_id = Column(String(20), ForeignKey("unit.unit_id"))
    contract_no = Column(String(20))
    signed_on = Column(Date)
    imported_at = Column(DateTime)
    code_hash = Column(String(100))  # code Sales gives an existing owner to add this unit to their account


class StaffNote(Base):
    """SUPPORT: notices to staff (to a role or one employee)."""
    __tablename__ = "staff_note"
    id = Column(Integer, primary_key=True, autoincrement=True)
    to = Column(String(20))
    text = Column(Text)
    params = Column(JSON, default=dict)
    sent_on = Column(Date)


class ChiefChat(Base):
    """SUPPORT: messages and calls between the Chief Engineer and each site engineer."""
    __tablename__ = "chief_chat"
    id = Column(Integer, primary_key=True, autoincrement=True)
    engineer_no = Column(String(20), ForeignKey("staff.employee_no"))
    sender = Column(String(10))  # engineer | chief
    kind = Column(String(6), default="text")
    text = Column(Text)
    duration = Column(String(20))
    sent_at = Column(DateTime)


class Passkey(Base):
    """SUPPORT: Face ID / fingerprint passkeys (WebAuthn credentials). The face never leaves the phone."""
    __tablename__ = "passkey"
    credential_id = Column(String(400), primary_key=True)
    user_id = Column(String(20), nullable=False)  # owner id or employee no
    public_key = Column(Text, nullable=False)
    sign_count = Column(Integer, default=0)
    created_on = Column(Date)


class Outbox(Base):
    """SUPPORT: every email and SMS Glasshouse sent (email is real through Brevo; SMS is simulated)."""
    __tablename__ = "outbox"
    id = Column(Integer, primary_key=True, autoincrement=True)
    channel = Column(String(6))  # email | sms
    to_addr = Column(String(160))
    subject = Column(String(200))
    body = Column(Text)
    status = Column(String(60))  # sent | simulated | failed | skipped (example.com)
    sent_at = Column(DateTime)


class Setting(Base):
    """SUPPORT: company settings (bank account shown to owners, CRM/ERP connection, migration log)."""
    __tablename__ = "setting"
    key = Column(String(40), primary_key=True)
    value = Column(JSON)
