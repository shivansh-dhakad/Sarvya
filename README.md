# Sarvya — Road Infrastructure Intelligence and Maintenance Platform 

Sarvya lets citizens report road damage, lets authorities manage the resulting maintenance work, and lets administrators configure the platform. It covers the data model, authentication, role-based access control, asynchronous YOLO26s ensemble inference, the citizen and authority portals, and documentation. 

## Repository layout

```
.
├── backend/                 Flask REST API (SQLAlchemy, Alembic, Supabase-ready)
│   ├── app/                 Application package (config, models, routes, services, middleware, utils)
│   ├── migrations/          Alembic / Flask-Migrate migrations
│   ├── models/              Existing YOLO26s weights (NOT modified) + inspection notes in docs/
│   ├── tests/               Auth, authorization and workflow tests (pytest)
│   ├── uploads/             Local image storage fallback for development
│   ├── .env.example         Backend environment template
│   ├── requirements.txt     Runtime dependencies
│   ├── requirements-dev.txt Runtime + test dependencies
│   └── run.py               Development entry point
├── frontend/                React 18 + Vite + TypeScript + Tailwind CSS application
│   ├── src/                 Pages, layouts, components, contexts, hooks, services, types
│   ├── .env.example         Frontend environment template
│   └── package.json
├── docs/
│   ├── ARCHITECTURE.md          System design, auth flows, RBAC, scoping, scoring
│   ├── DATABASE.md              ER diagram, all 16 tables, relationships, constraints
│   ├── API.md                   Conventions and endpoint reference
│   ├── AUTHORITY_PORTAL.md      Redesigned authority portal pages and visual system
│   ├── CITIZEN_PORTAL.md        Citizen-facing portal capabilities (Phase 3)
│   ├── INFERENCE.md             Async YOLO26s ensemble inference service (Phase 2)
│   ├── ML_MODEL_INSPECTION.md   Findings about the existing model weights (read-only)
│   ├── PHASE1_COMPLETION_REPORT.md  What was built, how it was checked, open items
│   └── PHASE2_COMPLETION_REPORT.md  Phase 2 inference completion report
```

## Roles

| Role | Interface | Scope |
|------|-----------|-------|
| Citizen | Mobile-first (`/citizen`) | Own reports and notifications. Public signup creates citizens only. |
| Authority | Desktop (`/authority`) | Tickets, reports, map and hotspots in one jurisdiction. |
| Administrator | Desktop (`/admin`) | All jurisdictions. Users, jurisdictions, scoring model, audit log. Permissions are configurable per admin account. |

## Technology

- **Backend:** Python 3.13, Flask 3.1, SQLAlchemy 2.0, Flask-Migrate (Alembic), PyJWT, requests, psycopg2, GeoAlchemy2. Target database: Supabase PostgreSQL with PostGIS. Target auth and storage: Supabase Auth and Supabase Storage.
- **Frontend:** React 18, Vite 6, TypeScript 5.6, Tailwind CSS 3.4, React Router 6, Axios, Recharts, Leaflet. Light theme only.
- **Local development fallback:** When Supabase credentials are not set, the backend uses a local SQLite file, the local auth provider (Werkzeug password hashes + HS256 JWTs) and local disk uploads. This keeps the apps fully usable without cloud accounts. The local auth provider is rejected in production.

## Quick start (Windows, Git Bash)

### 1. Backend

```bash
cd backend
python -m venv .venv                                  # if not present
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
cp .env.example .env                                  # then edit values as needed
export FLASK_APP=app
.venv/Scripts/flask.exe db upgrade                    # create tables
.venv/Scripts/flask.exe seed                          # seed default scoring configuration
.venv/Scripts/flask.exe seed-demo                     # create 3 demo accounts + Central Ward
.venv/Scripts/flask.exe create-admin --email admin@example.com --password "StrongPass1" --full-name "Platform Admin"
.venv/Scripts/python.exe run.py                       # http://127.0.0.1:5000
```

Linux / macOS: use `source .venv/bin/activate`, then `flask db upgrade`, `flask seed`, `flask seed-demo`, `python run.py`.

**Run everything at once (Windows):** after the backend and frontend setup steps, double-click `start.bat` in the project root. It upgrades the database, seeds scoring and the 3 demo accounts, starts the backend, the frontend and (when `REDIS_URL` is set) the inference worker, then opens `http://localhost:5173`. Close the opened terminal windows to stop the app.

### Demo accounts

`flask seed-demo` creates one account per role and a demo jurisdiction (`Central Ward`, code `CENTRAL`). The command is safe to run again: existing accounts are kept. The login page lists these accounts and signs you in with one click.

| Role | Email | Password |
|------|-------|----------|
| Citizen | `citizen@pavexa.demo` | `Demo@1234` |
| Authority | `authority@pavexa.demo` | `Demo@1234` |
| Administrator | `admin@pavexa.demo` | `Demo@1234` |

These accounts are for local demos only. Change the password or remove them before a real deployment.

### Image analysis worker (Phase 2)

