<p align="center"><img src="frontend/public/og.png" alt="SchemaBridge" width="720"></p>

# SchemaBridge

**Map any legacy schema in seconds.** Upload a table from an old system and a table from a new system. A trained model matches every column, infers the transformations (date formats, phone shapes, id prefixes, yes/no flags, category codes), generates the migration SQL and data-quality tests, and **runs that SQL on your sample in a sandboxed DuckDB** before you can export it.

> **Live demo:** https://schemabridge-ai.vercel.app. Click **Try the live demo** for a no-sign-up guided tour. · Model card: `/model` · Security: `/security`

## Screenshots

| Landing (cursor-reactive) | Review console | DuckDB validation |
|---|---|---|
| ![](docs/screenshots/landing.png) | ![](docs/screenshots/review.png) | ![](docs/screenshots/validation.png) |

## Why

Every migration or system integration has a manual step where someone decides that `CUST_NM` = `full_name` and that `BIRTH_DT` (`19980412`) = `date_of_birth` (`1998-04-12`). Across hundreds of tables it takes weeks, and one wrong mapping silently corrupts data. SchemaBridge does the first pass in seconds, explains every decision, and keeps a person in control.

## What's inside

| Area | What it does | Where |
|---|---|---|
| **AI model** | Gradient-boosted trees score 32 signals per column pair; the Hungarian algorithm makes a one-to-one assignment; thresholds tuned on validation data. Trees are exported to numpy arrays, so serving needs no scikit-learn | `backend/app/ml/` |
| **Data engineering** | Column profiling (17 value patterns), transform inference, SQL/dbt/JSON generation, DuckDB validation with quality tests | `backend/app/services/` |
| **Security** | Argon2id, hashed session tokens, CSRF, origin checks, strict CSP, rate limiting, lock-out, AES-256-GCM envelope encryption, audit log, retention | `backend/app/security.py`, `deps.py`, `main.py` |
| **Web app** | React + TypeScript console: one-click **guest demo with a guided tour**, upload, review with ⌘K palette and keyboard shortcuts, validation, export, audit log, account deletion | `frontend/src/` |
| **Ops** | Vercel Function (Python 3.13) + Neon Postgres + Vercel Cron for retention; GitHub Actions CI; optional Dockerfile/docker-compose for self-hosting | `vercel.json`, `index.py`, `.github/` |

### Model results (held-out domains, synthetic benchmark)

| | precision | recall | F1 |
|---|---|---|---|
| SchemaBridge | 99.1% | 98.8% | **98.9%** |
| Name-only baseline | 95.5% | 71.0% | 81.5% |

The model never saw the `logistics` and `support` domains during training. The data is synthetic, so real-world accuracy will be lower. See `backend/app/ml/artifacts/model_card.json`.

## Architecture

```
Browser (React SPA) ──HTTPS──▶ FastAPI on Vercel ──▶ Neon PostgreSQL (users, sessions, jobs, matches, audit log,
   cursor-reactive UI           │            encrypted uploads as AES-256-GCM ciphertext)
   ⌘K review console            │
                                ├─▶ profiling ─▶ feature matrix ─▶ GBDT scorer ─▶ Hungarian assignment
                                ├─▶ transform inference ─▶ SQL / dbt / JSON
                                └─▶ DuckDB (in-memory, no external access) ─▶ quality tests
```

## Run it locally

**Requirements:** Python 3.13 (Node 22 only if you change the frontend; the built `frontend/dist` is committed).

```bash
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload                          # http://localhost:8000
```

After changing the frontend: `cd frontend && npm ci && npm run build`.

SQLite is used locally, and a development encryption key is generated in `backend/.dev_master_key`. For frontend hot reload, run `npm run dev` in `frontend/` (proxies `/api` to port 8000) and open http://localhost:5173.

**Optional, Docker + Postgres (self-hosting):**

```bash
cp .env.example .env        # set SB_MASTER_KEY to a long random string
docker compose up --build   # http://localhost:8000
```

## Tests

```bash
cd backend && python -m pytest -q
```

Uses `requirements-dev.txt`. Covers the guest demo, the full flow (upload → match → decide → validate → export), CSRF, cross-site blocking, login lock-out, access control between users, encryption at rest and account deletion.

## Retrain the model

```bash
cd backend && python -m app.ml.train     # ~40 s on a laptop CPU; writes model.npz + model_card.json
```

## Deploy (free) on Vercel

1. Push the repo to GitHub.
2. Vercel → **Add New → Project** → import the repo. The FastAPI preset is detected from `index.py` + `requirements.txt`.
3. Add the environment variables `SB_MASTER_KEY` (long random secret) and `CRON_SECRET`, then deploy.
4. **Storage → Create Database → Neon** → connect it to the project (adds `DATABASE_URL`) → redeploy.

`vercel.json` sets the function limits, excludes dev files from the bundle and schedules the daily retention job.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | SQLite file (`/tmp` on Vercel) | Postgres URL in production (added by the Neon integration) |
| `SB_MASTER_KEY` | dev key file | Secret that protects all data keys. **Required in production** |
| `SB_ENV` | `development` (`production` on Vercel) | `production` disables API docs and requires the master key |
| `CRON_SECRET` | none | Protects `/api/cron/cleanup` (Vercel Cron sends it automatically) |
| `SB_HTTPS` | `false` (`true` on Vercel) | Sends HSTS |
| `SB_COOKIE_SECURE` | `true` | Secure flag on the session cookie |
| `SB_RETENTION_DAYS` | `30` | Auto-delete jobs after N days |
| `SB_MAX_UPLOAD_MB` / `SB_MAX_ROWS` | `2` / `5000` | Upload limits (Vercel caps request bodies at 4.5 MB) |

## Project layout

```
backend/app/
  ml/            vocab · profiling · features · generator · train · treemodel · matcher · artifacts/
  services/      csvio · pipeline · transforms · sqlgen
  routers/       auth · jobs
  security.py    Argon2id, tokens, AES-256-GCM envelope encryption
  main.py        app, security middleware, SPA serving, retention job
frontend/src/
  pages/         Landing · Auth · App (dashboard, upload, audit, settings) · Review · Docs
  components/    cursor field, reactive title, bridge scene, palette, toasts
```

## License

MIT
