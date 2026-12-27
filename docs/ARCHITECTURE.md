# Pavexa Architecture (Phase 1)

## 1. System overview

```
             ┌──────────────────────────────────────────────┐
             │  React SPA (frontend/, Vite, TypeScript)     │
             │  Citizen (mobile) · Authority · Administrator │
             └──────────────────┬───────────────────────────┘
                                │ HTTPS, JSON, Bearer JWT
                                │ (Axios, /api/v1)
             ┌──────────────────▼───────────────────────────┐
             │  Flask REST API (backend/app)                 │
             │  routes → middleware (auth, RBAC) → services  │
             │  → SQLAlchemy models → database               │
             └───────┬───────────────┬──────────────┬────────┘
                     │               │              │
          ┌──────────▼───┐  ┌────────▼─────┐  ┌─────▼──────────────┐
          │ PostgreSQL   │  │ Supabase Auth│  │ Supabase Storage   │
          │ + PostGIS    │  │ (production) │  │ (production)       │
          │ (Supabase)   │  │ or local JWT │  │ or backend/uploads │
          └──────────────┘  └──────────────┘  └────────────────────┘
```

Local development and tests substitute SQLite, a local auth provider and local disk storage. The application code does not change between modes.

## 2. Backend structure

```
backend/app/
├── __init__.py          create_app factory: config, extensions, CORS, blueprints, error handlers,
│                        request id + timing logs, security headers, `flask db` migrate config
├── config/settings.py   BaseConfig / DevelopmentConfig / TestingConfig / ProductionConfig
├── extensions.py        db (SQLAlchemy), migrate (Flask-Migrate), cors
├── models/              SQLAlchemy models for all 16 tables
├── routes/              Thin HTTP layer (blueprints) — validation and delegation only
├── services/            Business rules, transactions, authorization scoping, notifications, audit
├── middleware/          authenticate (JWT), RBAC decorators, jurisdiction helpers
├── utils/               errors, responses, validators, geo, security (permissions), serializers, logging
└── cli.py               `flask seed`, `flask create-admin`
```

Request flow: **route → `@authenticate` → role/permission decorator → service (validation, scope check, business rules, audit, notifications) → model/database → response envelope**.

- Routes never trust role, jurisdiction or ownership claims from the client body. They read the authenticated user from `g.current_user`.
- Services own jurisdiction and ownership checks:
  - Citizen: only own reports (`reporter_id == user.id`).
  - Authority: only records where `jurisdiction_id == user.jurisdiction_id`; writes that target a jurisdiction must match it.
  - Administrator: all jurisdictions; may filter by `jurisdiction_id`.

## 3. Configuration

`APP_ENV` selects the config class (`development`, `testing`, `production`). All values come from environment variables (`.env` is loaded from `backend/`). Key rules:

- `DATABASE_URL` set → PostgreSQL (psycopg2). Empty → `sqlite:///backend/instance/pavexa_dev.db`.
- `AUTH_PROVIDER=auto` → Supabase when `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` are both present, else local.
- `AUTH_PROVIDER=local` raises an error when `ENVIRONMENT == "production"`.
- `ProductionConfig` defaults `AUTH_PROVIDER` to `supabase`.

## 4. Authentication

Two interchangeable providers implement the same contract (`services/auth_providers.py`):

| Provider | Account creation | Sign-in | Access token verification |
|----------|------------------|---------|---------------------------|
| `SupabaseAuthProvider` | Admin REST `POST /auth/v1/admin/users` with `email_confirm: true`, service-role key | `POST /auth/v1/token?grant_type=password` with anon key | HS256 with `SUPABASE_JWT_SECRET` if set; otherwise (or on failure) JWKS `ES256`/`RS256` |
| `LocalAuthProvider` | Werkzeug `generate_password_hash` into `users.password_hash` | `check_password_hash` | HS256 with `SECRET_KEY`, issuer `pavexa-local`, audience from config |

