# Sarvya — Road Infrastructure Intelligence and Maintenance Platform

Sarvya is a full-stack road maintenance platform. Citizens report road damage from a mobile-first portal. An asynchronous computer-vision pipeline analyses the photo. Authorities review evidence, detect hotspots, assign repair teams, verify repairs and track road health. Administrators manage jurisdictions, users, scoring settings, analytics and system health.

## System architecture

```mermaid
flowchart LR
    subgraph Client
        C[Citizen mobile portal<br/>React + Vite]
        A[Authority desktop portal<br/>React + Vite]
        D[Admin desktop portal<br/>React + Vite]
    end

    subgraph Backend["Flask REST API (Gunicorn)"]
        API[Auth, RBAC, validation<br/>Reports / Tickets / Hotspots<br/>Scoring / Analytics / Files]
        OUT[Outbox relay + recovery]
    end

    subgraph Data
        DB[(PostgreSQL + PostGIS<br/>SQLite for local dev)]
        R[(Redis + RQ)]
        S[(Supabase Storage<br/>or local uploads)]
    end

    W[Dedicated inference worker<br/>YOLO26s 1024 + YOLO26s 640<br/>Ensemble + WBF + TTA]

    C -->|HTTPS JSON + images| API
    A -->|HTTPS JSON + images| API
    D -->|HTTPS JSON + images| API
    API --> DB
    API --> S
    API -->|enqueue inference job| R
    OUT --> DB
    OUT --> R
    R --> W
    W -->|predictions + preview| DB
    W -->|working copy| S
    W --> R
```

## Core workflow

```mermaid
flowchart TD
    R1[Citizen signs in] --> R2[Capture/select photo + grant GPS]
    R2 --> R3[Submit report with idempotency key]
    R3 --> R4[API validates, stores image, creates report + job]
    R4 --> R5[API returns immediately: processing queued]
    R5 --> W[Worker loads both YOLO models, runs ensemble/WBF/TTA]
    W --> Q{Quality + confidence gates}
    Q -->|clear damage| P1[damage_detected + preview + categories]
    Q -->|low confidence / poor quality| P2[manual_review with reasons]
    Q -->|no damage| P3[no_damage_detected + manual review option]
    P1 --> T1[Ticket creation or duplicate merge by geo/time/type]
    P2 --> T1
    T1 --> A1[Authority reviews AI evidence + hotspot]
    A1 --> A2[Assign repair team and update status]
    A2 --> A3[Upload after-photo with GPS + notes]
    A3 --> V{Verification decision}
    V -->|verified + reporter feedback/timeout| CL[Close ticket; update road health]
    V -->|rejected| RJ[Return to in_progress]
    CL --> H[Road health + history + analytics]
    RJ --> A2
    CL --> RE[Citizen can dispute -> reopen]
    RE --> A1
```

## Technology stack

- **Backend:** Python 3.13, Flask 3.1, SQLAlchemy 2.0, Flask-Migrate/Alembic, PyJWT, psycopg2, GeoAlchemy2, PyTorch/Ultralytics, OpenCV, RQ.
- **Frontend:** React 18, Vite 6, TypeScript, Tailwind CSS, React Router 7, Axios, Recharts, Leaflet.
- **Data and cloud:** PostgreSQL + PostGIS (Supabase), Redis + RQ; Supabase Auth and Storage are supported for production. Local development falls back to SQLite, local auth and local uploads.
- **Deployment configs:** `backend/Dockerfile`, `docker-compose.yml` (PostGIS, Redis, migration job, API, worker), `render.yaml`, `frontend/vercel.json`.

## Repository layout

```
.
├── backend/
│   ├── app/                 config, models, routes, services, middleware, inference
│   ├── migrations/          Alembic migrations (6 revisions)
│   ├── models/              YOLO26s weights (ignored by git; provide at deploy time)
│   ├── tests/               pytest suite and image fixtures
│   ├── uploads/             Local image fallback (development)
│   ├── Dockerfile
│   ├── .env.example
│   └── requirements.txt / requirements-dev.txt
├── frontend/
│   ├── src/                 pages, layouts, components, hooks, services, types
│   ├── .env.example
│   ├── vercel.json
│   └── package.json
├── docs/                    architecture, API, database, inference, deployment, reports
├── docker-compose.yml
├── render.yaml
├── start.bat                Local all-in-one launcher (Windows)
└── README.md
```

## Roles

| Role | Interface | Scope |
|------|-----------|-------|
| Citizen | Mobile-first `/citizen` | Own reports, own files, notifications. Public signup creates citizens only. |
| Authority | Desktop `/authority` | Assigned jurisdiction only: reports, tickets, evidence, map, hotspots, road health, analytics. |
| Administrator | Desktop `/admin` | All jurisdictions. Users, jurisdictions, scoring configuration, system health, audit logs. |

