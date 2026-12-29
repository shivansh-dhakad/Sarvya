# Deployment Guide — Backend (Render), Frontend (Vercel), and Redis

This guide covers deploying Sarvya to production with:
- **Backend API & Inference Worker**: [Render](https://render.com) (or self-hosted Docker Compose)
- **Redis Queue (`REDIS_URL`)**: Render Key Value, [Upstash Redis](https://upstash.com), or Compose Redis
- **Database, Auth & Storage**: [Supabase](https://supabase.com) (PostgreSQL + PostGIS + Storage)
- **Frontend**: [Vercel](https://vercel.com)

> Ready-to-use templates exist in the repository: `render.yaml`, `docker-compose.yml`, `backend/Dockerfile`, `frontend/vercel.json` (already includes SPA rewrite and security headers). Run a staging deployment before production sign-off. The audit report is in `docs/QA_AUDIT_REPORT.md`.

---

## 1. Prerequisites

Before deploying, make sure you have:
- This repository pushed to GitHub / GitLab.
- A **Supabase** project with:
  - `DATABASE_URL` (Session or Transaction pooler string using `postgresql+psycopg2://...`)
  - `SUPABASE_URL`
  - `SUPABASE_PUBLISHABLE_KEY` (or legacy `SUPABASE_ANON_KEY`)
  - `SUPABASE_SECRET_KEY` (or legacy `SUPABASE_SERVICE_ROLE_KEY`)
  - A Storage bucket created (default name: `report-images`).
- A **Render** account.
- A **Vercel** account.

---

## 2. Set up Redis and get your `REDIS_URL`

Production mode requires Redis + RQ (`QUEUE_BACKEND=rq`) for asynchronous YOLO26s image analysis.

### Option A — Render Key Value (recommended if backend is on Render)
1. In the Render Dashboard, click **New + → Key Value**.
2. Choose the **same region** as your backend Web Service (this keeps latency low and avoids egress charges).
3. Select a plan (Free tier is available for testing/demos; Starter or higher for persistent production).
4. Once created, open the Key Value instance and copy the **Internal Key Value URL** (looks like `redis://red-xxxxxxxxxxxxxxxxxxxx:6379`).
   - Use the **Internal URL** when both your web service, worker, and Redis live in the same Render region.
   - Use the **External URL** only if connecting from outside Render (e.g., local testing).

### Option B — Upstash Redis (serverless TLS Redis)
1. Go to [Upstash Console](https://console.upstash.com) and click **Create Database**.
2. Pick a region close to your Render backend.
3. Open the database **Details** page and copy the **Redis URL** (starts with `rediss://default:<password>@<host>:<port>` — note the double `s` for TLS).

### How to add the Redis key in Render
1. Open your Render **Web Service** (and your **Background Worker** if running one).
2. Go to **Environment** in the left sidebar.
3. Click **Add Environment Variable**:
   - **Key:** `REDIS_URL`
   - **Value:** paste the `redis://...` (Render Key Value) or `rediss://...` (Upstash) URL.
4. Add or confirm:
   - **Key:** `QUEUE_BACKEND`
   - **Value:** `rq`
5. Click **Save Changes**. Render will automatically redeploy with the new variable.

> **Security note:** Never commit `REDIS_URL` or any secret to Git. Only paste it into Render's Environment Variables dashboard.

---

## 3. Deploy the Backend on Render

### 3.1 Create the Web Service (API)
1. In the Render Dashboard, click **New + → Web Service** and connect your repository.
2. Configure the service:
   - **Root Directory:** `backend`
   - **Runtime:** `Python 3`
   - **Build Command:**
     ```bash
     pip install -r requirements.txt gunicorn
     ```
     *(If you add `gunicorn` to `backend/requirements.txt`, you can simply use `pip install -r requirements.txt`.)*
   - **Start Command:**
     ```bash
     flask --app app db upgrade && flask --app app seed && gunicorn "run:app" --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 120
     ```
3. Under **Environment**, add these variables:

| Variable | Value / Notes |
|----------|---------------|
| `APP_ENV` | `production` |
| `SECRET_KEY` | Long random string (generate via Render's **Generate** button or `openssl rand -hex 32`) |
| `WAKEUP_TOKEN` | Optional random secret for the keep-alive endpoint; send it as `X-Wakeup-Token` |
| `DATABASE_URL` | `postgresql+psycopg2://postgres.<ref>:<password>@<host>:5432/postgres` |
| `SUPABASE_URL` | `https://<project-ref>.supabase.co` |
| `SUPABASE_PUBLISHABLE_KEY` | Your Supabase publishable key (`sb_publishable_...`) |
| `SUPABASE_SECRET_KEY` | Your Supabase secret key (`sb_secret_...`) |
| `SUPABASE_JWT_SECRET` | Optional HS256 JWT secret (leave empty to use JWKS) |
| `SUPABASE_JWT_AUDIENCE` | `authenticated` |
| `SUPABASE_STORAGE_BUCKET` | `report-images` |
| `AUTH_PROVIDER` | `supabase` *(required in production; `local` is rejected)* |
| `CORS_ORIGINS` | Your Vercel domain, e.g. `https://your-app.vercel.app` (comma-separated for multiple domains) |
| `REDIS_URL` | Your Redis connection string from Section 2 |
| `QUEUE_BACKEND` | `rq` |
| `RATE_LIMIT_BACKEND` | `redis` (shared across API workers; required in production) |
| `RQ_QUEUE_NAME` | `pavexa-inference` |
| `OUTBOX_RELAY_ENABLED` | `true` |
| `INFERENCE_ENABLED` | `true` |
| `LOG_FORMAT` | `json` |
| `LOG_LEVEL` | `INFO` |

4. Click **Create Web Service**.
5. After deployment finishes, copy your backend URL (e.g. `https://sarvya-api.onrender.com`) and verify:
   - `GET https://sarvya-api.onrender.com/api/v1/health` → should return `{"success": true, "data": {"status": "ok", ...}}`.

### Keep the web service warm with a scheduled job

Render can suspend an idle instance on lower-cost plans. Configure `WAKEUP_TOKEN`
in the web service environment, then have an external cron/job request the
lightweight endpoint every few minutes:

```bash
curl --fail --silent --show-error \
  -H "X-Wakeup-Token: $WAKEUP_TOKEN" \
  https://sarvya-api.onrender.com/api/v1/wakeup
```

The endpoint returns `200` without querying the database or loading inference
models. If `WAKEUP_TOKEN` is left empty, the endpoint remains public for local
development and simple monitoring jobs.

### 3.2 Create the First Administrator Account
Open the Render Web Service **Shell** tab and run:
```bash
flask --app app create-admin --email admin@yourdomain.com --password "YourStrongPassword1" --full-name "Platform Admin"
```

### 3.3 Deploy the Inference Background Worker (Recommended)
To process YOLO26s road-damage inference jobs off the API process:
1. In Render, click **New + → Background Worker** and connect the same repository.
2. Configure the worker:
   - **Root Directory:** `backend`
   - **Runtime:** `Python 3`
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `flask --app app inference-worker`
3. Add the **same** environment variables as the Web Service (especially `APP_ENV`, `SECRET_KEY`, `DATABASE_URL`, `SUPABASE_*`, `REDIS_URL`, `QUEUE_BACKEND=rq`, `RQ_QUEUE_NAME`).
4. Verify worker health:
   - `GET https://sarvya-api.onrender.com/api/v1/health/inference` → confirm `workers.active >= 1` and `queue.reachable: true`.

> **Resource tip:** Loading both YOLO26s models (`yolo26s(1024).pt` and `yolo26s(640).pt`) requires extra RAM. On very small memory tiers, consider starting with a higher-RAM worker plan or adjusting `INFERENCE_DEVICE=cpu` / `INFERENCE_WARMUP_ENABLED=false`.

> **Model files on Render:** the repository ignores `backend/models/*.pt`. A Git-based Render deploy starts without model files. Attach a persistent disk, or run a secure download step from private storage, so the worker has `backend/models/yolo26s(1024).pt` and `backend/models/yolo26s(640).pt` (or point `INFERENCE_MAIN_WEIGHTS` / `INFERENCE_SECONDARY_WEIGHTS` to their location). Verify the hashes before starting the worker.

---

## 4. Deploy the Frontend on Vercel

1. Go to [Vercel Dashboard](https://vercel.com/new) and import your repository.
2. Configure the project:
   - **Framework Preset:** `Vite`
   - **Root Directory:** `frontend`
   - **Build Command:** `npm run build`
   - **Output Directory:** `dist`
3. Under **Environment Variables**, add:

| Variable | Value |
|----------|-------|
| `VITE_API_BASE_URL` | `https://<your-render-backend>.onrender.com/api/v1` |
| `VITE_APP_NAME` | `Sarvya` |

4. SPA rewrite routing so deep links (`/authority/tickets/...`, `/admin/scoring`, etc.) don't 404 on refresh is already in `frontend/vercel.json`. Keep this file in the frontend root when deploying.
5. Click **Deploy**.
6. Copy your live Vercel URL (e.g. `https://sarvya.vercel.app`).

---

## 5. Final Connection Check (CORS & Smoke Test)

1. Go back to Render → Web Service → **Environment**.
2. Set `CORS_ORIGINS` to your exact Vercel URL (no trailing slash), e.g.:
   ```text
   https://sarvya.vercel.app
   ```
   *(If you use Vercel preview URLs or a custom domain, add them comma-separated.)*
3. Save and wait for the backend to redeploy.
4. Open your Vercel app and test:
   - Sign in as your admin account.
   - Verify **Admin → Monitoring** shows `Status: Healthy` (or check why if degraded).
   - Submit a test citizen report with a photo and confirm the job queues and completes via Redis + worker.

---

## 6. Troubleshooting

| Issue | Fix |
|-------|-----|
| **CORS error in browser** | Ensure `CORS_ORIGINS` on Render matches the exact Vercel origin (`https://...`, no trailing `/`). |
| **`AUTH_PROVIDER=local` rejected** | Set `AUTH_PROVIDER=supabase` and provide `SUPABASE_URL` + `SUPABASE_SECRET_KEY`. |
| **Queue unreachable / `degraded`** | Verify `REDIS_URL` has no trailing spaces, uses `rediss://` for Upstash TLS, and uses the Internal URL if using Render Key Value. |
| **Deep link returns 404 on Vercel** | Confirm `frontend/vercel.json` has the SPA rewrite rule to `/index.html`. |
| **Worker OOM on startup** | Increase the Render Background Worker RAM plan or set `INFERENCE_WARMUP_ENABLED=false`. |
| **Database connection error** | Confirm `DATABASE_URL` starts with `postgresql+psycopg2://` (not bare `postgres://`). |

---

## 7. Self-hosted Docker Compose and model weights

For a self-hosted stack (PostgreSQL + PostGIS, Redis, migrations, API, worker):

```bash
export SECRET_KEY="$(openssl rand -hex 32)"
export POSTGRES_PASSWORD="<strong-db-password>"
export CORS_ORIGINS="https://your-frontend.example"
export SUPABASE_URL=... SUPABASE_PUBLISHABLE_KEY=... SUPABASE_SECRET_KEY=... SUPABASE_JWT_SECRET=...
# Put yolo26s(1024).pt and yolo26s(640).pt in backend/models/ first.
docker compose up --build -d
docker compose logs -f api worker
curl http://127.0.0.1:8000/api/v1/health
```

The migration job runs `flask --app app db upgrade && flask --app app seed` before API/worker start. Keep PostgreSQL and Redis ports private; expose only the API (or put it behind a TLS proxy).

Model weights are not committed (`.gitignore` excludes `backend/models/*.pt`). Provide them from secure artifact storage into `backend/models/` or mount them read-only at `/app/models`. Verify SHA-256 hashes (`70f3f8e9...` main, `fca63248...` secondary) before starting the worker. Benchmark CPU inference (~1.1 s per two-model image on the audit machine CPU) and available GPU memory before choosing worker size; do not assume GPU hosting.

Health checks: API `GET /api/v1/health`, worker/model `GET /api/v1/health/inference`. Use `LOG_FORMAT=json` for centralized logs and monitor the admin monitoring page (`/dashboard/admin/monitoring`).

