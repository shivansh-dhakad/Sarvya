# Pavexa Inference Service and Background Processing (Phase 2)

## 1. Verified reference pipeline

The original repository `shivansh-dhakad/DataSprint-2.0-Road-Damage-Detection` (`inference.py`) was inspected before integration. The delivered configuration is:

| Item | Verified value |
|------|----------------|
| Main model | `backend/models/yolo26s(1024).pt` at image size 1088, TTA on (`augment=True`), NMS IoU 0.45, raw conf 0.001, `max_det` 100 |
| Secondary model | `backend/models/yolo26s(640).pt` at image size 640, no TTA, same NMS and conf |
| Fusion | Weighted Box Fusion from the reference `wbf_image`: per class, IoU 0.55, model weights 1:1, fused score = mean(member scores) × (members / models), top 100 boxes |
| Classes | Taken from the loaded model's `names`: `0: D00`, `1: D10`, `2: D20`, `3: D40` |
| Colour order | RGB array reversed to BGR for Ultralytics, same as the reference |
| Head switch | `end2end=False` is passed (with a fallback for older Ultralytics) to keep classic NMS, as tuned |

Models load once per worker process. Weight files are never modified; tests assert their SHA-256 hashes (`70f3f8e9...` main, `fca63248...` secondary).

Justified additions outside the reference:

- EXIF orientation is applied before inference, so portrait phone photos are not analysed sideways.
- Images whose longest side exceeds `INFERENCE_MAX_WORKING_DIMENSION` (default 2048) are downscaled for inference only; box coordinates are mapped back to original pixels. Typical street photos are below this limit and go through unchanged.
- Model input is clamped to `[0, width] × [0, height]`; non-finite boxes and unknown classes are dropped.
- Annotated previews are drawn with OpenCV on a copy and saved as JPEG at quality 85. The stored original is untouched.

## 2. Code map

```
backend/app/services/inference/
  config.py       InferenceSettings built from app config / env
  detector.py     EnsembleDetector: load, warm-up, TTA main + secondary + WBF (one instance per process, RLock)
  engine.py       Process-wide engine singleton (get_engine / set_engine / reset_engine)
  wbf.py          Reference iou_vec / wbf_image (verbatim algorithm)
  preprocess.py   decode_rgb (EXIF), prepare_working_copy (downscale + scale factors)
  quality.py      brightness, contrast, Laplacian sharpness, resolution gates
  predictions.py  normalize_detections, decide (damage / no damage / manual review)
  annotate.py     render_annotated_preview
  queue.py        RQQueue (Redis + RQ), LocalQueue (dev fallback), MemoryQueue (tests)
  jobs.py         Outbox dispatch, atomic claim, process, retry/fail, recovery, worker heartbeat
  worker.py       Dedicated worker process: load models once, heartbeat, RQ SimpleWorker/Worker
  worker_entry.py RQ entry point `run_inference_job(job_id)`
  relay.py        API-process outbox relay thread
  health.py       Health snapshots for /health and /health/inference
backend/app/services/inference_service.py   Status, predictions, manual review (API-facing)
```

## 3. Asynchronous flow

1. `POST /api/v1/reports` validates input and stores the original image(s).
2. In **one database transaction** it inserts the report, image rows and one `inference_jobs` row per image (`status = pending`). That row is the transactional outbox record.
3. The response returns at once: report id + `processing_status: "queued"`.
4. After commit, `dispatch_pending_jobs()` moves `pending → queued` (compare-and-set with the `version` optimistic lock) and enqueues an RQ job `infer-<job_id>-a<attempt>`.
5. The worker claims one job atomically (`pending|queued → running`, `attempts += 1`) and runs inference outside any transaction.
6. It persists the prediction, marks the job `succeeded`, recomputes the report status, and creates the notification and audit rows in one transaction.
7. The frontend polls `GET /reports/{id}/status` (or `/predictions`) every 3 seconds while the status is `queued` or `processing`.

The API process never runs model inference in request handling.

## 4. Durability, retries and crash recovery

- **Outbox:** if Redis is down at enqueue time, the job row stays `pending` with `last_error = enqueue_failed: ...`; the report is still accepted. The API relay thread (`OUTBOX_RELAY_ENABLED=true`, every `OUTBOX_SWEEP_INTERVAL_SECONDS`) and the worker heartbeat thread both call `recover_stale_jobs()`, which dispatches due pending jobs.
- **Retries:** transient errors (inference runtime error, database commit error, storage unavailable) put the job back to `pending` with `next_attempt_at` from `INFERENCE_RETRY_INTERVALS` (default 10, 30, 60 s) up to `INFERENCE_MAX_ATTEMPTS` (default 3). The report shows `queued` during backoff.
- **Permanent failures:** unreadable image or missing file → `failed` immediately. Exhausted attempts → `failed`. A failed prediction row is stored, the report is marked for manual review and the reporter is notified.
- **Worker crash:** a job left `running` longer than `INFERENCE_STALE_JOB_SECONDS` (default 900) is moved back to `pending` (or `failed` when attempts are exhausted).
- **Lost queue entry:** a `queued` job not present in Redis after the stale timeout is returned to `pending` and re-dispatched.
- **Retry safety:** a retry reuses the same prediction row (unique on `job_id`, `report_image_id` and `(report_id, report_image_id)`), so predictions, notifications and tickets are never duplicated.

## 5. Concurrency and idempotency

