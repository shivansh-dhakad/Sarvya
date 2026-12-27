# Pavexa Database and Relationships

The schema has **16 tables**. The migration `backend/migrations/versions/5e6523085511_initial_schema.py` creates all of them for PostgreSQL (Supabase, with PostGIS) and for SQLite (tests/local development).

## 1. Portability approach

- **Primary keys:** UUID (`sa.Uuid`) for 15 tables. `audit_logs.id` is a monotonically increasing integer.
- **Enums:** stored as `VARCHAR` with `CHECK` constraints (`native_enum=False`), so no PostgreSQL `CREATE TYPE` migrations are needed.
- **Geometry:** `app.models.types.Geography` is a TypeDecorator. On PostgreSQL it uses PostGIS `geography(POINT|LINESTRING|POLYGON, 4326)`; on SQLite it stores WKT text. The migration runs `CREATE EXTENSION IF NOT EXISTS postgis` and creates GIST indexes on every geometry column.
- **Timestamps:** `DateTime(timezone=True)` in UTC. `created_at`/`updated_at` on most tables; soft delete (`deleted_at`) on users, jurisdictions, road segments, reports, damage tickets, hotspots, scoring configurations and repair evidence.
- **Partial unique indexes:** one active scoring configuration; one active assignment per ticket. Both work on PostgreSQL and SQLite.

## 2. ER diagram

```mermaid
erDiagram
    jurisdictions ||--o{ users : "scopes authority users"
    jurisdictions ||--o{ road_segments : contains
    jurisdictions ||--o{ reports : groups
    jurisdictions ||--o{ damage_tickets : groups
    jurisdictions ||--o{ hotspots : groups
    users ||--|| user_profiles : has
    users ||--o{ reports : submits
    users ||--o{ ticket_assignments : "assignee / assigned_by"
    users ||--o{ ticket_status_history : changed_by
    users ||--o{ repair_evidence : uploaded_by
    users ||--o{ notifications : receives
    users ||--o{ audit_logs : actor
    users ||--o{ scoring_configurations : created_by
    users ||--o{ damage_tickets : created_by
    road_segments ||--o{ reports : locates
    road_segments ||--o{ damage_tickets : locates
    road_segments ||--o{ hotspots : locates
    reports ||--o{ report_images : "original evidence"
    reports ||--o| ticket_reports : linked_by
    damage_tickets ||--o{ ticket_reports : aggregates
    damage_tickets ||--o{ ticket_assignments : has
    damage_tickets ||--o{ ticket_status_history : logs
    damage_tickets ||--o{ repair_evidence : "repair proof"
    ticket_assignments ||--o{ repair_evidence : "optional link"
    scoring_configurations ||--o{ scoring_factors : defines
```

## 3. Tables

### 3.1 `users`
Accounts for all roles. In Supabase mode `id` equals the Supabase Auth user id.

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `email` | varchar(255) unique, indexed | lower-cased by the service |
| `password_hash` | varchar(255) null | local auth provider only; NULL with Supabase Auth |
| `full_name` | varchar(120) | |
| `phone` | varchar(20) null | |
| `role` | enum check: `citizen`, `authority`, `admin` | default `citizen`; index |
| `jurisdiction_id` | UUID FK → `jurisdictions.id` ON DELETE SET NULL, null | required for `authority`; NULL for citizens and global admins |
| `permissions` | JSON null | admin only. NULL = all admin permissions; list = restricted set |
| `is_active` | boolean default true | inactive users cannot sign in |
| `last_login_at` | timestamptz null | |
| `created_at`, `updated_at`, `deleted_at` | timestamptz | soft delete |

Indexes: `ix_users_role_active (role, is_active)`, `ix_users_jurisdiction_role (jurisdiction_id, role)`.

### 3.2 `user_profiles`
| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `user_id` | UUID FK → `users.id` ON DELETE CASCADE, unique | 1:1 with users |
| `avatar_url` | varchar(500) null | |
| `preferred_language` | varchar(10) default `en` | |
| `notification_preferences` | JSON default `{}` | |
| `created_at`, `updated_at` | timestamptz | |

### 3.3 `jurisdictions`
| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `name` | varchar(150) unique | |
| `code` | varchar(30) unique | stored upper-case |
| `description` | text null | |
| `boundary` | geography(POLYGON) null | GIST index on PostgreSQL |
| `center` | geography(POINT) null | GIST index on PostgreSQL |
| `is_active` | boolean default true | inactive jurisdictions cannot be selected for new reports |
| `created_at`, `updated_at`, `deleted_at` | timestamptz | soft delete; removal blocked while referenced |

