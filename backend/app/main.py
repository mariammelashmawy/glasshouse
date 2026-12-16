"""Glasshouse API. Interactive documentation (Swagger) is served at /docs."""
import os
from datetime import date, datetime

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from . import models as M
from .db import get_db, reset_database, engine
from .security import check_secret, hash_secret, make_token, read_token
from .state import today
from .mfa import pending_token, router as mfa_router

TAGS = [
    {"name": "Health", "description": "Is the API up and connected to the database?"},
    {"name": "Auth", "description": "One login for everyone: the account decides the role. Owners sign up only with the access code from Sales; employees request access and Management approves."},
    {"name": "State", "description": "Read the data each screen shows. The server filters it by role: an owner never receives another owner's data."},
    {"name": "Owner", "description": "Customer (property owner): Contact company, approvals of extra costs, milestone ratings."},
    {"name": "Sales", "description": "New owners and access codes, owner accounts, customer inbox, payment terms, satisfaction."},
    {"name": "Engineer on site", "description": "Progress reports with sealed photos, delay reasons, chat with the Chief Engineer."},
    {"name": "Chief Engineer", "description": "Review reports, standards (milestones, weights, months), quality checks, project blueprints."},
    {"name": "Finance", "description": "Track installments and cheques. Finance only tracks; Sales sets the terms."},
    {"name": "Management", "description": "Projects, change requests, staff access."},
    {"name": "Admin", "description": "Reset the demo data (Management only)."},
]
app = FastAPI(title="Glasshouse API", version="1.0.0",
              description="Backend of **Glasshouse**, the construction-progress system for Kandil Properties (MOIS 4202 final project).\n\n"
                          "How to try it (login has two steps, like the app):\n\n"
                          "1. **Auth → POST /auth/login**: *Try it out* with a demo account, e.g. `MD-001` / `Glass#2026`. Copy the `token`, press **Authorize** at the top and paste it.\n"
                          "2. **POST /auth/second-step/code/send**: *Execute*. Demo accounts get the code back as `demo_code` (real users get it by email). Copy `demo_code` and `challenge_token`.\n"
                          "3. **POST /auth/second-step/code/verify** with them. Copy the new `token`, press **Authorize** again (Logout, then paste it).\n\n"
                          "Every protected endpoint then runs as that user, with that user's permissions. In the app itself, the second step is Face ID (a passkey) or the emailed code.",
              openapi_tags=TAGS)
@app.on_event("startup")
def _startup():
    """Create the tables and load the demo data the first time the API starts on an empty database."""
    from .models import Base
    from .db import SessionLocal
    with SessionLocal() as db:
        if engine.dialect.name == "postgresql":  # only one starting instance creates and fills the database
            db.execute(text("select pg_advisory_xact_lock(4202)"))
        Base.metadata.create_all(db.connection())
        if not db.get(M.Setting, "seeded_on"):
            from .seed import seed
            seed(db)
        db.commit()


app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
                   allow_methods=["*"], allow_headers=["*"])


# ---------- who is calling ----------
class User(BaseModel):
    id: str
    role: str
    name: str


def current_user(authorization: str = Header(None, description="Bearer token from /auth/login"), db: Session = Depends(get_db)) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Log in first: send the token from /auth/login as 'Bearer <token>'.")
    try:
        data = read_token(authorization.split(" ", 1)[1])
    except Exception:
        raise HTTPException(401, "Your session expired or the token is not valid. Please log in again.")
    if data.get("stage") == "second-step":
        raise HTTPException(401, "Finish the second login step first (Face ID or the emailed code): see Auth → /auth/second-step.")
    if data["role"] == "owner":
        o = db.get(M.Owner, data["sub"])
        if not o or not o.active:
            raise HTTPException(401, "This owner account is not active.")
        return User(id=o.owner_id, role="owner", name=o.name)
    s = db.get(M.Staff, data["sub"])
    if not s or not s.active:
        raise HTTPException(401, "This employee account is not active.")
    return User(id=s.employee_no, role=s.role_id, name=s.name)


