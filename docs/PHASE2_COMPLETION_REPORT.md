# Pavexa Phase 2 Completion Report

## Delivered

1. **Verified model integration** — Both YOLO26s models load unchanged from `backend/models/`. The reference ensemble was verified and reused: main `yolo26s(1024).pt` at 1088 with TTA, secondary `yolo26s(640).pt` at 640, NMS IoU 0.45, raw conf 0.001, reference Weighted Box Fusion (IoU 0.55, weights 1:1, top 100), classes from the model (`D00`, `D10`, `D20`, `D40`), RGB input reversed to BGR.
2. **Reusable inference service** — `backend/app/services/inference/` (config, detector, engine, WBF, preprocessing, quality, decisions, preview rendering, queue, jobs, worker, relay, health). Models load and warm up once per worker process.
3. **Structured predictions** — All required keys: `report_id`, `processing_status`, `detected_damage`, `damage_categories`, `bounding_boxes`, `class_labels`, `confidence_scores`, `ensemble_metadata`, `model_versions`, `inference_duration`, `image_quality_warnings`, `requires_manual_review` (plus decision, messages, previews, manual-review state, per-image details).
4. **Three decision outcomes** — Damage detected (saved predictions + annotated preview); no damage (exact message `No damage detected in this image.`, no claim that the road is damage-free, manual review available); uncertain/poor quality (manual review with reasons, retake or continue). Model confidence never sets physical severity or ticket priority.
5. **Asynchronous processing** — Redis + RQ queue, dedicated worker (`python -m app.services.inference.worker` / `flask inference-worker`), job status tracking, retry policy with backoff, permanent-failure handling, worker heartbeat and health endpoints. The API returns immediately with the report id and `processing_status: "queued"`. Durable dispatch uses a transactional outbox (`inference_jobs` rows committed with the report) plus an API relay thread and a worker recovery sweep. A development-only in-process queue is used when no Redis is configured.
6. **Concurrency and duplicate prevention** — `Idempotency-Key` header and `client_uuid`, unique request ids, compare-and-set job transitions with an optimistic lock `version`, unique constraints on predictions (per job, image and report+image), atomic claim, duplicate execution guard, file cleanup on idempotency races, isolated model instance per worker process.
7. **API endpoints** — `POST /api/v1/reports` (JSON or multipart with photos), `GET /api/v1/reports/{id}`, `GET /api/v1/reports/{id}/status`, `GET /api/v1/reports/{id}/predictions`, `POST /api/v1/reports/{id}/manual-review`, plus `GET /api/v1/health/inference`. Existing auth, roles and jurisdiction rules are reused.
8. **Performance** — Inference moved out of request handling, original images stored unchanged, working-copy downscale cap for very large images, JPEG previews, file type/size validation, `auto` device without assuming GPU, measured inference latency, hardware-based worker guidance.
9. **Database** — Alembic revision `9c1f2b7d4e60_phase2_inference.py` adds `inference_jobs`, `inference_predictions`, `inference_workers` and report columns (`processing_status`, `requires_manual_review`, `manual_review_requested_at`, `manual_review_reason`, `manual_review_requested_by`). Upgrade → downgrade → upgrade was verified on SQLite; the dev database was upgraded.
10. **Frontend** — Report submission sends the report and photos in one multipart request with an idempotency key. The citizen report page has an "Automatic image check" panel: polls while queued/processing, shows detected categories, boxes count and annotated preview, the no-damage message with a manual-review button, poor-quality/uncertain reasons with retake guidance, failure state, and requested-review state.
11. **Demo accounts** — `flask --app app seed-demo` creates `citizen@pavexa.demo`, `authority@pavexa.demo` and `admin@pavexa.demo` (password `Demo@1234`) and the `Central Ward` jurisdiction. The login page lists them with one-click sign-in.
12. **Docs and env** — `README.md`, `docs/API.md` (section 16), `docs/INFERENCE.md`, this report, updated `backend/.env.example`, `requirements.txt` and `requirements-dev.txt`.

## Verification

- Backend: **93 pytest tests pass** (53 Phase 1 + 19 real-model/algorithm tests + 21 inference API/worker/concurrency tests). Real-model tests on CPU took about 15 s.
- Frontend: `npm run build` (`tsc --noEmit` + Vite) passes.
- Migration: SQLite upgrade/downgrade/upgrade cycle OK; dev DB upgraded.
- Demo accounts: created in the dev database and each signed in successfully through the local auth service.
- Real model probe: both models loaded; sample road photos produced detections with the expected class mapping.

## Not verified live

- A real Redis server and a long-running RQ worker process. Redis was not installed locally (Docker daemon unavailable). The RQ enqueue/fetch/idempotency path was tested with fakeredis; the worker execution path is the same `process_inference_job` covered by tests; the queue-selection and worker startup code itself was not run against a live Redis.
- The in-process `LocalQueue` development fallback was not covered by an automated test.
- PostgreSQL/Supabase with the new tables (still no live credentials; same limitation as Phase 1).
- Browser interaction on the new prediction panel was not clicked through; only the type-check and production build were verified.