Report photos are analysed asynchronously. The API returns `processing_status: "queued"` at once and never waits for inference.

- **With Redis (production, recommended):** set `REDIS_URL` and `QUEUE_BACKEND=rq` in `backend/.env`, then start the dedicated worker in a second terminal:

  ```bash
  cd backend
  .venv/Scripts/python.exe -m app.services.inference.worker   # or: .venv/Scripts/flask.exe inference-worker
  ```

  The worker loads both YOLO26s models once, warms them up and records a heartbeat (`GET /api/v1/health/inference`).
- **Without Redis (development fallback):** leave `REDIS_URL` empty. `QUEUE_BACKEND=auto` then uses an in-process background worker. This is for development only.
- **One-off processing without Redis:** `.venv/Scripts/flask.exe inference-process-pending` processes due jobs synchronously.
- **Queue commands:** `flask inference-dispatch` (outbox relay), `flask inference-recover` (stale/lost job recovery), `flask inference-health` (JSON health).
- The API process also runs a small outbox relay thread when `OUTBOX_RELAY_ENABLED=true`, so a crash between the database commit and the enqueue does not lose accepted reports. See [docs/INFERENCE.md](docs/INFERENCE.md).

Check: `curl http://127.0.0.1:5000/api/v1/health` returns `{"success": true, "data": {"status": "ok", ...}}`.

### 2. Frontend

```bash
cd frontend
npm install                                           # if node_modules is missing
cp .env.example .env
npm run dev                                           # http://127.0.0.1:5173
```

### 3. First steps in the app

1. Open `http://127.0.0.1:5173` and sign in as the administrator.
2. Under **Jurisdictions**, create at least one jurisdiction (for example `CENTRAL`).
3. Under **Users**, create an authority user in that jurisdiction.
4. Register a citizen account from the public sign-up page.
5. The citizen submits a report with a photo. The authority reviews the report, creates a ticket from one or more reports, assigns it and moves it through its workflow.
6. The administrator can edit scoring weights under **Scoring model** and inspect actions under **Audit log**.

## Environment variables

Copy `backend/.env.example` to `backend/.env`. The important variables:

| Variable | Purpose |
|----------|---------|
| `APP_ENV` | `development` (default), `testing` or `production`. |
| `SECRET_KEY` | Flask secret and local JWT signing key. Change it for any shared environment. |
| `DATABASE_URL` | Supabase PostgreSQL connection string. Empty → local SQLite `backend/instance/pavexa_dev.db`. |
| `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY` | Supabase project credentials (new API keys). The publishable key replaces the old `anon` key and the secret key replaces `service_role`. Legacy `SUPABASE_ANON_KEY` / `SUPABASE_SERVICE_ROLE_KEY` names still work as a fallback. The secret key stays on the server. |
| `SUPABASE_JWT_SECRET`, `SUPABASE_JWT_AUDIENCE` | Access token verification (HS256 secret; when empty the JWKS endpoint is used). |
| `SUPABASE_STORAGE_BUCKET`, `SUPABASE_STORAGE_SIGNED_URL_TTL` | Supabase Storage bucket and signed URL lifetime. |
| `AUTH_PROVIDER` | `auto` (default: Supabase when configured, else local), `supabase`, or `local`. `local` is not allowed in production. |
| `CORS_ORIGINS` | Comma-separated allowed origins, default `http://localhost:5173`. |
| `UPLOAD_FOLDER`, `MAX_CONTENT_LENGTH_MB` | Local upload folder (relative to `backend/`) and image size limit (default 10 MB). |
| `LOG_LEVEL`, `LOG_FORMAT` | `json` or `text` logs. |
| `REDIS_URL`, `QUEUE_BACKEND`, `RQ_QUEUE_NAME` | Phase 2 queue. `rq` = Redis + RQ + dedicated worker (required in production); `local` = in-process dev worker; `auto` = `rq` when `REDIS_URL` is set, else `local`; `memory` = tests. |
| `INFERENCE_MAIN_WEIGHTS`, `INFERENCE_SECONDARY_WEIGHTS`, `INFERENCE_DEVICE` | Model files (default `models/yolo26s(1024).pt` and `models/yolo26s(640).pt`, unchanged) and device (`auto` = CUDA when present, else CPU). |
| `INFERENCE_MAIN_IMGSZ`, `INFERENCE_SECONDARY_IMGSZ`, `INFERENCE_MAIN_TTA`, `INFERENCE_NMS_IOU`, `INFERENCE_RAW_CONF`, `INFERENCE_WBF_IOU`, `INFERENCE_WBF_WEIGHTS`, `INFERENCE_MAX_DETECTIONS` | Verified reference ensemble settings (1088 + TTA, 640, IoU 0.45, raw conf 0.001, WBF IoU 0.55, weights 1:1, top 100). |
| `INFERENCE_CONFIDENCE_THRESHOLD`, `INFERENCE_LOW_CONFIDENCE_FLOOR` | Decision thresholds: a box at or above 0.25 confirms damage, 0.10–0.25 goes to manual review, below 0.10 is ignored. Confidence never sets physical severity. |
| `INFERENCE_MAX_ATTEMPTS`, `INFERENCE_RETRY_INTERVALS`, `INFERENCE_STALE_JOB_SECONDS`, `INFERENCE_JOB_TIMEOUT_SECONDS` | Retry policy and crash recovery for inference jobs. |
| `OUTBOX_RELAY_ENABLED`, `OUTBOX_SWEEP_INTERVAL_SECONDS`, `WORKER_HEARTBEAT_SECONDS`, `WORKER_STALE_AFTER_SECONDS`, `WORKER_MODE` | Outbox relay and worker health settings. |
| `QUALITY_MIN_SHORT_SIDE`, `QUALITY_BLUR_LAPLACIAN_MIN`, `QUALITY_MIN_BRIGHTNESS`, `QUALITY_MAX_BRIGHTNESS`, `QUALITY_MIN_CONTRAST` | Image quality gates. Poor images go to manual review with a reason. |
| `INFERENCE_WARMUP_ENABLED`, `INFERENCE_MAX_WORKING_DIMENSION`, `INFERENCE_PREVIEW_ENABLED`, `INFERENCE_PREVIEW_JPEG_QUALITY` | Startup warm-up, working-copy downscale limit, annotated preview compression. |

