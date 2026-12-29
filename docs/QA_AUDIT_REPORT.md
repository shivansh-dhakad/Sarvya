# Sarvya QA, Security, Performance and Deployment Audit Report

Date: 2026-12-29
Scope: existing Sarvya repository (backend, frontend, database migrations, inference pipeline, docs, deployment). No rebuild, no model weight changes.

## 1. Verdict

**Feature-complete for local/demo use. Not yet verified for production.** All automated backend tests pass (152 passed, 0 failed), the frontend typecheck and production build pass, `npm audit --omit=dev` reports 0 vulnerabilities, and the Python dependency check reports no broken requirements. Several real security and correctness gaps were fixed in this audit.

Production readiness is still **conditional**: live Supabase/PostgreSQL/PostGIS/CUDA and Docker/Render deployments could not be run in this environment, and no labeled ML evaluation dataset exists. The Redis rate limiter was tested locally against a real Redis 8.12.2 server and against the live Upstash Redis from `backend/.env`, each with two separate API processes; the shared limit held. Treat deployment configs as prepared templates that require a staging run before go-live.

## 2. Code audit and fixes made

| Area | Finding | Action |
|------|---------|--------|
| Private image access | File route trusted the legacy auth interface and did not check report/ticket ownership per user. | Rewrote `backend/app/routes/files.py` to verify bearer tokens, load active users and enforce `can_user_access_file`: admin = all; authority = own jurisdiction; citizen = own redacted/preview files. Raw originals require signed URLs; ticket evidence requires own-jurisdiction authority/admin. Invalid/missing token → 401, unauthorized → 403. |
| Rate limits | Register, login, refresh and report creation limits were loose or missing. Counters were process-local, so limits did not hold across API workers. | Added limits: register 10, login 20, refresh 30, create report 30 per window (`auth.py`, `reports.py`). Added a Redis-backed atomic sliding-window limiter (`RATE_LIMIT_BACKEND=auto` uses Redis when `REDIS_URL` is set; production requires Redis). Redis failure falls back to memory with a warning, and local/tests use memory. |
| Cross-jurisdiction listing | Authority could list all jurisdictions. | `jurisdictions.py` list now returns only the authority's own jurisdiction; admin still sees all. |
| Production secrets | Production accepted the default/placeholder `SECRET_KEY`. | `app/__init__.py` now requires non-default `SECRET_KEY` of at least 32 chars in production, adds `Permissions-Policy` and production HSTS, rejects unsafe production config. |
| Concurrent ticket updates | Ticket mutation services read without a row lock, so two authorities on PostgreSQL could race approve/reject. | Added `get_ticket(..., for_update=True)` using `SELECT ... FOR UPDATE` and applied it to ticket and repair mutation services. Follow-up review fixed a read-only investigation query that had also taken the lock by mistake. SQLite ignores the clause; PostgreSQL serializes writers. |
| Frontend dependency | `npm audit` reported a high-severity advisory chain in `react-router` 6. | Upgraded `react-router-dom` to 7.18.8 (compatible API use); typecheck/build pass; audit now 0. |
| Deployment configs | `vercel.json`, Dockerfile, compose, Render blueprint and `.gitignore` were missing while docs referenced them. | Added `frontend/vercel.json` (SPA rewrite + security headers), `backend/Dockerfile`, `backend/.dockerignore`, `docker-compose.yml` (PostGIS, Redis, migration job, API, worker), `render.yaml`, root `.gitignore` excluding `.env`, uploads and model weights. |
| Docs | README was stale (93 tests, missing workflows/endpoints/diagrams/deployment). | Rewrote README with architecture and workflow diagrams, full setup, env vars, model provisioning, API summary, deployment, tests and limitations. Updated deployment guide. |

No SQL injection patterns (raw f-string SQL/text SQL) or `dangerouslySetInnerHTML` usage were found. Input validation is centralized through schema/serializer helpers used by API tests. Frontend pages use pagination limits (`per_page` 10–50); no page fetches every ticket or every image into the browser.

## 3. Feature completion against acceptance criteria

