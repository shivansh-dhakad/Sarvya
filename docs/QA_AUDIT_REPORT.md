# Sarvya Codebase Audit Report

**Audit date:** 2026-12-29  
**Scope:** `backend/`, `frontend/`, deployment configuration, migrations, tests, and local environment configuration  
**Overall status:** **Conditionally ready** — local automated checks pass, but production deployment still has operational and security prerequisites.

## Executive summary

The repository passes its local automated checks: the backend suite passes, the frontend production build succeeds, and production configuration rejects unsafe queue/rate-limit settings. The recent database error was a migration/deployment issue involving Supabase's existing `postgis` extension; the migration now checks for the extension before attempting to create it.

Remaining production risks are mostly configuration and operational:

1. A database credential was exposed during troubleshooting and must be rotated.
2. Render does not receive local `.env` files automatically.
3. The two YOLO model files are excluded from Git and are not downloaded by `render.yaml`.
4. The ML runtime is large for a small CPU Render service.
5. No live end-to-end Render/Supabase/Redis/model validation has been performed.

The repository fixes applied during this audit disable the web-service outbox relay in Render (the dedicated worker remains responsible for recovery) and add a baseline frontend Content Security Policy. Tests and the frontend build were rerun successfully after those changes.

## Verification performed

| Check | Result | Evidence |
|---|---|---|
| Backend tests | **154 collected; full run passed** | `backend/tests/` using Python 3.13; pytest temp was redirected because Windows denied access to its default temp/cache location |
| Python dependencies | **Passed** | `python -m pip check` returned `No broken requirements found` |
| Torch runtime | **Passed locally** | Torch `2.16.0+cpu`, TorchVision `0.29.2+cpu`; CUDA unavailable locally (expected) |
| Frontend production build | **Passed** | `npm run build`; 592 modules, bundle ~1.34 MB / ~348 KB gzip |
| Production npm audit | **Passed** | `npm audit --omit=dev`: 0 vulnerabilities |
| Live cloud deployment | **Not verified** | Requires Render/Supabase/Redis credentials and deployed services |
| Real model inference | **Not verified end-to-end** | Unit tests pass, but deployment must supply ignored `.pt` files |

## Findings

### Critical — rotate the database credential immediately

The Supabase database password was pasted into the troubleshooting conversation and stored in a local environment file. `backend/.env` is ignored by Git, but that does not undo exposure.

**Impact:** unauthorized database access if the credential is reused or captured elsewhere.

**Action:** reset the Supabase database password, update Render `DATABASE_URL`, update the local ignored file, and verify that no logs or screenshots contain the old value. Never include the password in source or issue reports.

### High — production environment is not automatically sourced from local files

The application loads `backend/.env` through the settings module. Render services do not read a developer's local file; `render.yaml` marks sensitive values as `sync: false` or references them from the web service.

**Evidence:** `backend/app/config/settings.py`, `render.yaml` environment definitions.

**Impact:** a successful local connection does not prove Render has the same values. Missing or stale `DATABASE_URL`, `SUPABASE_*`, `CORS_ORIGINS`, or `REDIS_URL` causes startup, authentication, or request failures.

**Action:** enter/import values in the Render dashboard, redeploy after changes, and keep production CORS limited to the deployed frontend origin.

### High — model weights are not shipped with the deployment

The two inference files are ignored by Git (`backend/models/*.pt`, `.pth`, `.onnx`, `.engine`). `render.yaml` only sets their expected paths; it does not download or mount them.

**Impact:** the worker starts without usable models and inference jobs fail with `ModelLoadError` unless files are placed on the service filesystem first.

**Action:** provision the exact files from private object storage during build/startup or attach a persistent disk. Verify checksums and run one real inference before enabling users.

### High — ML build footprint is large for the selected Render plan

`backend/requirements.txt` installs Torch, TorchVision, and Ultralytics. The dependency set is large; the Render build previously reported a multi-gigabyte installation.

**Impact:** long builds, high disk/RAM use, and possible failures on a small CPU service. Both API and worker install the full ML stack.

**Action:** use a dedicated worker requirements/image, pin CPU-only wheels from the appropriate index, and avoid installing inference-only packages in the API service where possible. Confirm final image size and memory use.

### High — no live production-like integration test

The suite uses application fixtures and local/mocked services. It does not prove Render can reach Supabase over the pooler, authenticate with Supabase JWTs, access Storage, connect to Redis, or execute an RQ job with provisioned models.

**Impact:** configuration, TLS, permission, and service-to-service failures may appear only after deployment.

**Action:** run a staging smoke test covering health, wake-up, login, upload, report creation, queued inference, result retrieval, and worker recovery.

### Resolved — outbox relay runs once per API process

`backend/app/__init__.py` starts `_maybe_start_outbox_relay()`, and `backend/app/services/inference/relay.py` creates a daemon thread. Render runs Gunicorn with two workers, so two relay threads poll the same database.

