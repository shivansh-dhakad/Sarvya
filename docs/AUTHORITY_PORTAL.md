# Authority Portal Redesign

This document summarizes the redesigned desktop-first authority portal (`/authority`) built with Sarvya's existing Tailwind design tokens, typography (`Alatsi`, `Instrument Sans`, `Red Hat Mono`), Material Symbols icons, and live backend APIs.

## Shared visual system

- **Dark-teal command header strip**: `bg-light-primary` rounded header with monospace eyebrow context, `headline-lg` title, concise subtitle, and inline KPI tiles or pill CTAs.
- **Structured surface hierarchy**: `bg-light-surface-container-lowest` cards with `border-light-outline-variant` and `shadow-sm`; `bg-light-surface-container-low` inner tiles and table headers.
- **Pill controls & badges**: `rounded-full` buttons, filter inputs/selects, and semantic status/priority pills (`success-container`, `warning-container`, `light-error-container`, `light-secondary-container`).
- **Live updates**: Authority views continue to listen for `authority:realtime` events to refresh dashboards, queues, investigations, maps, notifications, and ticket details.

## Pages

### 1. Overview (`/authority` — `AuthorityDashboard.tsx`)
- Dark-teal command strip with ward label, average resolution duration, active hotspot count, and quick-action pills (**GIS hotspots**, **Open priority queue**).
- 4-column KPI row: **OPEN TICKETS**, **SLA COMPLIANCE**, **PENDING TRIAGE**, and **ACTIVE CREWS** (computed from live dashboard and teams API data).
- 7 / 5 operations workspace:
  - **Left**: Priority queue snapshot (top 3 active tickets sorted by `priority_score`), damage breakdown progress bars, SLA & repair exposure stacked severity bar, and 4-step ward pipeline throughput (`Pending`, `To Triage`, `Active`, `Repaired`).
  - **Right**: Compact live `MapPanel` hotspot snapshot with summary chip and legend, crew dispatch status (up to 3 repair teams), and actionable alerts including the latest realtime event.

### 2. Priority queue (`/authority/tickets` — `TicketsPage.tsx`)
- Dark-teal header strip with inline KPI tiles (`Open tickets`, `P1 Critical`, `Overdue SLA`, `Unassigned`) and **View on map** pill.
- Compact filter toolbar: search, priority, status, damage category, sort order, date range, ward filter, sort direction toggle, and clear-filters control.
- Sortable priority table showing ticket ID (with overdue flag), road/location, damage & severity, priority pill & score, unique/total report counts, SLA countdown, assigned team, status pill, and contextual action link (`Inspect`, `Track`, `Verify`, `View`).

### 3. Ticket detail (`/authority/tickets/:ticketId` — `TicketDetailPage.tsx`)
- Contextual dark-teal header with **Back to priority queue**, status/priority/overdue pills, **Open investigation workspace** pill, ticket number, ward, and title.
- 8 / 4 workspace:
  - **Left**: 2-column **Ticket details** grid with hotspot association strip and citizen feedback alerts; **Evidence, reports and AI checks** (`PredictionDetails` + inline approve/reject/reason controls per report); **Why this score** priority explanation cards, escalation/missing-data notices, and factor breakdown table.
  - **Right**: **Update ticket status**, **Repair team assignment** (active crew details, assign/reassign team, collapsible single-officer assignment, assignment history), expandable **Correct classification & severity**, **Investigation note or inspection**, scrollable **Ticket history** (status, inspection, and audit entries), **Repair evidence** upload & thumbnail grid, and **Escalate ticket** confirmation card.

### 4. GIS map and hotspots (`/authority/map` — `AuthorityMapPage.tsx`)
- Dark-teal header with **Run hotspot check** and **Priority queue** pills.
- Spatial filter grid (priority, damage category, status, ward, hotspot state, date range) and layer toggles (`Damage tickets`, `Hotspot zones`, `Road segments`, `Ward boundary`).
- 8 / 4 split wrapping the live `AuthorityGisMap` with a floating selected-ticket overlay card, interactive hotspot/ticket detail rail, and corridor risk & map key.

### 5. Investigation workspace (`/authority/investigations` — `InvestigationPage.tsx`)
- Dark-teal header with pending review count and queue size.
- 4 / 8 master-detail split: searchable priority-ordered review queue (dark-teal active ticket card), evidence photo strip with 2×2 metadata tiles, duplicate policy & advisory signals, per-report `PredictionDetails` with approve/reject decision controls, findings form/log, and ticket status history.

### 6. Repair teams (`/authority/teams` — `TeamsPage.tsx`)
- Dark-teal header with active crew summary.
- 5 / 7 split: ward roster with active/inactive filter, inline edit form, and activate/deactivate controls; audit-trail notice; and pill-styled **Create a repair team** form.

### 7. Citizen reports (`/authority/reports` — `AuthorityReportsPage.tsx`)
- Dark-teal header with total and needs-verification counts.
- Search and status filter bar feeding a 7 / 5 master-detail split with reports table and sticky inspector card (2×2 metadata tiles, evidence images, linked ticket shortcut, create ticket, mark under review, reject with reason).

### 8. Notifications (`/authority/notifications` — `NotificationsPage.tsx`)
- Authority-specific layout with dark-teal header, inline **Unread only** toggle, and **Mark all as read** pill.
- Severity-tinted alert stream (`SLA warning` / `AI triage` / `Read`) with deep links to tickets/reports and per-item mark-read controls. Citizen and admin views remain separate.

### 9. Profile (`/authority/profile` — `ProfilePage.tsx`)
- Authority-specific 2-column layout with dark-teal header, ward badge, pill-styled **Edit details** form (name, phone, preferred language), and **Account & ward access** metadata card. Citizen and admin views remain separate.

## Verification

- Verified with `npm run build` (`tsc --noEmit && vite build`) in `frontend/`.