| Criterion | Status | Evidence |
|-----------|--------|----------|
| All three roles work | Pass (automated) | Auth/RBAC/workflow tests; role dashboards and routes present. |
| Citizen mobile experience | Implemented; not visually verified | Mobile-first pages, report/photo/GPS flow, tracking; no browser visual QA performed. |
| Authority desktop experience | Implemented; not visually verified | Ticket review, investigation, assignment, verification, road health/history, analytics pages; no browser visual QA. |
| Both existing YOLO models integrated | Pass | Real-model tests load both weights and verify SHA-256 hashes; benchmark ran both models on CPU. |
| Asynchronous inference | Pass (tests) | Multipart submit returns queued immediately; worker persists predictions/preview; outbox relay; RQ/broken Redis tests. Live Redis not run. |
| Duplicate report merging | Pass | Geo/time thresholds, duplicate same-reporter count, nearby distinct potholes stay separate, concurrent matching creates one ticket. |
| Concurrent requests safe | Pass in tests; partial live gap | Idempotency, concurrent same-key submissions, duplicate job execution, retry/rollback tests; ticket row lock added for PostgreSQL. |
| Hotspot detection | Pass | Ten unique reporters trigger severe hotspot; configurable thresholds; authority scope enforced. |
| Admin scoring configuration | Pass | Weight sum validation, unavailable-factor renormalization, versioned explanations, preview/recalculate endpoints. |
| Repair verification | Pass | GPS/accuracy checks, duplicate after-photo rejection, remaining-damage handling, reporter feedback/timeout, reject/reopen flow. |
| Road health calculated | Pass | Formula/grade tests, configurable boundaries, reopen handling, history endpoints. |
| Security checks pass | Pass for tested scope; residual risks listed | New file/auth/scoping/secret tests pass; npm audit 0; remaining risks in Section 6. |
| Setup reproducible | Mostly | Local commands verified; Docker/Render templates not executed here. |

## 4. Functional, concurrency and load testing

Automated backend suite: **152 passed, 0 failed** (`cd backend && .venv/Scripts/python.exe -m pytest -q`), including the QA regression tests in `tests/test_qa_audit.py` (private file access, jurisdiction scoping, production secret, and Redis rate limiting shared across apps, fallback and view-error handling). Real Redis check (Redis 8.12.2, two API processes on ports 5055 and 5056, shared key `sarvya-real-redis-test:auth_login:127.0.0.1`): 20 login requests were allowed across both workers, then both workers returned 429 RATE_LIMITED; 30 concurrent requests gave 20 allowed and 10 limited; Redis ZCARD was 20 with a 61 s TTL. Live Upstash check (TLS `rediss://`, two API processes on ports 5057 and 5058, unique key prefix): 20 alternating login requests were allowed, then both workers returned 429 RATE_LIMITED; with 30 concurrent requests, 20 were allowed (10 per worker) and 10 were limited (5 per worker), and Redis ZCARD was 20 with a 61 s TTL. The first run hit 1 s TLS handshake timeouts during the burst and fell back to per-worker memory limits, so the Redis client timeouts were raised from 1 s/2 s to 5 s/5 s; the rerun passed with no fallback warnings. Live RQ inference check against the same Upstash Redis (`rediss://`, RQ 3.1.0, worker burst mode on Windows): the report job was enqueued, processed by the dedicated worker (`JobStatus.FINISHED`, result `succeeded`), and all test keys and temp data were removed (see `docs/INFERENCE.md`).

| Scenario | Result | How covered / limit |
|----------|--------|---------------------|
| Multiple citizens submitting simultaneously | Covered for safety, not load-tested at scale | Concurrent same-idempotency test creates one report/ticket; distinct concurrent submissions rely on DB transactions and outbox relay. No multi-thousand-user load test was run. |
| Multiple reports for the same pothole | Pass | Matching radius, duplicate merge, distinct reporter count; one ticket. |
| Nearby distinct potholes | Pass | Outside radius stay separate; configurable radius test. |
| Duplicate HTTP requests | Pass | Idempotency key returns existing report, no duplicate jobs/uploads/tickets. |
| Redis worker restart / crash | Pass (simulated) | Stale running job recovery, exhausted attempts failure, lost queue entry requeued, retry then success, duplicate job ignored. Real Redis/RQ restart not run. |
| Worker crash / permanent failure | Pass (simulated) | Failed job moves report to manual review; unreadable image marked failed. |
| Database connectivity/commit failure | Pass (simulated) | Commit failure rolls back and retries without duplicates. |
| Failed enqueue | Pass | Job returned to pending for outbox relay. |
| Multiple authorities updating same ticket | Partially verified | `FOR UPDATE` row locks added to ticket/repair mutations for PostgreSQL; state guards and transition history tested sequentially. A true two-connection PostgreSQL race was not run (no live PostgreSQL). |
| Lost accepted reports | Pass (tests) | Outbox relay + recovery tests; enqueue failure preserved pending job. |
| Corrupted scoring calculations | Pass | Weight validation, deterministic ordering, renormalization and recalculation tests. |