The job code is intended to be safe when called repeatedly, and the worker also performs recovery, so duplicate jobs are not proven here. It does create duplicated polling and complicates process lifecycle behavior.

**Resolution:** `render.yaml` now sets `OUTBOX_RELAY_ENABLED=false` for the web service. The dedicated inference worker continues the heartbeat/recovery sweep, while request handlers can still dispatch newly-created jobs. Monitor duplicate enqueue attempts after deployment.

### Medium — browser tokens are stored in `localStorage`

`frontend/src/services/api.ts` stores access and refresh tokens in `localStorage`.

**Impact:** a successful XSS can read the tokens and impersonate a user.

**Action:** consider HttpOnly, Secure, SameSite cookie-based refresh/session handling. At minimum, maintain strict output encoding, dependency hygiene, and a strong CSP.

### Resolved — Content Security Policy was not enforced

The backend sets `nosniff`, `DENY`, referrer policy, Permissions Policy, and production HSTS, but no `Content-Security-Policy` is configured.

**Impact:** browser-side injection has fewer containment controls, especially with localStorage tokens.

**Resolution:** `frontend/vercel.json` now emits a baseline CSP covering same-origin scripts, styles, images, fonts, API connections, and frame/form restrictions. Revisit `connect-src` if the deployed API uses a non-HTTPS development origin.

### Medium — rate limiting depends on Redis in production

Production correctly rejects a non-Redis rate-limit backend, while local/degraded operation can fall back to process-local memory.

**Impact:** process-local limits are not shared across Render instances.

**Action:** keep `RATE_LIMIT_BACKEND=redis` and a reachable `REDIS_URL` on every production service; alert on Redis loss.

### Medium — migration/start command is operationally brittle

The Render web start command runs migrations, seed data, and Gunicorn in one shell command:

```text
flask --app app db upgrade && flask --app app seed && gunicorn ...
```

Any migration or seed failure means the web process never binds a port. The PostGIS migration was updated for the Supabase ownership/event-trigger failure, but it has not been run against the production database in this audit.

**Action:** test migrations on a staging clone first. Consider a separate pre-deploy migration job, with backups and a rollback procedure.

### Medium — local defaults can be unsafe if copied to production

The code supports local SQLite/automatic queue behavior and localhost CORS defaults. Production validation rejects several unsafe combinations, but copying a local environment wholesale can still produce incorrect origins, disabled inference, or missing cloud settings.

**Action:** maintain a checked, non-secret production variable checklist and validate it before each Render deploy.

### Low — frontend bundle is above Vite's warning threshold

The production JavaScript bundle is approximately 1.34 MB uncompressed and 348 KB gzip, triggering Vite's large-chunk warning.

**Action:** lazy-load large routes, split vendor-heavy modules, and recheck bundle size after feature releases.

### Low — no formal ML quality baseline is present

The pipeline has unit coverage and explainable scoring code, but the audit did not find a versioned labeled evaluation set or acceptance metrics for the detector models.

**Impact:** deployment can be technically healthy while prediction quality regresses unnoticed.

**Action:** version a privacy-safe validation set and publish precision/recall, confidence, latency, and failure-rate thresholds.

## Positive controls already present

- Production requires Redis/RQ and a strong `SECRET_KEY`.
- Production rate limiting is required to use Redis.
- The wake-up endpoint is implemented and can be protected with `WAKEUP_TOKEN`.
- Request IDs and structured request logging are present.
- Security response headers and production HSTS are set.
- Transactional outbox and stale-job recovery paths are covered by tests.
- The migration checks for an existing PostGIS extension before creating it.
- Local dependency consistency and frontend production build checks pass.

## Fixes applied in this audit

- Disabled the Render web-service outbox relay so Gunicorn workers do not each start a polling thread; recovery remains on the dedicated worker.
- Added a baseline CSP to the Vercel frontend headers.
- Re-ran the backend suite: 154 tests passed.
- Re-ran the frontend production build successfully; the existing large-bundle warning remains.

## Release checklist

1. Rotate the exposed Supabase database password and update Render `DATABASE_URL` using the pooler URL with the password URL-encoded.
2. Populate every `sync: false` variable in `render.yaml` on the web service and inherit it to the worker where required.
3. Set production `CORS_ORIGINS` to the exact frontend origin(s), not localhost.
4. Set a random `WAKEUP_TOKEN` if the wake endpoint should not be public.
5. Provision and checksum both model files on the worker.
6. Run `flask --app app db upgrade` against staging, then deploy.
7. Execute health → wake-up → auth → upload → report → queued inference → result.
8. Monitor migration errors, Redis connectivity, worker heartbeats, model-load failures, and duplicate dispatches.

## Recommended priority order

**P0:** rotate the exposed credential; populate and verify Render secrets; provision model weights.  
**P1:** run a staging end-to-end deployment; reduce/split the ML image; define relay ownership.  
**P2:** add CSP and evaluate cookie-based sessions; add ML quality gates.  
**P3:** split frontend chunks and add browser/mobile performance checks.

