# Pavexa API Reference (v1)

Base URL (local development): `http://127.0.0.1:5000/api/v1`

## 1. Conventions

### Response envelope

Success (single resource or action):

```json
{ "success": true, "data": { "...": "..." }, "meta": { "message": "Optional." } }
```

Success (paginated list):

```json
{
  "success": true,
  "data": [ { "...": "..." } ],
  "meta": { "pagination": { "page": 1, "per_page": 20, "total": 57, "pages": 3 } }
}
```

Error:

```json
{
  "success": false,
  "error": {
    "code": "validation_error",
    "message": "The submitted data is invalid.",
    "details": [ { "field": "email", "message": "Enter a valid email address." } ]
  }
}
```

### Status codes and error codes

| HTTP | `error.code` | When |
|------|--------------|------|
| 400 | `bad_request` | Malformed request |
| 401 | `unauthenticated`, `session_expired` | Missing, invalid or expired token |
| 403 | `forbidden`, `privileged_role_not_allowed` | Wrong role, missing admin permission, outside jurisdiction, non-citizen signup field |
| 404 | `not_found` | Resource missing or not visible to the caller |
| 405 | `method_not_allowed` | Unsupported method |
| 409 | `conflict` | Duplicate email/name/code, report already linked, active assignment exists, ticket-linked report cannot be changed |
| 413 | `payload_too_large` | Upload above `MAX_CONTENT_LENGTH_MB` |
| 422 | `validation_error` | Field validation failed, invalid status transition |
| 502 / 503 | `external_service_error`, `auth_service_unavailable` | Supabase unreachable |

### Authentication

Send `Authorization: Bearer <access_token>` on protected endpoints. Tokens come from `/auth/login`, `/auth/register` or `/auth/refresh`.

### Roles and permissions

- Roles: `citizen`, `authority`, `admin`.
- Admin permissions: `users.manage`, `jurisdictions.manage`, `scoring.manage`, `audit.read`, `tickets.manage`, `hotspots.manage`, `reports.read`. A full admin (`permissions: null`) holds all of them.
- Scope: citizens see their own reports; authority users see only their jurisdiction; admins see everything.
- `A` = administrator with the named permission required; "authority" alone passes by role.

### Pagination and filters

List endpoints accept `page` (default 1) and `per_page` (default 20, max 100). Invalid values fall back to defaults. Filters are listed per endpoint.

### Common date format

All timestamps are ISO-8601 UTC strings (for example `2026-12-27T12:00:00+00:00`). IDs are UUID strings.

### Location

Coordinates are `latitude` / `longitude` numbers (WGS84). Responses return `location: { "latitude": ..., "longitude": ... }`.

## 2. Health and files

| Method | Path | Access | Description |
|--------|------|--------|-------------|
| GET | `/health` | Public | `{status, database, service, auth_provider}`; 503 when the database is unavailable. |
| GET | `/files/<path>` | Public | Serves locally stored uploads (only when local storage is active). Blocks path traversal. |

## 3. Authentication (`/auth`)

| Method | Path | Access | Body / notes |
|--------|------|--------|--------------|
| POST | `/auth/register` | Public | `{email, password, full_name, phone?}`. Creates a **citizen** only. Sending a non-citizen `role`, `permissions`, `jurisdiction_id` or `is_active` → 403. Returns `{user, tokens}` (201). |
| POST | `/auth/login` | Public | `{email, password}` → `{user, tokens}`. Inactive accounts → 403. Wrong credentials → 401. |
| POST | `/auth/refresh` | Public | `{refresh_token}` → `{tokens}`. Invalid/expired refresh token → 401 `session_expired`. |
| POST | `/auth/logout` | Signed in | Best-effort provider sign-out → `{logged_out: true}`. |
| GET | `/auth/me` | Signed in | Full current user object. |
| PATCH | `/auth/me` | Signed in | `{full_name?, phone?, preferred_language?}` → updated user. |

`tokens` = `{access_token, refresh_token, token_type: "bearer", expires_in}`.

User object:

```json
{
  "id": "uuid", "email": "user@example.com", "full_name": "Name", "phone": null,
  "role": "citizen | authority | admin",
  "jurisdiction_id": "uuid | null", "jurisdiction": {"id": "uuid", "name": "Central", "code": "CENTRAL"} | null,
  "permissions": ["users.manage", "..."],
  "is_active": true, "last_login_at": "iso | null", "created_at": "iso", "updated_at": "iso",
  "profile": {"user_id": "uuid", "avatar_url": null, "preferred_language": "en", "notification_preferences": {}}
}
```

`permissions` lists the effective admin permissions (empty for non-admins).

Password rule: at least 8 characters with at least one letter and one digit.

## 4. Users (`/users`)

| Method | Path | Access | Description |
|--------|------|--------|-------------|
| GET | `/users/assignable` | Authority, Admin | Active authority users for ticket assignment. Authority: own jurisdiction. Admin: optional `?jurisdiction_id=`. Returns user summaries. |
| GET | `/users` | `users.manage` | Paginated users. Filters: `role`, `jurisdiction_id`, `search` (name/email), `is_active` (`true`/`false`), `page`, `per_page`. |
| POST | `/users` | `users.manage` | Create a staff account. |
| GET | `/users/{id}` | `users.manage` | One user. |
| PATCH | `/users/{id}` | `users.manage` | Update name, phone, role, jurisdiction, permissions, `is_active`. |
| DELETE | `/users/{id}` | `users.manage` | Deactivate (soft) a user. |

Create payload:

```json
{
  "email": "authority@example.com", "password": "StrongPass1", "full_name": "Field Officer",
  "phone": "+910000000000", "role": "authority",
  "jurisdiction_id": "uuid (required for authority, ignored/must be null for admin)",
  "permissions": null
}
```

- Public registration cannot create staff; this endpoint is the only API path for it (plus `flask create-admin`).
- `permissions`: `null` = all permissions; a list of keys = restricted admin; applies to `admin` only.
- An admin cannot demote, deactivate or delete their own account (422).
- Deactivating a user blocks sign-in immediately.

## 5. Jurisdictions (`/jurisdictions`)

| Method | Path | Access | Description |
|--------|------|--------|-------------|
| GET | `/jurisdictions/public` | Public | Active jurisdictions as summaries `{id, name, code}` for signup/report forms. |
| GET | `/jurisdictions` | Signed in | Full list. `?include_inactive=true` is honoured for admins only. |
| POST | `/jurisdictions` | `jurisdictions.manage` | Create. |
| PATCH | `/jurisdictions/{id}` | `jurisdictions.manage` | Update. |
| DELETE | `/jurisdictions/{id}` | `jurisdictions.manage` | Soft delete; 409 if the jurisdiction still has tickets or users. |

Create/update payload:

```json
{
  "name": "Central Zone", "code": "CENTRAL", "description": "Optional",
  "center_latitude": 28.61, "center_longitude": 77.20,
  "boundary": {"type": "Polygon", "coordinates": [[[77.1, 28.5], [77.3, 28.5], [77.3, 28.7], [77.1, 28.7], [77.1, 28.5]]]},
  "is_active": true
}
```

- `code`: 2–30 characters, letters/digits/`_`/`-`, stored upper-case, unique (case-insensitive).
- `center_latitude` and `center_longitude` must be given together.
- `boundary`: GeoJSON Polygon or POLYGON WKT string (optional).
- `name` is unique (case-insensitive). Duplicate name/code → 409.

## 6. Road segments (`/road-segments`)

| Method | Path | Access | Description |
|--------|------|--------|-------------|
| GET | `/road-segments` | Authority; `A(jurisdictions.manage)` | List. Query: `jurisdiction_id` (admin), `include_inactive=true`. Authority users see only their jurisdiction. |
| POST | `/road-segments` | Authority; `A(jurisdictions.manage)` | Create in own jurisdiction (admin must give `jurisdiction_id`). |
| PATCH | `/road-segments/{id}` | Authority; `A(jurisdictions.manage)` | Update. |