`AuthService` coordinates provider calls with the `users` and `user_profiles` tables and writes audit entries. The API endpoints are the same in both modes:

- `POST /api/v1/auth/register` — citizens only. Any attempt to send `role` other than citizen, or `permissions`, `jurisdiction_id`, `is_active`, returns `403 privileged_role_not_allowed`.
- `POST /api/v1/auth/login` → `{user, tokens}`.
- `POST /api/v1/auth/refresh` → new token pair.
- `POST /api/v1/auth/logout` — best-effort provider sign-out.
- `GET /api/v1/auth/me`, `PATCH /api/v1/auth/me`.

Every protected request passes through `middleware/auth.py::authenticate`:

1. Read `Authorization: Bearer <token>`; missing → `401`.
2. Verify the token through the active provider; invalid/expired → `401` (`session_expired` for expired tokens).
3. Load the user row and reject missing, soft-deleted or inactive accounts.
4. Store `g.current_user` and `g.access_token`.

In Supabase mode the `users.id` equals the Supabase Auth user id, so no extra mapping table is needed. Staff accounts (`authority`, `admin`) are created only by an administrator with `users.manage`, or by `flask create-admin` for the first administrator.

### Frontend session handling

`services/api.ts` stores tokens in `localStorage`, adds `Authorization` on every request, and on `401` (once per request) calls refresh, retries the original request, or signs the user out when refresh fails. `AuthContext` restores the session from `GET /auth/me` at start-up.

## 5. Authorization (RBAC)

Defined in `utils/security.py` and `middleware/rbac.py`.

**Roles:** `citizen`, `authority`, `admin`.

**Administrator permissions** (`ALL_ADMIN_PERMISSIONS`):

| Permission | Grants |
|------------|--------|
| `users.manage` | Create/update/deactivate users (`/users` except `/users/assignable`). |
| `jurisdictions.manage` | Create/edit/remove jurisdictions; create/edit road segments. |
| `scoring.manage` | Read and change scoring configurations and factors. |
| `audit.read` | Read `/audit-logs`. |
| `tickets.manage` | Administrator access to ticket endpoints (authority users pass by role). |
| `hotspots.manage` | Administrator access to hotspot endpoints (authority users pass by role). |
| `reports.read` | Administrator access to list/view/review citizen reports (authority users pass by role). |

`users.permissions` semantics:

- `NULL` → all permissions, including ones added later.
- A list → only those permissions (unknown keys are ignored).
- Non-admin users have no admin permissions regardless of the column.

Enforcement decorators:

- `@require_roles(*roles)` — the user's role must be listed.
- `@require_permission(name)` — the user must be an admin holding `name`; otherwise `403` with `details.required_permission`.
- `@require_roles_or_permission(name, *roles)` — listed roles pass by role; an admin needs `name`; other roles are denied.

Frontend route guards (`routes/ProtectedRoute.tsx`) only improve the user experience. They are not a security boundary; every check is repeated on the server.

## 6. Reports and tickets are separate entities

- **Report** (`reports`): one citizen observation, with its own reporter, description, damage claim, severity claim, location, status and original images (`report_images`).
- **DamageTicket** (`damage_tickets`): a maintenance job in a jurisdiction.
- **TicketReport** (`ticket_reports`): links reports to a ticket. `report_id` is unique, so a report belongs to at most one ticket. `is_primary` marks the first linked report.
- Linking (when creating a ticket with `report_ids`, or later) checks: same jurisdiction as the ticket, not already linked, not withdrawn. Linked reports become `linked_to_ticket` and their reporters receive a notification. Reports linked to a ticket cannot be withdrawn or deleted by the citizen.
- Resolving or closing a ticket sets all linked reports to `resolved`; rejecting a ticket sets them to `rejected`.
- Each report keeps its own reporter and images for the whole lifetime of the ticket.

## 7. Ticket workflow

