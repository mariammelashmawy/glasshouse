"""Second login step (the prototype's Face ID screen), made real:
- Face ID / Touch ID / fingerprint through passkeys (WebAuthn). The face never leaves the phone; the server only keeps a public key.
- Or a one-time 6-digit code sent by email ("Can't use Face ID? Use a code instead").
After the password, /auth/login gives only a short 'second step' token; these endpoints exchange it for the full session token."""
import base64
import hashlib
import json
import os
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session
from webauthn import (generate_authentication_options, generate_registration_options, options_to_json,
                      verify_authentication_response, verify_registration_response)
from webauthn.helpers.structs import (AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor, ResidentKeyRequirement,
                                      UserVerificationRequirement)

from . import models as M
from .db import get_db
from .security import SECRET, make_token
from .state import today

router = APIRouter(prefix="/auth/second-step", tags=["Auth"])
DEMO_DOMAINS = ("@example.com", "@kandil.com")  # seeded demo accounts: the code is shown on screen instead of emailed


def pending_token(user_id, role):
    exp = datetime.now(timezone.utc) + timedelta(minutes=10)
    return jwt.encode({"sub": user_id, "role": role, "stage": "second-step", "exp": exp}, SECRET, algorithm="HS256")


def read_pending(authorization: str = Header(None)):
    try:
        d = jwt.decode((authorization or "").split(" ", 1)[1], SECRET, algorithms=["HS256"])
    except Exception:
        raise HTTPException(401, "Log in with your password first.")
    if d.get("stage") != "second-step":
        raise HTTPException(401, "Log in with your password first.")
    return d


def _chal(kind, sub, data):
    exp = datetime.now(timezone.utc) + timedelta(minutes=5)
    return jwt.encode({"k": kind, "sub": sub, "d": data, "exp": exp}, SECRET, algorithm="HS256")


def _read_chal(tok, kind, sub):
    try:
        d = jwt.decode(tok, SECRET, algorithms=["HS256"])
    except Exception:
        raise HTTPException(400, "This step expired. Please try again.")
    if d["k"] != kind or d["sub"] != sub:
        raise HTTPException(400, "This step does not belong to your login.")
    return d["d"]


def _rp(request: Request):
    origin = request.headers.get("origin") or os.environ.get("APP_URL", "http://localhost:8077")
    return urlparse(origin).hostname, origin


def _user(db, sub, role):
    return db.get(M.Owner, sub) if role == "owner" else db.get(M.Staff, sub)


def _finish(db, p, method):
    u = _user(db, p["sub"], p["role"])
    u.face_enrolled = u.face_enrolled or method == "passkey"
    if p["role"] == "owner":
        u.onboarding = {**(u.onboarding or {}), "face": bool(u.face_enrolled)}
    db.commit()
    return {"token": make_token(p["sub"], p["role"]), "role": p["role"], "id": p["sub"], "name": u.name, "method": method}


b64 = lambda b: base64.urlsafe_b64encode(b).decode().rstrip("=")
unb64 = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


@router.get("/status", summary="Second step: does this account have Face ID (a passkey) set up?")
def status(p=Depends(read_pending), db: Session = Depends(get_db)):
    has = db.scalar(select(M.Passkey).where(M.Passkey.user_id == p["sub"])) is not None
    return {"has_passkey": has}


@router.post("/passkey/options", summary="Second step: start Face ID (sign in with a passkey, or set one up the first time)")
def passkey_options(request: Request, p=Depends(read_pending), db: Session = Depends(get_db)):
    rp_id, _ = _rp(request)
    keys = db.scalars(select(M.Passkey).where(M.Passkey.user_id == p["sub"])).all()
    if keys:
        o = generate_authentication_options(rp_id=rp_id, allow_credentials=[PublicKeyCredentialDescriptor(id=unb64(k.credential_id)) for k in keys],
                                            user_verification=UserVerificationRequirement.REQUIRED)
        mode = "login"
    else:
        u = _user(db, p["sub"], p["role"])
        o = generate_registration_options(rp_id=rp_id, rp_name="Glasshouse – Kandil Properties", user_id=p["sub"].encode(), user_name=p["sub"],
                                          user_display_name=u.name, authenticator_selection=AuthenticatorSelectionCriteria(
                                              resident_key=ResidentKeyRequirement.PREFERRED, user_verification=UserVerificationRequirement.REQUIRED))
        mode = "register"
    return {"mode": mode, "options": json.loads(options_to_json(o)), "challenge_token": _chal(mode, p["sub"], b64(o.challenge))}


class PasskeyIn(BaseModel):
    credential: dict
    challenge_token: str


@router.post("/passkey/verify", summary="Second step: finish Face ID; returns the full session token")
def passkey_verify(b: PasskeyIn, request: Request, p=Depends(read_pending), db: Session = Depends(get_db)):
    rp_id, origin = _rp(request)
    try:
        mode = "login" if db.scalar(select(M.Passkey).where(M.Passkey.user_id == p["sub"])) else "register"
        chal = unb64(_read_chal(b.challenge_token, mode, p["sub"]))
        if mode == "register":
            v = verify_registration_response(credential=b.credential, expected_challenge=chal, expected_rp_id=rp_id, expected_origin=origin,
                                             require_user_verification=True)
            db.add(M.Passkey(credential_id=b64(v.credential_id), user_id=p["sub"], public_key=b64(v.credential_public_key),
                             sign_count=v.sign_count, created_on=today()))
        else:
            k = db.get(M.Passkey, b.credential.get("id") or b.credential.get("rawId"))
            if not k or k.user_id != p["sub"]:
                raise HTTPException(400, "This Face ID belongs to another account or device.")
            v = verify_authentication_response(credential=b.credential, expected_challenge=chal, expected_rp_id=rp_id, expected_origin=origin,
                                               credential_public_key=unb64(k.public_key), credential_current_sign_count=k.sign_count,
                                               require_user_verification=True)
            k.sign_count = v.new_sign_count
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, f"Face ID could not be checked ({type(e).__name__}). Try again or use a code instead.")
    return _finish(db, p, "passkey")


@router.post("/code/send", summary="Second step: email a one-time code instead of Face ID")
def code_send(p=Depends(read_pending), db: Session = Depends(get_db)):
    from .actions import send_email
    u = _user(db, p["sub"], p["role"])
    code = f"{secrets.randbelow(900000) + 100000}"
    demo = (u.email or "").endswith(DEMO_DOMAINS)
    if not demo:
        send_email(db, u.email, "Your Glasshouse login code", f"<p>Your Glasshouse login code is <b style='font-size:20px'>{code}</b>. It works for 5 minutes.</p>", secret=code)
        db.commit()
    tok = _chal("code", p["sub"], hashlib.sha256((code + SECRET).encode()).hexdigest())
    masked = (u.email or "")[:2] + "•••" + (u.email or "")[(u.email or "@").find("@"):]
    return {"challenge_token": tok, "sent_to": masked, "demo_code": code if demo else None}


class CodeIn(BaseModel):
    code: str
    challenge_token: str


@router.post("/code/verify", summary="Second step: check the emailed code; returns the full session token")
def code_verify(b: CodeIn, p=Depends(read_pending), db: Session = Depends(get_db)):
    want = _read_chal(b.challenge_token, "code", p["sub"])
    if not secrets.compare_digest(hashlib.sha256((b.code.strip() + SECRET).encode()).hexdigest(), want):
        raise HTTPException(400, "The code is not correct.")
    return _finish(db, p, "code")