Fields: `jurisdiction_id`, `name`, `road_code` (unique per jurisdiction, optional), `road_class`, `geometry` (GeoJSON LineString or WKT), `length_m`, `is_active`.

## 7. Reports (`/reports`)

Independent citizen observations. Statuses: `submitted`, `under_review`, `linked_to_ticket`, `resolved`, `rejected`, `withdrawn`.

| Method | Path | Access | Description |
|--------|------|--------|-------------|
| POST | `/reports` | Citizen | Submit a report (201). |
| GET | `/reports` | Citizen (own); Authority (jurisdiction); `A(reports.read)` | Paginated list. Filters: `status`, `damage_type`, `jurisdiction_id` (admin only), `search` (reference/description), `page`, `per_page`. |
| GET | `/reports/{id}` | Citizen (own); Authority (jurisdiction); `A(reports.read)` | Report with images and linked ticket summary. Out-of-scope access → 403. |
| POST | `/reports/{id}/images` | Citizen (owner) | `multipart/form-data` with `file`. Allowed while `submitted`/`under_review`, max 5 images, JPEG/PNG/WebP up to 10 MB. |
| PATCH | `/reports/{id}/status` | Authority (jurisdiction); `A(reports.read)` | Body `{status: "under_review" | "rejected" | "resolved", reason?}`. 409 if the report is linked to a ticket. |
| POST | `/reports/{id}/withdraw` | Citizen (owner) | Sets `withdrawn`. Not allowed when linked to a ticket or already resolved/rejected. |
| DELETE | `/reports/{id}` | Citizen (owner) | Soft delete. Only while `status = submitted` and not linked. |

Create payload:

```json
{
  "description": "Deep pothole near the school gate (5-2000 chars)",
  "damage_type": "D40",
  "severity_claim": "high",
  "latitude": 28.6139, "longitude": 77.2090,
  "address_text": "Optional landmark",
  "jurisdiction_id": "uuid (required, must be active)",
  "road_segment_id": "uuid (optional, must belong to the jurisdiction)",
  "client_uuid": "optional idempotency key"
}
```

- `damage_type`: `D00`, `D10`, `D20`, `D40` or `unknown` (default).
- `severity_claim`: `low`, `medium`, `high`, `critical` or omitted.
- A repeated `client_uuid` from the same reporter returns the existing report instead of creating a duplicate.

Report object adds `images` (each with `url`) and `ticket` (`{id, ticket_number, status, priority}` or `null`).

## 8. Tickets (`/tickets`)

Maintenance jobs. Access: authority users in the ticket's jurisdiction, or `A(tickets.manage)`. Statuses: `open`, `triaged`, `assigned`, `in_progress`, `resolved`, `closed`, `rejected`.

| Method | Path | Description |
|--------|------|-------------|
| GET | `/tickets` | Paginated summaries. Filters: `status`, `priority`, `jurisdiction_id` (admin), `search` (number/title), `page`, `per_page`. Summaries include `assignee` (active assignment). |
| POST | `/tickets` | Create a ticket, optionally linked to reports (201). |
| GET | `/tickets/{id}` | Full ticket: reports with reporters and images, assignments, status history, evidence. |
| PATCH | `/tickets/{id}` | Update fields; recalculates score when score inputs change. |
| POST | `/tickets/{id}/status` | Status transition. |
| POST | `/tickets/{id}/assignments` | Assign an authority user (201). |
| PATCH | `/tickets/{id}/assignments/{assignmentId}` | Accept, complete or cancel an assignment. |
| POST | `/tickets/{id}/evidence` | Upload repair evidence (`multipart/form-data`: `file`, `evidence_type?`, `note?`). |

Create payload:

```json
{
  "title": "Repair pothole at Market Road",
  "description": "Optional details",
  "damage_type": "D40",
  "priority": "high",
  "verified_severity": "high",
  "jurisdiction_id": "uuid (admin: required; authority: defaults to own, other values → 403)",
  "road_segment_id": "uuid (optional)",
  "latitude": 28.6139, "longitude": 77.2090,
  "report_ids": ["uuid", "uuid"]
}
```