Frontend (`frontend/.env`): `VITE_API_BASE_URL` (default `http://127.0.0.1:5000/api/v1`).

No secret is hardcoded in source. Never commit `.env` files.

## Using Supabase (production target)

1. Create a Supabase project and run the migration against its PostgreSQL database: set `DATABASE_URL`, then `flask db upgrade`. The migration enables the `postgis` extension and creates geography columns with GIST indexes.
2. Set `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY` and (optionally) `SUPABASE_JWT_SECRET`. Old `SUPABASE_ANON_KEY` / `SUPABASE_SERVICE_ROLE_KEY` values are also accepted.
3. Create the storage bucket named by `SUPABASE_STORAGE_BUCKET` (default `report-images`). Report images are uploaded there and served with signed URLs.
4. Set `AUTH_PROVIDER=supabase` (or keep `auto`). The backend creates accounts with the Supabase admin API, signs users in through `/auth/v1/token`, and verifies access tokens.
5. Seed once (`flask seed`) and bootstrap the first administrator (`flask create-admin`). There is no public administrator signup.

This flow is implemented but was **not tested against a live Supabase project** (no credentials were available). See `docs/PHASE1_COMPLETION_REPORT.md`.

## Database migrations

```bash
cd backend
export FLASK_APP=app
.venv/Scripts/flask.exe db upgrade          # apply
.venv/Scripts/flask.exe db downgrade        # roll back one revision
.venv/Scripts/flask.exe db upgrade --sql    # print DDL without applying
```

Migrations: `5e6523085511_initial_schema.py` (16 Phase 1 tables) and `9c1f2b7d4e60_phase2_inference.py` (`inference_jobs`, `inference_predictions`, `inference_workers` and the report analysis columns).

## Tests

```bash
cd backend
.venv/Scripts/python.exe -m pytest
```

93 tests cover Phase 1 and Phase 2. `test_auth.py`, `test_authorization.py` and `test_workflow.py` cover auth, roles, jurisdiction scope and the report → ticket workflow. `test_inference_models.py` loads the real models (both load, weight hashes unchanged, warm-up, ensemble output, WBF, preprocessing, quality gates, decisions, RQ enqueue on a fake Redis). `test_inference_api.py` covers multipart submission, background jobs, the damage / no-damage / poor-quality outcomes, manual review, idempotency keys, concurrent duplicate submissions, worker crash recovery, retries, duplicate job execution and database transaction failures. Tests use in-memory SQLite and a stub engine for API tests, so the API tests run in seconds.

## Frontend build

```bash
cd frontend
npm run typecheck
npm run build
```

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Database and relationships](docs/DATABASE.md)
- [API reference](docs/API.md)
- [Authority portal](docs/AUTHORITY_PORTAL.md)
- [Citizen portal](docs/CITIZEN_PORTAL.md)
- [ML model inspection](docs/ML_MODEL_INSPECTION.md)
- [Inference service and worker (Phase 2)](docs/INFERENCE.md)
- [Phase 1 completion report](docs/PHASE1_COMPLETION_REPORT.md)
- [Phase 2 completion report](docs/PHASE2_COMPLETION_REPORT.md)

## Scope limits

- No training, retraining or weight changes. `backend/models/yolo26s(1024).pt` and `backend/models/yolo26s(640).pt` are untouched; tests check their SHA-256 hashes.
- Model output is shown to citizens and authorities as an aid. It never sets ticket severity or priority; those stay in the rule-based scoring model.
- Ticket severity and priority come from a configurable, explainable, rule-based scoring model. A future model prediction is only one input and is never the sole source of severity.
- Citizen reports and maintenance tickets are separate entities: many reports can link to one ticket, and every report keeps its own evidence and reporter.