### Measured latency (this Windows machine, local test client, in-memory SQLite; not a network benchmark)

API latency, separate from inference (median / max over 10–15 requests):

| Endpoint | Median | Max | Status |
|----------|--------|-----|--------|
| `GET /api/v1/health` | 1.49 ms | 9.76 ms | 200 |
| `POST /api/v1/auth/login` | 7.21 ms | 17.73 ms | 200 |
| `POST /api/v1/reports` (no image) | 59.12 ms | 110.15 ms | 201 |
| `GET /api/v1/reports?per_page=20` | 12.08 ms | 16.05 ms | 200 |

Image report submission adds upload storage time and queues inference; it does not wait for model execution.

## 5. ML testing

Models evaluated: `backend/models/yolo26s(1024).pt` (main) and `backend/models/yolo26s(640).pt` (secondary), unchanged. Ensemble/WBF/TTA and preprocessing are covered by `tests/test_inference_models.py`.

CPU benchmark on this machine (device `cpu`, no CUDA available):

- Model load: 4.43 s; warm-up: 5.79 s (one worker process, models loaded once).
- Per-image ensemble latency: median **1088.76 ms**, min 1078.78 ms, max 1098.61 ms. Main model ~908–932 ms; secondary ~159–171 ms; fusion ~0.3–4.3 ms.

| Evaluation image | Resolution | Total latency | Raw detections | Decision | Categories |
|------------------|------------|---------------|----------------|----------|------------|
| `img_000012.jpg` | 600x600 | 1078.78 ms | 18 | damage_detected | D10, D20 |
| `img_000044.jpg` | 720x720 | 1097.15 ms | 26 | manual_review | none above floor |
| `img_000052.jpg` | 600x600 | 1098.61 ms | 67 | damage_detected | D00, D10 |
| `img_000099.jpg` | 600x600 | 1080.37 ms | 6 | no_damage_detected | none |

Degraded-input checks on `img_000012.jpg`: blurred image produced `blurry_image`; darkened image produced `blurry_image`, `too_dark`, `low_contrast`. The quality gate routes such images to manual review. Preprocessing/downscale and ensemble/WBF/TTA behavior are unit-tested; additional resolutions are handled through `INFERENCE_MAX_WORKING_DIMENSION` and tested in the model suite.

### Evaluation dataset and metric limitation

There is **no labeled evaluation dataset or train/validation/test split** in the repository. Available images are 5 unlabeled fixtures in `backend/tests/fixtures/` (`hero_road.jpg`, `img_000012.jpg`, `img_000044.jpg`, `img_000052.jpg`, `img_000099.jpg`). Four of them were used above only for latency and qualitative output. Therefore **precision, recall, F1, mAP@50, per-class performance and false-negative rate are not measurable** and are deliberately not claimed. A labeled split with ground-truth boxes/classes is required before any accuracy claim or model-change comparison.

## 6. Security audit findings

Resolved in this audit:

- Private file access now requires verified bearer user or valid signed URL, with owner/jurisdiction checks and 401/403 behavior.
- Authority jurisdiction listing scoped to own jurisdiction.
- Stricter auth/report rate limits.
- Production rejects weak/default `SECRET_KEY`; security headers and HSTS added for production.
- Row locks added for ticket/repair concurrent mutations.
- React Router upgraded; `npm audit --omit=dev` → 0 vulnerabilities.