Statuses: `open → triaged → assigned → in_progress → resolved → closed`, plus `rejected` where allowed. Allowed transitions (`TICKET_STATUS_TRANSITIONS`):

| From | To |
|------|----|
| `open` | `triaged`, `rejected` |
| `triaged` | `assigned`, `in_progress`, `rejected` |
| `assigned` | `in_progress`, `triaged` |
| `in_progress` | `resolved`, `assigned` |
| `resolved` | `closed`, `in_progress` |
| `closed`, `rejected` | none |

Every change appends a row to `ticket_status_history` (from, to, actor, reason, optional details) and notifies linked reporters.

Assignments (`ticket_assignments`):

- Only one active (`assigned` or `accepted`) assignment per ticket, enforced by a partial unique index.
- The assignee must be an active authority user in the ticket's jurisdiction.
- Assigning an `open`/`triaged` ticket moves it to `assigned`.
- Accepting an assignment moves the ticket from `assigned` to `in_progress`; resolving the ticket completes the active assignment; moving back to `triaged` or `rejected` cancels it.
- Repair evidence (`repair_evidence`) is stored per ticket (and linked to the active assignment when present) with type `completion`, `verification` or `inspection`.

## 8. Severity and priority scoring

Implemented in `services/scoring_service.py`; stored in `scoring_configurations` and `scoring_factors`; editable by an administrator on the **Scoring model** page.

```
score (0–100) = 100 × Σ(weightᵢ × normalisedᵢ) / Σ(weightᵢ)
```

Default factors:

| Factor | Weight | Normalised input |
|--------|--------|------------------|
| `damage_type` | 0.40 | Class score / 4. `D00` 2, `D10` 2, `D20` 3, `D40` 4, `unknown` 1. |
| `reported_severity` | 0.30 | Highest claim (or verified severity) / 4: `low` 1 … `critical` 4. |
| `corroboration` | 0.20 | `min(report_count × 0.5, 4) / 4`. |
| `recency` | 0.10 | `0.5 ^ (age_days / half_life_days)`, default half-life 14 days. |
| `priority_thresholds` | — | Score bounds for `critical` 75, `high` 55, `medium` 35; below `medium` → `low`. |

Rules:

- The calculated score is stored in `damage_tickets.severity_score` and `priority_score`; the priority band is stored in `priority` unless an authority set it explicitly.
- An authority can set `verified_severity`, which replaces the citizens' severity claim as the scoring input and triggers a recalculation.
- A model prediction is **not** a severity source in Phase 1. If Phase 2 adds one, it becomes another configurable factor; the human `verified_severity` override and the explainable factor list remain.
- Score components, priority and configuration version are recorded in the ticket's initial `ticket_status_history.details`.
- Configurations are versioned per name. Exactly one is active (partial unique index). Updating a factor applies to tickets created or recalculated afterwards; stored scores are not rewritten.

## 9. Hotspots

`hotspots` stores aggregated clusters (name, jurisdiction, optional road segment, center, radius, risk score, report and ticket counts, status `active`/`monitoring`/`resolved`, detection timestamps). Phase 1 provides list and create endpoints and counts on dashboards; automatic clustering is not part of Phase 1.

## 10. Storage

`services/storage_service.py`:

- Supabase mode (`SUPABASE_URL` + `SUPABASE_SERVICE_ROLE_KEY` set): uploads to the configured bucket through the Storage REST API and returns signed URLs.
- Local fallback: writes files under `backend/uploads/` and serves them at `GET /api/v1/files/<path>`.

Upload rules: JPEG, PNG or WebP; extension and MIME type checked; maximum size from `MAX_CONTENT_LENGTH_MB` (default 10 MB); at most 5 images per report; SHA-256 checksum, size and original filename recorded. Local file serving uses `send_from_directory`, which blocks path traversal.

## 11. Notifications and audit

