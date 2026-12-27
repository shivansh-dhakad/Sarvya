# Citizen-Facing Application (Phase 3)

This document summarizes the citizen portal implementation layered on top of Phase 1 (RBAC, reports, tickets, scoring, notifications) and Phase 2 (asynchronous YOLO26s ensemble inference and manual review).

## Key capabilities

### 1. Mobile-first civic-tech UI
- Light theme only: white cards, subtle grey surfaces, clear typography, large touch targets (≥ 44–48 px on primary actions), minimal visual clutter, no dark mode or unnecessary gradients.
- Fixed bottom navigation on mobile (`Home`, `My reports`, `Report`, `Alerts`, `Profile`) with unread notification badge and safe-area padding; clean horizontal top navigation on desktop.
- Live offline indicator banner when `navigator.onLine` drops.

### 2. Dashboard (`/citizen`)
- Welcome section with prominent **Report Road Damage** CTA.
- Four KPI cards: **Total submitted**, **Under review**, **Active tickets**, **Resolved**.
- Small interactive Leaflet map preview (`map_reports`) showing the citizen's own reports.
- Recent report activity using privacy-redacted thumbnail previews.
- Unsent-draft recovery banner when a previous submission was interrupted.

### 3. Guided reporting (`/citizen/report`)
- **Mandatory context photograph** + **optional detail photograph**.
- Live `getUserMedia` camera capture modal with visual framing guide (`~1.5–3 m when safe`), explicit safety instructions (avoid active traffic lanes, include surrounding road, avoid extreme close-ups / excessive distance, capture in good lighting), and honest disclaimer that the browser cannot accurately measure camera-to-damage distance.
- Gallery upload fallback and retake controls for both slots, with capture timestamps.
- Client-side canvas quality checks (`frontend/src/utils/imageQuality.ts`) for blur, darkness, overexposure, low resolution, and edge cropping advisories — never rejecting reports solely because damage covers a large image area.
- **GPS permission & verification**: explains why location permission is requested, records `gps_accuracy_m`, `captured_at`, `location_source` (`gps` | `manual`), and `location_verified` (`false` for manual locations — visibly marked **Unverified location**). Interactive Leaflet pin fallback when GPS is unavailable or denied.
- **Optional description**, damage category, severity claim, and jurisdiction selector.
- **Duplicate-safe upload retry**: saves draft + photo blobs + `client_uuid` (`Idempotency-Key`) in IndexedDB (`frontend/src/utils/draftStore.ts`) before uploading; network errors keep the exact same `Idempotency-Key` so retrying never creates duplicate reports.
- Post-submission confirmation screen showing Report ID, async processing status, prediction result, manual review status, ticket merge status, and reassurance that citizens do not need to keep the app open while inference executes.

### 4. Privacy protection & signed media
- Backend pipeline (`backend/app/services/privacy_service.py`) preserves original evidence privately and creates a separate redacted copy for citizen previews and dashboard thumbnails.
- Supports optional `cv2.FaceDetectorYN` (YuNet ONNX) / Haar cascades when configured via environment variables (`PRIVACY_FACE_MODEL_PATH`, `PRIVACY_FACE_CASCADE_PATH`, `PRIVACY_PLATE_CASCADE_PATH`), plus a zero-dependency OpenCV fallback for number-plate-like regions (Sobel-X + morphology) and upper-frame face-like regions (YCrCb skin-chroma + geometry/texture checks).
- Always re-encodes the redacted copy from raw pixel arrays so embedded EXIF/GPS metadata is stripped.
- `GET /api/v1/files/<path>` requires either a valid, unexpired HMAC-SHA256 signature (`?exp=<ts>&sig=<hmac>`, 5-minute bucketed expiry) or authorized Bearer authentication. Unauthenticated requests return `401`; tampered/expired signatures return `403`.
- Citizen list and dashboard serializers hide raw private `storage_path` values and expose `redacted_url` / `thumbnail_url`.

### 5. Report history (`/citizen/reports`) & details (`/citizen/reports/:reportId`)
- Filters for **All**, **Pending**, **Under review**, **Active**, **Resolved**, plus search.
- Shows Report ID, submission date, damage category, report status, associated ticket ID (linked to tracking), location (+ unverified badge if manual), last update, and redacted thumbnail.
- Report detail page integrates the Phase 2 `PredictionPanel`, displays privacy redaction status per image role (`context` / `detail`), and links directly to merged/linked tickets.

### 6. Ticket tracking (`/citizen/tickets/:ticketId`) & feedback
- `GET /api/v1/tickets/<ticket_id>/track` returns a sanitized citizen view restricted to reporters linked to that ticket (or authorized staff).
- 7-stage vertical timeline: **Submitted → AI processing → Verified → Assigned → Repair in progress → Repair submitted → Closed**.
- Displays authority updates, repair evidence, and merged-report notice.
- `POST /api/v1/tickets/<ticket_id>/feedback` lets linked citizens **confirm** or **dispute** a submitted repair (`confirm_repair` / `dispute_repair`).
  - Confirming a repair records feedback and notifies authorities, **never closing the ticket alone**.
  - Disputing requires a reason and notifies authorities for review and possible reopening.
- `POST /api/v1/tickets/<ticket_id>/reports` lets authorities merge additional reports into an existing ticket.

### 7. Notifications
- In-app notifications emitted for:
  - `report_received`
  - `ai_processing_completed`
  - `ticket_created`
  - `report_merged`
  - `repair_assigned`
  - `repair_started`
  - `repair_completed`
  - `ticket_closed`
  - `ticket_reopened`
  - `manual_review_requested`
  - `citizen_feedback`
- `GET /api/v1/notifications/unread-count` powers the navigation badge.
- `notification_service.register_channel_handler(channel, fn)` provides a pluggable hook for adding `email` or `push` delivery later.

### 8. Internationalization (English & Hindi)
- Centralized typed translation dictionaries: `frontend/src/i18n/translations/en.ts` and `frontend/src/i18n/translations/hi.ts`.
- `I18nProvider` / `useTranslation()` persists selection in `localStorage` and syncs with `user.profile.preferred_language`.
- Compact `EN | हि` toggle in the citizen header and profile page.

## Verification
- Database migration: `backend/migrations/versions/a4d8e2c1b703_phase3_citizen_portal.py` (revises `9c1f2b7d4e60`).
- Backend tests: `tests/test_citizen_portal.py` + all Phase 1 & Phase 2 API tests (`tests/test_auth.py`, `tests/test_authorization.py`, `tests/test_workflow.py`, `tests/test_inference_api.py`).
- Frontend build: `npm run typecheck && npm run build`.