### 3.4 `road_segments`
| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `jurisdiction_id` | UUID FK → `jurisdictions.id` ON DELETE RESTRICT | index |
| `name` | varchar(150) | |
| `road_code` | varchar(60) null | unique per jurisdiction |
| `road_class` | varchar(30) null | |
| `geometry` | geography(LINESTRING) null | GIST index on PostgreSQL |
| `length_m` | numeric(10,2) null | |
| `is_active` | boolean default true | |
| `created_at`, `updated_at`, `deleted_at` | timestamptz | soft delete |

Constraints: `uq_road_segments_jurisdiction_code (jurisdiction_id, road_code)`, index `ix_road_segments_jurisdiction_active`.

### 3.5 `reports`
A citizen observation. Independent from tickets.

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `reference_code` | varchar(24) unique | `RPT-XXXXXX` |
| `reporter_id` | UUID FK → `users.id` ON DELETE RESTRICT | index; always kept |
| `jurisdiction_id` | UUID FK → `jurisdictions.id` ON DELETE SET NULL, null | index |
| `road_segment_id` | UUID FK → `road_segments.id` ON DELETE SET NULL, null | must belong to the jurisdiction |
| `description` | text null | required by the API (5–2000 chars) |
| `damage_type` | enum check: `D00`, `D10`, `D20`, `D40`, `unknown` | default `unknown` |
| `severity_claim` | enum check: `low`, `medium`, `high`, `critical`, null | citizen's claim |
| `location` | geography(POINT) NOT NULL | GIST index on PostgreSQL |
| `address_text` | varchar(255) null | |
| `status` | enum check: `submitted`, `under_review`, `linked_to_ticket`, `resolved`, `rejected`, `withdrawn` | default `submitted` |
| `client_uuid` | varchar(64) unique null | idempotency key for retried submissions |
| `submitted_at` | timestamptz | |
| `created_at`, `updated_at`, `deleted_at` | timestamptz | soft delete only while `submitted` and unlinked |

Indexes: `ix_reports_jurisdiction_status`, `ix_reports_reporter_created`.

### 3.6 `report_images`
Original evidence of a report.

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `report_id` | UUID FK → `reports.id` ON DELETE CASCADE | index |
| `storage_provider` | varchar(20) | `supabase` or `local` |
| `storage_path` | varchar(500) | object path or relative file path |
| `original_filename` | varchar(255) null | |
| `mime_type` | varchar(100) null | |
| `size_bytes` | integer null | |
| `width`, `height` | integer null | |
| `checksum_sha256` | varchar(64) null | |
| `is_primary` | boolean default false | first image is primary |
| `created_at`, `updated_at` | timestamptz | |

Limit: at most 5 images per report (service rule).

### 3.7 `damage_tickets`
A maintenance job. Aggregates zero or more reports (`report_count`).

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `ticket_number` | varchar(24) unique | `TKT-YYYY-NNNNNN` |
| `jurisdiction_id` | UUID FK → `jurisdictions.id` ON DELETE RESTRICT | index |
| `road_segment_id` | UUID FK → `road_segments.id` ON DELETE SET NULL, null | |
| `title` | varchar(200) | |
| `description` | text null | |
| `location` | geography(POINT) null | GIST index on PostgreSQL; API requires a location from coordinates or a linked report |
| `damage_type` | enum `D00`/`D10`/`D20`/`D40`/`unknown` | inherited from the first linked report with a known type when not given |
| `status` | enum: `open`, `triaged`, `assigned`, `in_progress`, `resolved`, `closed`, `rejected` | default `open` |
| `priority` | enum: `low`, `medium`, `high`, `critical` | default `medium`; set from score unless given |
| `priority_score` | numeric(6,2) null | 0–100 from the scoring model |
| `severity_score` | numeric(6,2) null | 0–100; never a model prediction alone |
| `verified_severity` | enum `low`/`medium`/`high`/`critical` null | human override that replaces the severity claim in scoring |
| `report_count` | integer default 0 | maintained by the service |
| `first_reported_at`, `last_reported_at` | timestamptz null | min/max of linked report `submitted_at` |
| `sla_due_at` | timestamptz null | reserved for Phase 2 |
| `resolved_at` | timestamptz null | set when status becomes `resolved` |
| `created_by` | UUID FK → `users.id` ON DELETE SET NULL, null | |
| `created_at`, `updated_at`, `deleted_at` | timestamptz | soft delete |