- `Idempotency-Key` header and/or `client_uuid` field (max 64 chars, must match if both given). A repeated key returns the existing report and creates nothing. A concurrent duplicate loses the unique-constraint race, rolls back, deletes its uploaded files and returns the winner's report.
- Job state changes are SQL `UPDATE ... WHERE status = <expected> [AND version = <expected>]` compare-and-set statements. A second worker that tries to run an already claimed/finished job returns `duplicate`; a second persist attempt is rejected by the status guard and unique constraints.
- Each worker process has its own detector instance. One process never runs two inferences on the same instance at the same time (re-entrant lock).
- SQLite uses a 30 s lock timeout; production targets PostgreSQL.

## 6. Performance notes

- Models load and warm up once per worker process, not per request (`load_seconds`, `warmup_seconds` are logged).
- Device defaults to `auto`: CUDA if available, otherwise CPU. No GPU is assumed.
- Original images are stored unchanged. Large images are downscaled to at most 2048 px on the longest side for inference only. Previews are JPEG-compressed.
- Inference latency is measured (`timings` stages and `inference_duration_ms`) and returned in `inference_duration`.
- RQ concurrency: run one worker process per available GPU, or a small number of CPU workers. Each process loads its own ~2-model copy; do not start more workers than the hardware can hold.
- Real-model timings measured locally on CPU (Windows, Python 3.13): both models load in under 1 s, first full main@1088+TTA pass about 10 s, secondary@640 about 0.4 s per image. GPU latency was not measured (no GPU available).

## 7. Worker health monitoring

`inference_workers` stores one row per worker (`worker_id`, host, pid, device, status, `engine_loaded`, processed/failed counters, `last_heartbeat_at`). The worker updates it on start, during jobs and on a heartbeat interval. `GET /api/v1/health/inference` shows healthy/stale workers, queue reachability, job counts and settings; `/api/v1/health` includes a compact summary that turns `degraded` when the RQ queue is unreachable or jobs wait with no healthy worker.

## 8. Running it

```bash
# 1. Install backend dependencies (CPU torch is enough)
cd backend
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt

# 2. Database
.venv/Scripts/flask.exe db upgrade

# 3. Production-style queue: set REDIS_URL in backend/.env, then start the worker
.venv/Scripts/python.exe -m app.services.inference.worker

# API (second terminal)
.venv/Scripts/python.exe run.py
```

Useful CLI commands:

| Command | Purpose |
|---------|---------|
| `flask inference-worker [--burst]` | Run the dedicated RQ worker (same as the module command). |
| `flask inference-dispatch` | Hand due pending outbox jobs to the queue. |
| `flask inference-recover` | Recover stale running jobs, re-queue lost jobs, dispatch pending jobs. |
| `flask inference-process-pending [--limit N]` | Process due jobs synchronously (development helper). |
| `flask inference-health` | Print health JSON. |

Without Redis, `QUEUE_BACKEND=auto` falls back to the in-process `LocalQueue` development worker. It uses the same job functions and keeps one engine in the API process. Do not use it in production; production requires `REDIS_URL` and `QUEUE_BACKEND=rq` (the app refuses to start otherwise).

## 9. Settings

All keys are in `backend/.env.example`. The important ones: `QUEUE_BACKEND`, `REDIS_URL`, `RQ_QUEUE_NAME`, `INFERENCE_MAIN_WEIGHTS`, `INFERENCE_SECONDARY_WEIGHTS`, `INFERENCE_DEVICE`, `INFERENCE_MAIN_IMGSZ` (1088), `INFERENCE_SECONDARY_IMGSZ` (640), `INFERENCE_MAIN_TTA`, `INFERENCE_NMS_IOU` (0.45), `INFERENCE_RAW_CONF` (0.001), `INFERENCE_WBF_IOU` (0.55), `INFERENCE_WBF_WEIGHTS` (1.0,1.0), `INFERENCE_MAX_DETECTIONS` (100), `INFERENCE_CONFIDENCE_THRESHOLD` (0.25), `INFERENCE_LOW_CONFIDENCE_FLOOR` (0.10), quality gates (`QUALITY_*`), retry/recovery (`INFERENCE_MAX_ATTEMPTS`, `INFERENCE_RETRY_INTERVALS`, `INFERENCE_STALE_JOB_SECONDS`), worker heartbeat and relay settings.

## 10. Tests and limits

- `backend/tests/test_inference_models.py`: real models load, class mapping, weight hashes, warm-up, engine singleton, ensemble output validity on a real road photo, WBF structure/score/class/IoU/max-det rules, EXIF rotation, downscale mapping, quality gates, decision logic, RQ enqueue/idempotency against an in-process fake Redis.
- `backend/tests/test_inference_api.py`: multipart submission + immediate response, worker persistence/preview/notification, no-damage flow + manual review, poor-quality and low-confidence manual review, idempotency keys, JSON-report compatibility, concurrent duplicate submissions (file-backed SQLite, 4 threads), stale-running crash recovery, exhausted crash failure, lost queue entry requeue, retry then success, exhausted attempts, unreadable image, duplicate execution, database commit failure rollback/retry, enqueue failure + relay dispatch, access control, health endpoints. A stub engine replaces the models here.
- Verified live (Upstash Redis over `rediss://`, RQ 3.1.0, `SimpleWorker` on Windows with `--burst`): a report submitted through the API created a job, dispatch enqueued `infer-<job_id>-a1` in Upstash, and the dedicated worker (`python -m app.services.inference.worker --burst`) loaded both models, processed the job (`succeeded`, prediction `completed`, `damage_detected`, 2 boxes), and RQ recorded `JobStatus.FINISHED` with result `succeeded`. All test keys and temp files were removed. Not verified live: a long-running worker consuming continuously (burst mode was used), worker crash/restart with RQ on Upstash, the `LocalQueue` development fallback in an automated test, and PostgreSQL/Supabase with the new tables.