Rules:

- `latitude` and `longitude` must be given together. If omitted, the location of the first linked report is used. Without either, 422.
- `priority` omitted → derived from the scoring model (`low`/`medium`/`high`/`critical`).
- `verified_severity` replaces citizen severity claims in scoring.
- `report_ids`: every report must exist, be in the ticket's jurisdiction, not withdrawn and not already linked. First id becomes the primary report. Linked reports move to `linked_to_ticket`; their reporters get a notification.
- `damage_type` omitted/unknown → taken from the first linked report with a known type, else `unknown`.

Update (`PATCH`) accepts any of: `title`, `description`, `damage_type`, `priority`, `verified_severity`, `road_segment_id`, `jurisdiction_id` (admin only), `latitude` + `longitude` together, `recalculate_priority: true`. Changing `damage_type` or `verified_severity` (or requesting recalculation) recomputes `priority_score`/`severity_score` and, if `priority` was not sent, the priority band.

Status change: `POST /tickets/{id}/status` with `{status, reason?}`. Allowed transitions:

```
open → triaged, rejected
triaged → assigned, in_progress, rejected
assigned → in_progress, triaged
in_progress → resolved, assigned
resolved → closed, in_progress
closed, rejected → (none)
```

Side effects: history row appended; linked reporters notified; `resolved`/`closed` set linked reports to `resolved`; `rejected` sets them to `rejected`; resolving completes the active assignment; moving to `triaged`/`rejected` cancels an active assignment; moving to `in_progress` accepts an assigned one; `resolved_at` is set on resolution.

Assignment: `POST /tickets/{id}/assignments` with `{assignee_id, notes?}`.

- Assignee must be an active authority user in the ticket's jurisdiction.
- The ticket must not be resolved/closed/rejected and must not already have an active assignment (409).
- Assigning an `open`/`triaged` ticket moves it to `assigned`; the assignee is notified.

Assignment update: `PATCH /tickets/{id}/assignments/{assignmentId}` with `{status: "accepted" | "completed" | "cancelled", notes?}`.

- `accepted`: only the assignee (or admin); only from `assigned`; moves an `assigned` ticket to `in_progress`.
- `completed`: assignee, admin, or an authority user in the ticket's jurisdiction; from `assigned`/`accepted`.
- `cancelled`: assignee, admin or authority in jurisdiction; moves an `assigned` ticket back to `triaged`; assignee is notified.

Evidence: `multipart/form-data` `file` + optional `evidence_type` (`completion` default, `verification`, `inspection`) + `note`. Same image limits as report images. Response includes `url`.

## 9. Hotspots (`/hotspots`)

Access: authority (own jurisdiction) or `A(hotspots.manage)`. Phase 1 = storage and listing; automatic clustering is Phase 2.

| Method | Path | Description |
|--------|------|-------------|
| GET | `/hotspots` | Paginated list ordered by risk score. Filters: `status` (`active`/`monitoring`/`resolved`), `jurisdiction_id` (admin), `page`, `per_page`. |
| POST | `/hotspots` | Create (201). Body: `{name, jurisdiction_id (required for admin, default own for authority), road_segment_id?, latitude?, longitude?, radius_m?, risk_score?, status?}`. `radius_m` 10–50000, `risk_score` 0–100. |

## 10. Scoring (`/scoring`)

| Method | Path | Access | Description |
|--------|------|--------|-------------|
| GET | `/scoring/meta` | Admin (any) | Factor keys, default factors, default priority thresholds, permission descriptions. |
| GET | `/scoring/configurations` | `scoring.manage` | All configurations with factors, ordered by name and version. |
| GET | `/scoring/configurations/active` | `scoring.manage` | Active configuration; seeds the default one if none exists. |
| POST | `/scoring/configurations` | `scoring.manage` | Create a new version (201). |
| POST | `/scoring/configurations/{id}/activate` | `scoring.manage` | Make this configuration active (deactivates the previous one). |
| PATCH | `/scoring/factors/{id}` | `scoring.manage` | Update `weight` (0–1), `parameters` (JSON object) and/or `label`. |