## Setup

### 1. Backend (Windows, Git Bash)

```bash
cd backend
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
cp .env.example .env                         # edit values if needed
export FLASK_APP=app
.venv/Scripts/flask.exe db upgrade           # create/upgrade schema
.venv/Scripts/flask.exe seed                 # default scoring configuration
.venv/Scripts/flask.exe seed-demo            # optional demo accounts + Central Ward
.venv/Scripts/flask.exe create-admin --email admin@example.com --password "StrongPass1" --full-name "Platform Admin"
.venv/Scripts/python.exe run.py              # http://127.0.0.1:5000
```

Linux/macOS: activate `.venv`, then run the same `flask`/`python` commands. On Windows you can also run `start.bat` from the project root after installation.

Demo accounts from `flask seed-demo` (local demos only; change or remove before deployment):

| Role | Email | Password |
|------|-------|----------|
| Citizen | `citizen@pavexa.demo` | `Demo@1234` |
| Authority | `authority@pavexa.demo` | `Demo@1234` |
| Administrator | `admin@pavexa.demo` | `Demo@1234` |

### 2. Frontend

```bash
cd frontend
npm install
cp .env.example .env
npm run dev                                  # http://127.0.0.1:5173
```

### 3. Inference worker

The API queues photo analysis and returns at once. It never waits for model inference.

- **Redis/RQ (recommended and required in production):** set `REDIS_URL`, `QUEUE_BACKEND=rq`, then start:
  ```bash
  cd backend
  .venv/Scripts/python.exe -m app.services.inference.worker   # or flask inference-worker
  ```
- **Local development fallback:** leave `REDIS_URL` empty. `QUEUE_BACKEND=auto` uses an in-process worker.
- **Queue commands:** `flask inference-worker`, `flask inference-dispatch`, `flask inference-recover`, `flask inference-health`, `flask inference-process-pending`.
- Health endpoints: `GET /api/v1/health` and `GET /api/v1/health/inference`.

### 4. Model setup

The two existing model files are unchanged and are **not** stored in source control (`.gitignore` excludes `backend/models/*.pt`):

- `backend/models/yolo26s(1024).pt` — main model, SHA-256 `70f3f8e9684ca0f9d1142d5d73856c3e4e4b651f8877c8e8e90937992d074c9f`
- `backend/models/yolo26s(640).pt` — secondary model, SHA-256 `fca632480f4c3dace6a4f9a3f5932c4ed356a18138cd5a6f096e5073b05da39b`

Provide these files from secure artifact storage (object storage, release asset or a read-only volume) and copy/mount them into `backend/models/` for the API and worker. Override `INFERENCE_MAIN_WEIGHTS` / `INFERENCE_SECONDARY_WEIGHTS` if stored elsewhere. Verify hashes after download. For Docker, mount them at `/app/models` as shown in `docker-compose.yml`; do not bake large weights into the image or commit them.

## Environment variables

Copy `backend/.env.example` to `backend/.env`. Never commit real secrets. Key variables:

| Variable | Purpose |
|----------|---------|
| `APP_ENV` | `development`, `testing` or `production`. Production requires a strong `SECRET_KEY`, Supabase auth and a real queue. |
| `SECRET_KEY` | Flask secret and local JWT signing key. Must be at least 32 chars and not a default value in production. |
| `DATABASE_URL` | PostgreSQL/PostGIS URL (for example `postgresql+psycopg2://user:pass@host:5432/db`). Empty uses local SQLite `backend/instance/pavexa_dev.db`. |
| `REDIS_URL`, `QUEUE_BACKEND`, `RQ_QUEUE_NAME` | Queue backend: `rq`, `local`, `auto`, or `memory` for tests. |
| `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY` | Supabase API keys. Legacy `SUPABASE_ANON_KEY` / `SUPABASE_SERVICE_ROLE_KEY` also accepted. The secret key is backend-only and must never be exposed to the frontend. |
| `SUPABASE_JWT_SECRET`, `SUPABASE_JWT_AUDIENCE` | Access token verification (HS256 secret; JWKS fallback when empty). |
| `SUPABASE_STORAGE_BUCKET`, `SUPABASE_STORAGE_SIGNED_URL_TTL` | Storage bucket and signed URL lifetime. |
| `AUTH_PROVIDER` | `auto`, `supabase` or `local`. `local` is rejected in production. |
| `CORS_ORIGINS` | Comma-separated allowed frontend origins. |
| `UPLOAD_FOLDER`, `MAX_CONTENT_LENGTH_MB` | Local upload folder and image size limit (default 10 MB). |
| `INFERENCE_MAIN_WEIGHTS`, `INFERENCE_SECONDARY_WEIGHTS`, `INFERENCE_DEVICE` | Weight paths and device (`auto` = CUDA when present else CPU). |
| `INFERENCE_*` tuning | Image size, TTA, WBF/NMS IoU, confidence thresholds, retries, stale-job timeout, warm-up, working dimension, preview compression. See `backend/.env.example` for all names. |
| `QUALITY_*` | Minimum short side, blur threshold, brightness/contrast gates. Poor images go to manual review. |
| `OUTBOX_*`, `WORKER_HEARTBEAT_SECONDS`, `WORKER_STALE_AFTER_SECONDS` | Reliable enqueue relay and worker health. |
| `RATE_LIMIT_BACKEND`, `RATE_LIMIT_REDIS_URL`, `RATE_LIMIT_KEY_PREFIX` | `auto` uses Redis when `REDIS_URL` is set, else memory. `redis` is required in production and shares counters across API workers. `RATE_LIMIT_REDIS_URL` is optional and defaults to `REDIS_URL`. |
| `LOG_LEVEL`, `LOG_FORMAT` | `json` or `text` logs. |

