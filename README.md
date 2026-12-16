# Glasshouse – Kandil Properties (MOIS 4202 final project)

Construction-progress transparency for real estate developers: owners, Sales, site engineers, the Chief Engineer, Finance and
Management share one verified record of every unit. **Reviewers: start with [REVIEWER_GUIDE.md](REVIEWER_GUIDE.md).**

| What | Link |
|---|---|
| App (front end) | https://mariammelashmawy.github.io/glasshouse/ |
| Back end (Swagger) | https://mariammelashmawy.github.io/glasshouse/docs/ |
| Database (read-only, opens directly) | https://mariammelashmawy.github.io/glasshouse/db/ |
| Original prototype | https://mariammelashmawy.github.io/glasshouse/prototype/ |
| API base | https://jeazmrexdxjnbiwpftaq.supabase.co/functions/v1/api |

Hosting: website on GitHub Pages (branch `gh-pages`); back end, database, storage and daily job on Supabase.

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
python3 -m pytest -q                                                    # 31 tests
```
Optional environment variables: `JWT_SECRET`, `BREVO_API_KEY`, `BREVO_SENDER` (real email), `SUPABASE_URL`,
`SUPABASE_SERVICE_KEY` (photo storage), `DB_VIEWER_URL` (read-only DB user), `VIEWER_PASSWORD`, `APP_URL`, `CRON_SECRET`.

## Back end on Supabase
- `supabase/functions/api/`: the API as one Supabase Edge Function (TypeScript/Deno, Hono). Same paths and bodies as the
  FastAPI reference app in `backend/app`, whose OpenAPI document is the Swagger page.
  Deploy: `supabase functions deploy api --remote=<ref> --no-verify-jwt --use-api`.
- `supabase/reset_demo.sql`: `reset_demo()`, generated from `backend/app/seed.py` by `scripts/gen_reset_sql.py`.
- Daily job: `pg_cron` job `glasshouse-daily` calls `/cron/daily` at 06:00 Cairo.
- Test the function locally: `GH_DB_URL=postgresql://… deno run -A supabase/functions/api/index.ts`, then
  `GH_BASE=http://localhost:8000/api GH_RESET_SQL=postgresql://… python3 -m pytest backend/tests`.

## Website on GitHub Pages
`python3 scripts/build_pages.py [api-base]` builds `site/` (app, `docs/` Swagger page, `db/` database page, `prototype/` the original prototype). Push `site/` to the
`gh-pages` branch.
