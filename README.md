# Glasshouse – Kandil Properties (MOIS 4202 final project)

Construction-progress transparency for real estate developers: owners, Sales, site engineers, the Chief Engineer, Finance and
Management share one verified record of every unit. **Reviewers: start with [REVIEWER_GUIDE.md](REVIEWER_GUIDE.md).**

Live: https://glasshouse-kandil.vercel.app · API docs: `/docs` · read-only database: `/db`

## Layout
- `frontend/prototype.html`: the team's prototype (unchanged reference).
- `frontend/api-layer.js` + `frontend/build.py`: connect the prototype's screens to the API. `python3 frontend/build.py` writes
  `backend/public/index.html`; the build lists every replacement it makes.
- `backend/app`: FastAPI app. `models.py` (ERD tables), `seed.py` (demo data), `state.py` (what each role's screens read),
  `actions.py` (every action + daily jobs), `mfa.py` (Face ID passkeys / emailed code), `dbviewer.py` (read-only viewer).
- `backend/tests`: pytest rules; `frontend/e2e*.py`: browser tests (Playwright + Chrome).

## Run locally
```bash
cd backend
pip install -r requirements.txt pytest
export DATABASE_URL=postgresql://user:pass@localhost:5432/glasshouse   # or leave unset for SQLite
python3 -c "from app.db import reset_database; reset_database()"       # tables + demo data
uvicorn app.main:app --port 8077                                        # open http://localhost:8077
python3 -m pytest -q                                                    # 29 tests
```
Optional environment variables: `JWT_SECRET`, `BREVO_API_KEY`, `BREVO_SENDER` (real email), `SUPABASE_URL`,
`SUPABASE_SERVICE_KEY` (photo storage), `DB_VIEWER_URL` (read-only DB user), `VIEWER_PASSWORD`, `APP_URL`, `CRON_SECRET`.

## Deploy
Vercel project with root directory `backend` (FastAPI auto-detected, region `dub1`), PostgreSQL on Supabase
(transaction pooler). Pushing to `main` deploys. `scripts/reset_live.sh` restores the live demo data.