Frontend (`frontend/.env`): `VITE_API_BASE_URL` (include `/api/v1`), optional `VITE_APP_NAME`. Only `VITE_*` values reach the browser; never put service-role keys or database credentials there.

## Database setup

Local SQLite works with no extra setup. For production, provision PostgreSQL with PostGIS or use Supabase PostgreSQL, set `DATABASE_URL`, then run migrations:

```bash
cd backend
export FLASK_APP=app
.venv/Scripts/flask.exe db upgrade
.venv/Scripts/flask.exe seed
.venv/Scripts/flask.exe create-admin --email admin@example.com --password "StrongPass1"
```

Migrations (6 revisions):

1. `5e6523085511_initial_schema.py`
2. `9c1f2b7d4e60_phase2_inference.py`
3. `a4d8e2c1b703_phase3_citizen_portal.py`
4. `b7c3d9e2f1a0_phase4_geospatial_scoring.py`
5. `c9e1f4a2b6d8_authority_dashboard.py`
6. `d2f4a6b8c0e1_repair_verification.py`

Rollback one revision with `flask db downgrade`; print DDL with `flask db upgrade --sql`. The first migration enables PostGIS and creates geography columns with GIST indexes. For Supabase Storage, create the bucket named by `SUPABASE_STORAGE_BUCKET` (default `report-images`). Report originals remain private; signed URLs and authenticated file access enforce owner/jurisdiction rules.

## API documentation

Base path: `/api/v1`. All responses use `{ "success": bool, "data": ..., "error": ... }`. Protected routes need `Authorization: Bearer <access token>`. Full conventions and payloads: [docs/API.md](docs/API.md).

| Area | Main endpoints |
|------|----------------|
| Health | `GET /health`, `GET /health/inference` |
| Auth | `POST /auth/register`, `/auth/login`, `/auth/refresh`, `/auth/logout`, `GET/PATCH /auth/me` |
| Reports | `GET/POST /reports`, `GET/PATCH /reports/:id`, `/reports/:id/status`, `/reports/:id/predictions`, `/reports/:id/images`, `/reports/:id/manual-review`, `/reports/:id/withdraw`, `DELETE /reports/:id` |
| Tickets | `GET/PATCH /tickets/:id`, `POST /tickets/:id/status`, `/assignments`, `/evidence`, `/repair-evidence` (`/evidence/after`), `/investigation/notes`, `/reports/:reportId/review`, `/escalate`; `GET /tickets/:id/investigation`, `/verification`; `POST /tickets/:id/verification/start`, `/verification/decision`, `/close`, `/reopen` |
| Hotspots / map | `POST /hotspots/detect`, `GET /hotspots/:id`, `/hotspots/:id/tickets`, dashboard map endpoints |
| Road health | `GET /road-segments/:id`, `/history`, `POST /recalculate-health`, `PATCH /road-segments/:id` |
| Analytics / dashboards | `GET /analytics/authority`, `/analytics/repair`, `/dashboard/citizen`, `/dashboard/authority`, `/dashboard/admin`, `/dashboard/admin/monitoring` |
| Scoring (admin) | `GET /scoring/meta`, `/configurations`, `/configurations/active`, `POST /configurations`, `/preview`, `/configurations/:id/activate`, `PATCH /factors/:id`, `/configurations/:id/recalculate/preview`, `/recalculate`, `GET /tickets/:id/explanation` |
| Admin | `/users`, `/jurisdictions`, `/teams`, `/audit-logs`, `/notifications` |
| Files | `GET /files/<path>` with bearer access check or Supabase signed URL |

## Running tests and checks

```bash
cd backend
.venv/Scripts/python.exe -m pytest -q

cd ../frontend
npm run typecheck
npm run build
npm audit --omit=dev
```