def require(*roles):
    def dep(u: User = Depends(current_user)):
        if u.role not in roles:
            raise HTTPException(403, f"Only {', '.join(roles)} can do this.")
        return u
    return dep


# ---------- Health ----------
@app.get("/health", tags=["Health"], summary="API and database status")
def health(db: Session = Depends(get_db)):
    db.execute(text("select 1"))
    seeded = db.get(M.Setting, "seeded_on")
    return {"api": "up", "database": "connected", "engine": engine.dialect.name, "demo_data_loaded_on": seeded.value if seeded else None,
            "today": str(today())}


# ---------- Auth ----------
class LoginIn(BaseModel):
    login: str = Field(..., examples=["OWN-1047"], description="Owner ID, national ID, employee ID or email")
    password: str = Field(..., examples=["Omar#2026"])


class LoginOut(BaseModel):
    token: str
    role: str
    id: str
    name: str
    face_id_set_up: bool


@app.post("/auth/login", tags=["Auth"], response_model=LoginOut, summary="Log in (one login for all user types)")
def login(body: LoginIn, db: Session = Depends(get_db)):
    key = body.login.strip()
    o = db.scalar(select(M.Owner).where((M.Owner.owner_id == key.upper()) | (M.Owner.national_id == key) | (M.Owner.email == key.lower())))
    if o:
        if not o.active:
            raise HTTPException(403, "This account is not active yet. Press Sign up → New property owner and enter your access code.")
        if not check_secret(body.password, o.password_hash):
            raise HTTPException(401, "The ID or password is not correct.")
        o.last_login = today(); db.commit()
        return LoginOut(token=pending_token(o.owner_id, "owner"), role="owner", id=o.owner_id, name=o.name, face_id_set_up=o.face_enrolled)
    s = db.scalar(select(M.Staff).where((M.Staff.employee_no == key.upper()) | (M.Staff.email == key.lower())))
    if s:
        if not s.active:
            raise HTTPException(403, "Your access request is waiting for approval by Management.")
        if not check_secret(body.password, s.password_hash):
            raise HTTPException(401, "The ID or password is not correct.")
        s.last_login = today(); db.commit()
        return LoginOut(token=pending_token(s.employee_no, s.role_id), role=s.role_id, id=s.employee_no, name=s.name, face_id_set_up=s.face_enrolled)
    raise HTTPException(401, "The ID or password is not correct.")


@app.get("/auth/me", tags=["Auth"], summary="Who am I?")
def me(u: User = Depends(current_user)):
    return u


class CodeCheckIn(BaseModel):
    owner_id: str = Field(..., examples=["OWN-1071"])
    access_code: str = Field(..., examples=["660431"])


CODE_DAYS = 30


def _check_code(db, owner_id, code):
    o = db.get(M.Owner, owner_id.strip().upper())
    if not o or o.active:
        raise HTTPException(400, "This owner ID has no waiting access code. If you already have an account, log in.")
    if not o.code_sent_on or (today() - o.code_sent_on).days > CODE_DAYS:
        raise HTTPException(400, "This access code expired (codes last 1 month). Ask Sales to send you a new one.")
    if not check_secret(code.strip(), o.access_code_hash):
        raise HTTPException(400, "The access code is not correct.")
    return o


@app.post("/auth/signup/check-code", tags=["Auth"], summary="Sign up, step 1: owner ID + access code from Sales")
def signup_check(body: CodeCheckIn, db: Session = Depends(get_db)):
    o = _check_code(db, body.owner_id, body.access_code)
    units = db.scalars(select(M.Unit).where(M.Unit.owner_id == o.owner_id)).all()
    return {"owner_id": o.owner_id, "name": o.name, "email": o.email, "mobile": o.mobile,
            "units": [{"unit": u.unit_id, "project": u.project_id, "branch": u.branch_id,
                       "contract": db.scalar(select(M.Contract.contract_no).where(M.Contract.unit_id == u.unit_id))} for u in units]}


class SignupIn(CodeCheckIn):
    national_id: str = Field(..., examples=["28909090105678"])
    password: str = Field(..., min_length=8, examples=["Khaled#2026"])


