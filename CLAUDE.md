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

Progress (16 Dec 12:45): LIVE on GitHub Pages + Supabase. Repo public, Pages from gh-pages. Live tests: 29/29 pytest (GH_BASE, reset via /admin/reset-demo since workspace can't reach the pooler), 20/20 e2e_actions, passkey OK, Swagger 57 ops, DB viewer + ERD OK. Swagger UI + mermaid vendored in scripts/vendor (no CDN). pg_cron set. Layout fix (phones <700px + Arabic off-screen labels) approved and live 16 Dec 13:50: 400/400 screens no sideways scroll (frontend/e2e_sizes.py). 16 Dec 14:00: Vercel PAUSED (API pause + git unlinked; old URLs return 503 DEPLOYMENT_PAUSED). "Open camera" removed (build.py change 9). 16 Dec 15:10: Face ID fixed: platform authenticator only (no QR/USB menu), per-device enrolment (browser keeps its passkey ids in localStorage gh_passkeys, server signs in only with those), no-biometric devices told to use a code; one retry on 5xx. Live-tested laptop/phone/no-biometric + 20/20 actions. 16 Dec 17:00: (1) Automatic compliance check: engineer ticks stage checks (progress_report.checks_done, std_version); lib.ts evaluateReport (checks, photos, GPS<=2km, std version, prev milestone); confirm refuses non-compliant; review shows result + Glasshouse-written comment (F.autoReturn); Compliance tab = dashboard. (2) Sales is the link to owners: mgmt decide -> internal note + note to Sales; POST /sales/change-requests/:tid/send-decision; change_request.sent_to_owner_on; owner sees decision only after. Live: 31/31 pytest, 26/26 e2e, 400/400 sizes (local). Report v2 updated (3.2, 3.6, P2, P10, US-08/11/14, changes 49-50). One chief kept (user decision). 16 Dec 17:20: figures updated (P2/P8 labels edited in place, P10 redrawn with Sales lane via /home/claude/figs/swimlane.py, ERD stretched with 3 new fields), P2/P10 tables rebuilt, 5.2 rows grown, P8 wording (Finance only sends notices) in app + report; report pipeline edit.py->edit2->edit3->edit4. 16 Dec 19:20: welcome house lit (i<8 done) + left column sticky on wide screens (build.py 4/FIX_CSS); compliance dashboard without quality-check score; Trust card 'Villas on time' shows % (build.py 10). Local 400/400 sizes, 26/26 e2e; live. Remaining for user: delete Render key now; after grading delete Vercel project+token, Supabase token, Brevo key.
Stage 3 frontend wiring, 4 deploy, 5 live test + REVIEWER_GUIDE.md.
Never change what the prototype does without asking the user.

## Build method (Stage 2c + 3), decided 16 Dec
- Live: API https://glasshouse-api-kappa.vercel.app (Vercel project prj_It1Pysebjq0dR6cRh9t9ZvVecBCj, auto-deploys on push to main,
  root `backend`, entry `backend/index.py`). DB = Supabase (ref jeazmrexdxjnbiwpftaq, transaction pooler :6543). Secrets only in
  Vercel env + ~/.glasshouse/secrets.env (never commit). Test locally on real Postgres before every push:
  `su pgtest -c "/usr/lib/postgresql/16/bin/pg_ctl -D /tmp/pgd -o '-p 5433 -k /tmp' start"`, DATABASE_URL=postgresql://postgres@localhost:5433/postgres
- READ side: `GET /state` returns the prototype's `S` object (same field names: villas, owners, inst, tickets, extras, crm, reports,
  alerts, notices, staffNotes, chiefChat, compliance, surveys, surveyDue, plans, types, projects, branches, staff, pendingStaff,
  integration, company, scheduled, delayLog...) built from the DB and FILTERED BY ROLE (owner sees only own units/data; guest only
  Available units). Secrets (pw, codes) never sent.
- WRITE side: one documented endpoint per prototype mutation (64 `save()` sites in prototype.html), grouped by Swagger tag per role,
  re-implementing the prototype's rule server-side (notify/staffNote included), with role checks.
- FRONTEND: `frontend/index.html` = prototype.html with seed()/localStorage replaced by `await loadState()` after login, and each
  mutation body replaced by `await api(path, body)` then reload state + render(). UI-only state (ui.*, view) stays in the page.
  TODAY comes from the server (Africa/Cairo date).
- Prototype handler regions (prototype line numbers): click/change/submit at ~1955, 2206, 2279, 2369, 2460, 2478 (later layers override earlier).

## MOVE OFF VERCEL (16 Dec, instructor: no Vercel; Supabase OK). Target architecture:
- Website: GitHub Pages from branch `gh-pages` (user has GitHub Student Pack → private-repo Pages). URL https://mariammelashmawy.github.io/glasshouse/
- Backend: ONE Supabase Edge Function `api` (TypeScript/Deno, Hono router, postgres.js via SUPABASE_DB_URL), deployed with --no-verify-jwt.
  Same paths/bodies as the FastAPI app so the existing OpenAPI spec (exported from FastAPI) stays valid for Swagger UI on Pages.
  Base URL: https://jeazmrexdxjnbiwpftaq.supabase.co/functions/v1/api
- Demo data: SQL function `reset_demo()` in the DB (generated from seed.py by scripts/gen_reset_sql.py; dates shifted by Cairo today − 2026-11-24).
- Daily job: pg_cron → net.http_post to /api/cron/daily. DB viewer + Swagger UI: static pages on GitHub Pages calling the function.
- Tests: backend/tests/test_rules.py runs over HTTP against the function when GH_BASE is set.
- Python/Vercel version stays live until the Supabase version passes all tests.
