"""Passwords and access codes are stored only as bcrypt hashes; sessions use signed tokens (JWT)."""
import os
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

SECRET = os.environ.get("JWT_SECRET", "dev-only-secret-change-me-in-production-0123456789")
TOKEN_HOURS = 12


def hash_secret(s: str) -> str:
    return bcrypt.hashpw(s.encode(), bcrypt.gensalt(rounds=10)).decode()


def check_secret(s: str, h: str | None) -> bool:
    return bool(h) and bcrypt.checkpw(s.encode(), h.encode())


def make_token(user_id: str, role: str) -> str:
    exp = datetime.now(timezone.utc) + timedelta(hours=TOKEN_HOURS)
    return jwt.encode({"sub": user_id, "role": role, "exp": exp}, SECRET, algorithm="HS256")


def read_token(tok: str) -> dict:
    return jwt.decode(tok, SECRET, algorithms=["HS256"])