@app.post("/auth/signup/complete", tags=["Auth"], response_model=LoginOut, summary="Sign up, step 2: confirm national ID and set the password")
def signup_complete(body: SignupIn, db: Session = Depends(get_db)):
    o = _check_code(db, body.owner_id, body.access_code)
    if body.national_id.strip() != o.national_id:
        raise HTTPException(400, "The national ID does not match the one Sales entered. Please check it or contact Sales.")
    o.password_hash = hash_secret(body.password)
    o.active, o.access_code_hash, o.last_login = True, None, today()
    o.onboarding = {**(o.onboarding or {}), "first": True}
    db.commit()
    return LoginOut(token=pending_token(o.owner_id, "owner"), role="owner", id=o.owner_id, name=o.name, face_id_set_up=False)


class StaffRequestIn(BaseModel):
    employee_no: str = Field(..., examples=["ENG-330"])
    name: str = Field(..., examples=["Eng. Sara Nabil"])
    email: str = Field(..., examples=["sara.nabil@kandil.com"])
    role: str = Field(..., examples=["engineer"], description="sales | engineer | chief | finance | mgmt")
    password: str = Field(..., min_length=8)


@app.post("/auth/staff-request", tags=["Auth"], summary="Kandil employee asks for access (Management approves)")
def staff_request(body: StaffRequestIn, db: Session = Depends(get_db)):
    if body.role not in ("sales", "engineer", "chief", "finance", "mgmt"):
        raise HTTPException(400, "Unknown role.")
    if db.get(M.Staff, body.employee_no.upper()) or db.scalar(select(M.Staff).where(M.Staff.email == body.email.lower())):
        raise HTTPException(400, "An account with this employee ID or email already exists.")
    db.add(M.Staff(employee_no=body.employee_no.upper(), name=body.name, email=body.email.lower(), role_id=body.role,
                   password_hash=hash_secret(body.password), active=False, requested_on=today()))
    db.add(M.StaffNote(to="mgmt", text="New staff registration waiting for approval: {n}.", params={"n": body.name}, sent_on=today()))
    db.commit()
    return {"status": "waiting for Management approval"}


# ---------- State (what the screens read) ----------
@app.get("/state", tags=["State"], summary="Everything the logged-in user's screens show, filtered by role")
def state(u: User = Depends(current_user), db: Session = Depends(get_db)):
    """Owners receive only their own units, payments, requests and notices. Staff receive the company data their screens need.
    Passwords and access codes are never included."""
    from .actions import auto_jobs
    from .state import build_state
    auto_jobs(db)
    return build_state(db, u.role, u.id)


@app.get("/state/guest", tags=["State"], summary="What a prospective buyer (guest, no account) can see: Available units only")
def state_guest(db: Session = Depends(get_db)):
    from .state import build_state
    return build_state(db, "guest", None)


# ---------- Daily job (Vercel cron, 06:00 Cairo) ----------
@app.get("/cron/daily", include_in_schema=False)
def cron_daily(authorization: str = Header(None)):
    if os.environ.get("CRON_SECRET") and authorization != f"Bearer {os.environ['CRON_SECRET']}":
        raise HTTPException(401, "Not allowed")
    from .actions import auto_jobs
    from .db import SessionLocal
    with SessionLocal() as db:
        auto_jobs(db, force=True)
    return {"status": "ok"}


# ---------- Admin ----------
@app.post("/admin/reset-demo", tags=["Admin"], summary="Restore the demo data, re-dated to today")
def reset_demo(u: User = Depends(require("mgmt")), db: Session = Depends(get_db)):
    db.close()  # release this request's own read of the staff table, or dropping it would wait for ourselves
    reset_database()
    return {"status": "demo data restored", "today": str(today())}


from .actions import router as actions_router  # noqa: E402
app.include_router(mfa_router)
app.include_router(actions_router)
from .dbviewer import router as dbviewer_router  # noqa: E402
app.include_router(dbviewer_router)

# The app itself (the prototype's screens + the API layer), served from the same site as the API.
import pathlib  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
_public = pathlib.Path(__file__).resolve().parents[1] / "public"
if _public.exists():
    app.mount("/", StaticFiles(directory=_public, html=True), name="app")