The backend suite covers auth/RBAC, jurisdiction scoping, Redis-backed shared rate limiting, report → ticket workflow, duplicate merging, concurrency/idempotency, inference job recovery, repair verification, road health, scoring, analytics and private file access. Model tests load both real weights and verify hashes, ensemble/TTA/WBF, preprocessing, quality gates, decisions and RQ enqueue on a fake Redis. API tests use in-memory SQLite and a stub engine. See [docs/QA_AUDIT_REPORT.md](docs/QA_AUDIT_REPORT.md) for the latest audit results and limitations.

## Deployment

### Frontend — Vercel

Deploy `frontend/` as a static Vite app. Build command `npm run build`, output `dist`, env `VITE_API_BASE_URL=https://<api-host>/api/v1`. `frontend/vercel.json` provides SPA rewrites and security headers.

### Backend + Redis — Docker Compose (self-hosted)

```bash
export SECRET_KEY="$(openssl rand -hex 32)"
export POSTGRES_PASSWORD="<strong-db-password>"
export CORS_ORIGINS="https://your-frontend.example"
export SUPABASE_URL=... SUPABASE_PUBLISHABLE_KEY=... SUPABASE_SECRET_KEY=... SUPABASE_JWT_SECRET=...
# Place the two model files in backend/models/ first.
docker compose up --build -d
docker compose logs -f api worker
curl http://127.0.0.1:8000/api/v1/health
```

`docker-compose.yml` starts PostGIS, Redis, a one-shot migration/seed job, the Gunicorn API and a dedicated inference worker. The worker mounts weights read-only and uses CPU unless the host exposes CUDA. Set `APP_ENV=production` and Supabase credentials for an internet-facing deployment. Do not expose PostgreSQL or Redis ports publicly.

### Render blueprint

`render.yaml` defines `sarvya-api` (web, health check `/api/v1/health`) and `sarvya-inference-worker` (worker). Fill the `sync: false` values in the Render dashboard. Render builds from Git and model weights are excluded by `.gitignore`, so a plain Git deploy has no `.pt` files. Before the worker can start, attach a Render disk or fetch the two weights from secure storage into `backend/models/`. The container image also does not include weights. See the model setup section above and `docs/DEPLOYMENT.md`.

### Supabase setup

1. Create a Supabase project; set `DATABASE_URL` and run `flask db upgrade`.
2. Set the three Supabase API keys and JWT secret. Keep `SUPABASE_SECRET_KEY` server-side only.
3. Create the private storage bucket `SUPABASE_STORAGE_BUCKET` (default `report-images`).
4. Set `AUTH_PROVIDER=supabase`, run `flask seed` and bootstrap the first admin with `flask create-admin`.

### Health, logging and monitoring

- Health checks: `/api/v1/health` (API + database + queue) and `/api/v1/health/inference` (worker heartbeat, queue state, model state).
- Logs: set `LOG_FORMAT=json` in deployment; Gunicorn logs access/errors to stdout in Docker.
- Admin monitoring page: `/admin` system health and `/dashboard/admin/monitoring`.
- Redis: enable AOF persistence (`--appendonly yes` in compose). Back up PostgreSQL regularly. Keep model files and secrets out of images and git.

## Known limitations

- **ML metrics:** the repository has only a few unlabeled fixture images and no train/validation/test split or ground-truth annotations, so precision, recall, F1, mAP@50 and per-class metrics cannot be computed honestly. Only inference latency and qualitative decisions are reported.
- **Cloud paths not verified locally:** no live Supabase/PostgreSQL/PostGIS/Redis/CUDA environment was available. Docker Compose and Render configs are provided but were not run here. SQLite migration upgrade/downgrade/upgrade was verified.
- **Rate limiting:** production uses the shared Redis limiter, so counters work across API workers. If Redis is unreachable, the limiter logs a warning and falls back to process-local memory, which is weaker during a Redis outage. Local development without Redis uses the memory limiter only.
- **Token storage:** frontend stores access/refresh tokens in `localStorage`, which is exposed if an XSS bug exists. Prefer HttpOnly cookies or short-lived tokens in a future hardening pass. No `dangerouslySetInnerHTML` was found.
- **Frontend bundle:** the main JS chunk is about 1.34 MB minified (348 KB gzip) before code splitting.
- **Worker scaling:** inference is CPU-bound per worker (~1.1 s per image for the two-model ensemble on the audit machine CPU); size worker count from benchmarks, do not assume GPU availability.

## More documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Database](docs/DATABASE.md)
- [API reference](docs/API.md)
- [Deployment guide](docs/DEPLOYMENT.md)
- [Inference service](docs/INFERENCE.md)
- [ML model inspection](docs/ML_MODEL_INSPECTION.md)
- [QA audit report](docs/QA_AUDIT_REPORT.md)
- [Citizen portal](docs/CITIZEN_PORTAL.md) / [Authority portal](docs/AUTHORITY_PORTAL.md)