Create configuration body:

```json
{
  "name": "Default severity model",
  "description": "What changed and why",
  "activate": true,
  "factors": [
    {"factor_key": "damage_type", "weight": 0.4, "parameters": {"scores": {"D00": 2, "D10": 2, "D20": 3, "D40": 4, "unknown": 1}, "scale_max": 4}},
    {"factor_key": "reported_severity", "weight": 0.3, "parameters": {"scores": {"low": 1, "medium": 2, "high": 3, "critical": 4}, "scale_max": 4}},
    {"factor_key": "corroboration", "weight": 0.2, "parameters": {"per_report": 0.5, "max_score": 4}},
    {"factor_key": "recency", "weight": 0.1, "parameters": {"half_life_days": 14}},
    {"factor_key": "priority_thresholds", "weight": 0, "parameters": {"critical": 75, "high": 55, "medium": 35}}
  ]
}
```

- `factors` is optional: when omitted, the default factor set is cloned. `version` increments per configuration name.
- At most one configuration is active (database-enforced).
- Score formula and defaults are in `docs/ARCHITECTURE.md` §8.

## 11. Notifications (`/notifications`)

Signed-in users only; always limited to the caller's own notifications.

| Method | Path | Description |
|--------|------|-------------|
| GET | `/notifications` | Paginated; `?unread_only=true`. |
| PATCH | `/notifications/{id}/read` | Mark one as read (404 if not the caller's). |
| POST | `/notifications/read-all` | Marks all unread as read → `{updated}`. |

Notification fields: `id, user_id, type (report_update|ticket_update|assignment|system), title, body, entity_type, entity_id, is_read, read_at, created_at`.

## 12. Audit logs (`/audit-logs`)

| Method | Path | Access | Description |
|--------|------|--------|-------------|
| GET | `/audit-logs` | `audit.read` | Paginated, newest first. Filters: `action` (exact), `entity_type`, `actor_id`, `page`, `per_page`. Each entry includes the actor summary. |

Typical actions: `auth.register`, `auth.login`, `auth.logout`, `user.create`, `user.update`, `user.deactivate`, `jurisdiction.create/update/delete`, `road_segment.create/update`, `report.create/delete/withdraw/status_change/image_added`, `ticket.create/update/assign/assignment_update/status_change/evidence_added`, `hotspot.create`, `scoring.configuration_create/activate/factor_update`.

## 13. Dashboards (`/dashboard`)

| Method | Path | Access | Response `data` |
|--------|------|--------|-----------------|
| GET | `/dashboard/citizen` | Citizen | `{summary: {total_reports, by_status, linked_tickets, unread_notifications}, recent_reports: [...]}` |
| GET | `/dashboard/authority` | Authority | `{summary: {total_tickets, open_tickets, critical_tickets, resolved_tickets, pending_reports, active_hotspots, team_members, unread_notifications}, tickets_by_status, tickets_by_priority, recent_tickets, map_points}` — all scoped to the caller's jurisdiction; empty when unassigned. |
| GET | `/dashboard/admin` | Admin (any) | `{summary: {total_users, total_reports, total_tickets, total_jurisdictions, total_road_segments, active_hotspots}, users_by_role, tickets_by_status, reports_by_status, recent_audit}` |

`map_points` items: `{id, ticket_number, title, status, priority, priority_score, location}`.

## 14. Quick examples

```bash
# Sign in
curl -s -X POST http://127.0.0.1:5000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@example.com","password":"StrongPass1"}'

# Create a jurisdiction (admin token)
curl -s -X POST http://127.0.0.1:5000/api/v1/jurisdictions \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"name":"Central Zone","code":"CENTRAL"}'

# Submit a report (citizen token)
curl -s -X POST http://127.0.0.1:5000/api/v1/reports \
  -H "Authorization: Bearer $CITIZEN_TOKEN" -H "Content-Type: application/json" \
  -d '{"description":"Large pothole near the bus stop","damage_type":"D40","severity_claim":"high","latitude":28.6139,"longitude":77.209,"jurisdiction_id":"'"$JURISDICTION_ID"'"}'

# Create a ticket from that report (authority token)
curl -s -X POST http://127.0.0.1:5000/api/v1/tickets \
  -H "Authorization: Bearer $AUTHORITY_TOKEN" -H "Content-Type: application/json" \
  -d '{"title":"Repair pothole at bus stop","report_ids":["'"$REPORT_ID"'"]}'
```

## 15. CORS and headers

- Allowed origins: `CORS_ORIGINS` (default `http://localhost:5173`). Methods and headers for API use are allowed; Authorization header is accepted.
- Every response includes `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin` and `X-Request-ID`.

## 16. Phase 2: image analysis

Report photos are analysed asynchronously by the inference worker. The API never waits for inference.

### Submit a report with photos

`POST /reports` (citizen) accepts either JSON or `multipart/form-data`.

Multipart fields: the same report fields as JSON (`description`, `damage_type`, `severity_claim`, `latitude`, `longitude`, `jurisdiction_id`, `address_text`, `client_uuid`) plus up to 5 image files in `images` (also accepted: `image`, `files`, `file`). JPEG, PNG and WebP only; each file up to `MAX_CONTENT_LENGTH_MB` (default 10 MB).

Idempotency: send the `Idempotency-Key` header (max 64 characters) and/or the `client_uuid` field. If both are present they must match (422 otherwise). A repeated key from the same citizen returns the existing report with status 201 and creates no new report, image, job or queue message. The same key from another citizen returns 409.

The response returns at once with `processing_status: "queued"` (or `"no_images"` for a JSON report without photos). Original images are stored unchanged. Inference is queued in the same database transaction (transactional outbox).

```json
{
  "success": true,
  "data": {
    "id": "8f0c...",
    "reference_code": "RPT-...",
    "status": "submitted",
    "processing_status": "queued",
    "requires_manual_review": false,
    "manual_review": { "requested": false, "requested_at": null, "reason": null, "requested_by": null },
    "images": [ { "id": "...", "url": "/api/v1/files/reports/...", "is_primary": true, "width": 1600, "height": 1200 } ],
    "prediction": null
  }
}
```

`GET /reports/{id}` includes `processing_status`, `requires_manual_review`, `manual_review` and a `prediction` summary (`status`, `decision`, `decision_message`, `detected_damage`, `detected_damage_type`, `damage_categories`, `requires_manual_review`, `annotated_preview_url`, `inference_duration_ms`).

### `GET /reports/{id}/status`

Poll this while `processing_status` is `queued` or `processing`. Access: reporter, authority in the same jurisdiction, admin with `reports.read`.

```json
{
  "report_id": "...",
  "reference_code": "RPT-...",
  "processing_status": "queued",
  "requires_manual_review": false,
  "manual_review": { "requested": false, "requested_at": null, "reason": null, "requested_by": null },
  "images_total": 1,
  "images_processed": 0,
  "jobs": [ { "id": "...", "status": "queued", "attempts": 0, "max_attempts": 3, "last_error": null } ],
  "predictions_count": 0,
  "updated_at": "..."
}
```

`processing_status`: `no_images` → `queued` → `processing` → `completed` or `failed`. Job `status`: `pending`, `queued`, `running`, `succeeded`, `failed`. A job waiting for a retry is `pending` with `next_attempt_at`.

### `GET /reports/{id}/predictions`

Same access rules as `/status`. Returns the structured result for all images of the report:

| Field | Meaning |
|-------|---------|
| `report_id` | Report UUID. |
| `processing_status` | Aggregate analysis state. |
| `decision` | `damage_detected`, `no_damage_detected`, `manual_review`, `failed` or `null` while waiting. |
| `decision_message` | User-facing text. The no-damage text is exactly `No damage detected in this image.` |
| `detected_damage` | `true` when at least one accepted box exists; `false` when none; `null` while waiting or failed. |
| `detected_damage_type` | Class code of the highest-confidence accepted box (`D00`, `D10`, `D20`, `D40`). |
| `damage_categories` | Sorted class codes from accepted boxes. |
| `bounding_boxes` | Accepted boxes in original image pixels: `{class_id, class_code, class_label, confidence, x_min, y_min, x_max, y_max, width, height}`. |
| `class_labels` | Human labels matching the accepted boxes, from the model's class mapping. |
| `confidence_scores` | Fused confidence of each accepted box (0–1). |
| `ensemble_metadata` | Verified pipeline settings: main 1088 + TTA, secondary 640, NMS IoU 0.45, WBF IoU 0.55, weights 1:1, class mapping, thresholds, per-stage timings, quality stats. |
| `model_versions` | Weight file names with input size/TTA, SHA-256 of both weight files, Ultralytics and Torch versions. |
| `inference_duration` | `{milliseconds, seconds, per_image: [{image_id, milliseconds}]}` measured on the worker, or `null` before the first result. |
| `image_quality_warnings` | `[{code, severity, message, metric, image_id}]`. `severity: "severe"` forces manual review (`low_resolution`, `blurry_image`, `too_dark`, `too_bright`); `low_contrast` is a warning only. |
| `requires_manual_review` | `true` for poor quality, low-confidence-only detections, failed jobs or a requested manual review. |
| `manual_review` | `{requested, requested_at, reason, requested_by}`. |
| `annotated_preview_url`, `annotated_previews` | JPEG preview with accepted boxes drawn on a copy; the original photo is unchanged. |
| `images`, `jobs` | Per-image status and job details. |

Decision rules:

- **A. Damage detected** — at least one box at or above `INFERENCE_CONFIDENCE_THRESHOLD` (default 0.25) and no severe quality warning. Boxes are saved and an annotated preview is created. The report workflow continues normally. Confidence is not a physical severity and never changes ticket severity or priority.
- **B. No damage detected** — good enough image quality, no accepted and no uncertain box. The UI shows `No damage detected in this image.` and states that this does not confirm the road is damage-free. The citizen can request a manual review.
- **C. Uncertain or poor quality** — a severe quality warning, or boxes only between `INFERENCE_LOW_CONFIDENCE_FLOOR` (0.10) and the threshold. The report is marked for manual review, the reason is stored in `decision_reasons` / `image_quality_warnings`. The citizen can add a better photo or request a manual review.

### `POST /reports/{id}/manual-review`

Reporter only (citizens). The report must be `submitted` or `under_review`. Optional body: `{"reason": "..."}` (max 500 characters). Sets `requires_manual_review`, records the reason, notifies the reporter and active authority users of the report's jurisdiction. Repeating the call is idempotent (`already_requested: true`, no extra notifications). Returns 409 for a withdrawn, resolved, rejected or ticket-linked report.

### `GET /health` and `GET /health/inference`

`/health` keeps its Phase 1 fields and adds an `inference` summary (`status`, `queue_backend`, `queue_reachable`, `workers_active`, job counts, `degraded_reasons`). The status is `degraded` when the RQ queue is unreachable or jobs wait with no healthy worker.

`GET /health/inference` returns full detail: queue health, worker heartbeats (`healthy` = heartbeat newer than `WORKER_STALE_AFTER_SECONDS` and not stopped), job counts by status, engine info, thresholds and settings. `flask inference-health` prints the same JSON.

### Inference errors and retries

- Transient failures (inference runtime error, database commit error, storage unavailable): the job returns to `pending` with `next_attempt_at` from `INFERENCE_RETRY_INTERVALS`, up to `INFERENCE_MAX_ATTEMPTS`. The report shows `queued` during backoff.
- Permanent failures (unreadable image, missing file) or exhausted attempts: the job becomes `failed`, a failed prediction row is stored, the report is marked for manual review and the reporter is notified. No partial prediction is kept.
- A worker crash leaves the job `running`; the recovery sweep moves stale jobs back to `pending` (or `failed` when attempts are exhausted). Lost queue entries are re-dispatched.
- A retry or duplicate delivery never creates a second prediction row, notification or ticket.