Indexes: `ix_tickets_jurisdiction_status`, `ix_tickets_jurisdiction_priority`, `ix_tickets_status_created`.

### 3.8 `ticket_reports`
Join table: many reports → one ticket; one report → at most one ticket.

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `ticket_id` | UUID FK → `damage_tickets.id` ON DELETE CASCADE | index |
| `report_id` | UUID FK → `reports.id` ON DELETE CASCADE, **unique** | a report cannot be linked to two tickets |
| `linked_by` | UUID FK → `users.id` ON DELETE SET NULL, null | |
| `linked_at` | timestamptz | |
| `is_primary` | boolean default false | first linked report |
| `note` | varchar(255) null | |

Constraint: `uq_ticket_reports_ticket_report (ticket_id, report_id)`.

### 3.9 `ticket_assignments`
| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `ticket_id` | UUID FK → `damage_tickets.id` ON DELETE CASCADE | index |
| `assignee_id` | UUID FK → `users.id` ON DELETE RESTRICT | active authority user in the ticket's jurisdiction |
| `assigned_by` | UUID FK → `users.id` ON DELETE SET NULL, null | |
| `status` | enum: `assigned`, `accepted`, `completed`, `cancelled` | default `assigned` |
| `notes` | text null | |
| `assigned_at`, `accepted_at`, `completed_at` | timestamptz | |
| `created_at`, `updated_at` | timestamptz | |

Constraints: partial unique index `uq_active_assignment_per_ticket (ticket_id) WHERE status IN ('assigned','accepted')`; index `ix_ticket_assignments_assignee_status`.

### 3.10 `ticket_status_history`
Append-only status log.

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `ticket_id` | UUID FK → `damage_tickets.id` ON DELETE CASCADE | index |
| `from_status` | enum `TicketStatus` null | NULL on creation |
| `to_status` | enum `TicketStatus` | |
| `changed_by` | UUID FK → `users.id` ON DELETE SET NULL, null | |
| `reason` | varchar(255) null | |
| `details` | JSON null | creation entries store score components and configuration version |
| `changed_at` | timestamptz | |

Index: `ix_ticket_status_history_ticket_changed (ticket_id, changed_at)`.

### 3.11 `repair_evidence`
Photos proving repair or verification.

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `ticket_id` | UUID FK → `damage_tickets.id` ON DELETE CASCADE | index |
| `assignment_id` | UUID FK → `ticket_assignments.id` ON DELETE SET NULL, null | active assignment at upload time |
| `uploaded_by` | UUID FK → `users.id` ON DELETE SET NULL, null | |
| `evidence_type` | enum: `completion`, `verification`, `inspection` | default `completion` |
| `storage_provider`, `storage_path`, `original_filename`, `mime_type`, `size_bytes`, `checksum_sha256` | same as `report_images` | |
| `note` | text null | |
| `location` | geography(POINT) null | GIST index on PostgreSQL |
| `captured_at` | timestamptz null | |
| `created_at`, `updated_at`, `deleted_at` | timestamptz | soft delete |

### 3.12 `hotspots`
| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `name` | varchar(150) | |
| `jurisdiction_id` | UUID FK → `jurisdictions.id` ON DELETE RESTRICT | index |
| `road_segment_id` | UUID FK → `road_segments.id` ON DELETE SET NULL, null | |
| `center` | geography(POINT) null | GIST index on PostgreSQL |
| `boundary` | geography(POLYGON) null | GIST index on PostgreSQL |
| `radius_m` | integer null | |
| `risk_score` | numeric(6,2) null | |
| `report_count`, `ticket_count` | integer default 0 | |
| `status` | enum: `active`, `monitoring`, `resolved` | default `active` |
| `first_detected_at`, `last_detected_at` | timestamptz null | |
| `created_at`, `updated_at`, `deleted_at` | timestamptz | soft delete |