Checked and no issue found:

- Passwords hashed; JWT access/refresh handling; role guards on protected routes.
- Upload size/type validation and image probing tested.
- No raw SQL injection patterns; ORM queries parameterized.
- React escapes rendered text; no `dangerouslySetInnerHTML`.
- CSRF not applicable to Authorization-header JSON API; CORS is origin-restricted by config.
- GPS/contact data returned through scoped serializers; public routes limited; no secret values hardcoded in source; `.env` and weights ignored by `.gitignore`.

Residual risks / limitations:

- Access and refresh tokens are stored in browser `localStorage`, so any future XSS would expose them. Prefer HttpOnly cookies/short-lived tokens in a future pass.
- Rate limiting is shared through Redis in production. If Redis is down, the limiter logs a warning and falls back to process-local memory, so limits are weaker during that outage. Check that Redis is reachable when auth endpoints feel slow or behave inconsistently.
- Supabase signed URLs are bearerless capability URLs until expiry by design; keep TTL short.
- No Content-Security-Policy header is configured in `vercel.json`; add one after testing Leaflet/inline styles.
- Live Supabase auth/JWT/storage and PostgreSQL RLS-like jurisdiction behavior were not exercised against the real cloud services.
- No independent penetration test or browser visual QA was performed.

## 7. Performance observations

- Frontend list pages paginate (reports 10, tickets 15, users 10, audit 15, notifications 12, investigation 50); images are loaded via URLs rather than embedded lists. Vite main bundle is ~1.34 MB minified (348 KB gzip), which triggers the >500 KB chunk warning; code splitting is a future optimization.
- `dashboard_service` and `analytics_service` load scoped ticket sets for aggregate calculations; this is acceptable at current demo scale but should be reviewed with large production datasets. Road segment serialization computes health per segment; monitor query counts at scale.
- Two-model CPU inference costs about 1.1 s per image; scale dedicated workers horizontally (each loads models once) rather than adding inference to the API process. Memory should be sized for both models (~20 MB weights each plus PyTorch runtime overhead).
- Queue processing is asynchronous; API calls do not block on inference. Use the measured latency to size workers and do not assume GPU availability.

## 8. Deployment readiness

Prepared artifacts:

- `backend/Dockerfile` + `.dockerignore` (Gunicorn API image; same image runs migrations and inference worker with different commands).
- `docker-compose.yml`: PostGIS 16-3.4, Redis 7 with AOF, one-shot `db upgrade && seed`, API with health check, dedicated worker with read-only model volume and memory limit.
- `render.yaml`: API web service + worker blueprint with health check path and env wiring.
- `frontend/vercel.json`: SPA rewrite and security headers.
- `.gitignore`: excludes `.env`, uploads, Python/frontend build artifacts and large model weights.
- README + `docs/DEPLOYMENT.md`: setup, env vars, Supabase bucket/auth configuration, migrations, model provisioning and verification hashes.

Checks not performed here (must be done in staging before production sign-off): live PostgreSQL/PostGIS migration, live Supabase auth/storage, live Redis/RQ worker restart, Docker image build/run, Render/Vercel deploy, TLS/CORS smoke test, browser/mobile visual QA, and concurrent-authority race on PostgreSQL. The multi-worker rate-limit check was done locally against Redis 8.12.2 and against the live Upstash Redis from `backend/.env` (see above); repeat it in staging.

Model weights are not in source control and must be supplied to the deployment environment from secure storage into `backend/models/` (or mounted at `/app/models`), then hash-verified. Never expose `SUPABASE_SECRET_KEY` or database credentials to the frontend.

## 9. Known limitations

- No labeled ML evaluation data → no accuracy/precision/recall/F1/mAP claims.
- No live cloud/GPU/docker execution in this environment.
- Rate limiter depends on Redis for strict cross-worker limits; the memory fallback is single-process only.
- Tokens in `localStorage`.
- Large frontend bundle warning (>500 KB).
- High-concurrency load testing and Redis/PostgreSQL crash tests remain to be run. The local two-process Redis limit check passed at 30 concurrent requests.
- Docker Compose uses production settings and requires real Supabase/secret environment values; local SQLite setup remains the quick-start path.