- `notification_service` creates in-app notifications (`report_update`, `ticket_update`, `assignment`, `system`) for report linkage, report review, ticket status changes and assignments. Users read their own notifications; mark one or all as read.
- `audit_service.log()` appends to `audit_logs` (actor, action, entity, IP, user agent, JSON details) for sign-in/out, registration, profile updates, report create/delete/withdraw/review, image upload, ticket create/update/assign/status change/evidence, user management and scoring/jurisdiction changes. Audit rows are append-only by convention; no update or delete endpoint exists.

## 12. API conventions

- Base path `/api/v1`. JSON request and response bodies (uploads use `multipart/form-data`).
- Success: `{"success": true, "data": ..., "meta": {...}}` (`meta` holds pagination or is omitted).
- Error: `{"success": false, "error": {"code": "...", "message": "...", "details": ...}}`.
- Pagination: `?page=1&per_page=20` (max 100); list responses include `meta.pagination = {page, per_page, total, pages}`.
- Central error handlers convert `ApiError`, HTTP exceptions and unexpected exceptions into the same envelope. Unexpected errors are logged and never leak stack traces.
- Request logging: each request gets an ID (`X-Request-ID` echoed in the response) and a JSON log line with method, path, status and duration.
- Security headers on every response: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`. CORS allows only `CORS_ORIGINS`.

## 13. Frontend architecture

```
frontend/src/
├── main.tsx, App.tsx           Providers (Toast, Auth) + BrowserRouter + routes
├── routes/                     AppRoutes (role workspaces), ProtectedRoute
├── layouts/                    AuthLayout, CitizenLayout (bottom nav), AuthorityLayout, AdminLayout (sidebar)
├── pages/
│   ├── public/                 Landing, Login, Register, Forbidden, NotFound
│   ├── citizen/                Dashboard, NewReport, MyReports, ReportDetail
│   ├── authority/              Dashboard, Tickets, TicketDetail, Reports, Map
│   ├── admin/                  Dashboard, Users, Jurisdictions, Scoring, AuditLogs
│   └── shared/                 Notifications, Profile
├── components/                 Icons, DomainBadges, MapPanel (Leaflet), StatusBarChart (Recharts), ui/*
├── contexts/                   AuthContext, ToastContext
├── hooks/                      useAuth, useToast, useApi, useDebouncedValue
├── services/                   Axios instance + typed API wrappers per resource
├── types/                      Shared TypeScript API types
└── utils/                      labels/tones/transitions constants, formatters
```

Route map:

| Path | Access | Pages |
|------|--------|-------|
| `/` | public | Landing page, or redirect to the role home when signed in |
| `/login`, `/register` | public | Sign in, citizen sign-up |
| `/citizen` | citizen | Dashboard, `report`, `reports`, `reports/:reportId`, `notifications`, `profile` |
| `/authority` | authority | Dashboard, `tickets`, `tickets/:ticketId`, `reports`, `map`, `notifications`, `profile` |
| `/admin` | admin | Dashboard, `users`, `jurisdictions`, `scoring`, `audit-logs`, `notifications`, `profile` |
| `/forbidden`, `*` | public | 403 and 404 pages |

Design system: light theme only, white surfaces on neutral grey backgrounds, subtle borders (`slate-200`) and shadows, a single `brand` navy palette defined in `tailwind.config.js`, shared UI primitives in `components/ui/` (Button, Input, Select, Card, Badge, Alert, Table, Spinner, EmptyState, StatCard, Pagination). Citizen layout uses a bottom navigation bar for small screens; authority and admin use a collapsible left sidebar on desktop and a top bar on narrow screens.

## 14. Phase boundaries

Phase 1 does not include: ML inference or model serving, automated hotspot clustering, email/SMS delivery, password reset flows, offline support, or automated end-to-end browser tests. The existing weights in `backend/models/` are unchanged. Phase 2 can add an inference service that writes predictions and model metadata; the scoring model already supports adding such a factor with a configurable weight.