### 3.13 `scoring_configurations`
| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `name` | varchar(100) | versioned per name |
| `version` | integer default 1 | increments per name |
| `description` | text null | |
| `is_active` | boolean default false | partial unique index `uq_scoring_single_active WHERE is_active` |
| `effective_from`, `effective_to` | timestamptz null | |
| `created_by` | UUID FK → `users.id` ON DELETE SET NULL, null | |
| `created_at`, `updated_at`, `deleted_at` | timestamptz | soft delete |

Constraint: `uq_scoring_configurations_name_version (name, version)`.

### 3.14 `scoring_factors`
| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `configuration_id` | UUID FK → `scoring_configurations.id` ON DELETE CASCADE | index |
| `factor_key` | varchar(64) | `damage_type`, `reported_severity`, `corroboration`, `recency`, `priority_thresholds` |
| `label` | varchar(120) null | |
| `weight` | numeric(6,4) default 0 | 0–1 |
| `parameters` | JSON | scores, scale, half-life or thresholds |
| `description` | varchar(255) null | |
| `created_at`, `updated_at` | timestamptz | |

Constraint: `uq_scoring_factors_config_key (configuration_id, factor_key)`.

### 3.15 `notifications`
| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `user_id` | UUID FK → `users.id` ON DELETE CASCADE | index |
| `type` | enum: `report_update`, `ticket_update`, `assignment`, `system` | default `system` |
| `title` | varchar(200) | |
| `body` | text null | |
| `entity_type`, `entity_id` | varchar(50), varchar(64) null | loose reference, e.g. `ticket` + id |
| `is_read` | boolean default false | |
| `read_at` | timestamptz null | |
| `created_at`, `updated_at` | timestamptz | |

Index: `ix_notifications_user_read_created (user_id, is_read, created_at)`.

### 3.16 `audit_logs`
Append-only; no foreign keys cascade into it.

| Column | Type | Notes |
|--------|------|-------|
| `id` | bigint PK (integer on SQLite), autoincrement | |
| `actor_id` | UUID FK → `users.id` ON DELETE SET NULL, null | NULL for system actions |
| `action` | varchar(80), indexed | e.g. `auth.login`, `ticket.status_change` |
| `entity_type` | varchar(60) null | |
| `entity_id` | varchar(64) null | |
| `ip_address` | varchar(45) null | |
| `user_agent` | varchar(255) null | |
| `details` | JSON null | |
| `created_at` | timestamptz, indexed | |

Indexes: `ix_audit_logs_entity (entity_type, entity_id)`, `ix_audit_logs_created_at`.

## 4. Key relationship rules

| Relationship | Cardinality | Rule |
|--------------|-------------|------|
| Jurisdiction → Users (authority) | 1 : N | Authority users have exactly one jurisdiction; admins and citizens have none. |
| User → Reports | 1 : N | Reports always keep `reporter_id` (`RESTRICT`). |
| Report → ReportImages | 1 : N | Cascade delete of images with the report; each image belongs to one report. |
| Report ↔ DamageTicket | N : 1 via `ticket_reports` | A report links to at most one ticket (unique `report_id`); a ticket links many reports. |
| DamageTicket → TicketAssignments | 1 : N | At most one active assignment (partial unique index). |
| DamageTicket → TicketStatusHistory | 1 : N | Every status change adds one row. |
| DamageTicket → RepairEvidence | 1 : N | Optionally linked to the active assignment. |
| ScoringConfiguration → ScoringFactors | 1 : N | Cascade delete; one factor per key. |
| ScoringConfiguration (active) | 0..1 | At most one row with `is_active = true`. |
| User → Notifications | 1 : N | Cascade delete. |
| User → AuditLog | 1 : N | `SET NULL` on user delete; rows are retained. |
| Jurisdiction → RoadSegments / Tickets / Hotspots | 1 : N | `RESTRICT` on delete; soft delete is the normal path. |

## 5. Migrations

- Tool: Flask-Migrate (Alembic). Config in `backend/migrations/env.py`, revision `5e6523085511` (`initial_schema`).
- `env.py` sets `compare_type=True` and `render_as_batch=True`.
- On PostgreSQL the migration starts with `CREATE EXTENSION IF NOT EXISTS postgis`. On SQLite it is skipped.
- The downgrade drops every table and its indexes in reverse order.
- Verified locally: SQLite `upgrade → downgrade → upgrade` succeeds; PostgreSQL offline DDL (`flask db upgrade --sql`) contains the extension, `geography(...)` columns, boolean defaults and GIST indexes. A live PostgreSQL/Supabase run was not possible in this environment.
