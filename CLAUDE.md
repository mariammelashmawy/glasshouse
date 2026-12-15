# Glasshouse: functional app (MOIS 4202 final project, bonus)

Goal: turn `frontend/prototype.html` (the team's final prototype) into a functional app that replicates it exactly:
same screens, look and behaviour, but backed by a real API + database, deployed with three public links for the
instructor: frontend, Swagger (/docs) and a read-only database viewer. See `docs/stage1-scope-and-stack.md` for scope,
decisions and the per-persona device table.

Decisions (15 Dec 2026): real date (demo data re-dated to the seeding day, PROTO_TODAY = 2026-11-24); real Face ID via
WebAuthn passkeys with code fallback; real emails via Brevo API (SMS simulated, logged in `outbox`); demo owner emails
use @example.com and are never emailed; deploy: Supabase Postgres (+ storage), Render (API, static frontend, pgweb
read-only viewer) from render.yaml; installable PWA, phone layouts for owner and engineer.

Backend: `backend/app` (FastAPI, SQLAlchemy). Tables follow the write-up ERD (27 entities, composite keys) + SUPPORT tables.
Run: `cd backend && python3 -c "from app.db import reset_database; reset_database()" && uvicorn app.main:app`.
Demo logins: OWN-1047/Omar#2026, OWN-1063/Rana#2026, SLS-118, ENG-204, ENG-311, CHF-001, FIN-207, MD-001 (all Glass#2026).

Progress: Stage 2a seed ✅, 2b login/sign-up/staff request ✅ (passkeys todo), 2c role endpoints todo, 2d tests todo,
Stage 3 frontend wiring, 4 deploy, 5 live test + REVIEWER_GUIDE.md.
Never change what the prototype does without asking the user.
