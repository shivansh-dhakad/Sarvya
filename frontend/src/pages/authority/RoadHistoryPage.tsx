import { Link, useParams } from "react-router-dom";
import { Alert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { EmptyState, StatCard } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { TicketStatusBadge } from "../../components/DomainBadges";
import { useApi } from "../../hooks/useApi";
import { resolveMediaUrl } from "../../services/api";
import { roadSegmentsService } from "../../services/roadSegments.service";
import {
  DAMAGE_TYPE_LABELS,
  HEALTH_GRADE_LABELS,
  HEALTH_GRADE_TONES,
  SEVERITY_LABELS,
} from "../../utils/constants";
import { formatCoords, formatDateTime } from "../../utils/format";
import type { DamageType, HealthGrade, RoadHistoryImage } from "../../types";

function ImageStrip({ images, emptyLabel }: { images: RoadHistoryImage[]; emptyLabel: string }) {
  if (images.length === 0) {
    return <span className="text-xs text-light-on-surface-variant">{emptyLabel}</span>;
  }
  return (
    <div className="flex flex-wrap gap-2">
      {images.map((image) => (
        <a
          key={image.id}
          href={resolveMediaUrl(image.url)}
          target="_blank"
          rel="noreferrer"
          className="overflow-hidden rounded-md border border-light-outline-variant bg-light-surface-container-low"
        >
          <img
            src={resolveMediaUrl(image.url)}
            alt="Road history evidence"
            className="h-20 w-28 object-cover"
            loading="lazy"
          />
        </a>
      ))}
    </div>
  );
}

export function RoadHistoryPage() {
  const { segmentId } = useParams<{ segmentId: string }>();
  const { data: segment, loading, error } = useApi(
    () => roadSegmentsService.history(segmentId ?? ""),
    [segmentId],
  );

  if (loading) return <InlineLoader label="Loading road history…" />;
  if (error || !segment) {
    return (
      <div className="flex flex-col gap-3">
        <Alert tone="error">{error ?? "Road segment not found."}</Alert>
        <Link to="/authority/road-health" className="text-sm font-medium text-light-primary underline">
          ← Back to road health
        </Link>
      </div>
    );
  }

  const health = segment.health;
  const grade = (health?.health_grade ?? segment.health_grade ?? "not_assessed") as HealthGrade;
  const score = health?.condition_score ?? segment.condition_score;
  const factors = health?.factors;
  const trendPoints = segment.health_trends.slice(-30);
  const maxTrend = Math.max(100, ...trendPoints.map((point) => point.condition_score ?? 0));

  return (
    <div className="flex flex-col gap-gutter-md">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <Link to="/authority/road-health" className="font-label text-label-sm text-light-primary hover:underline">
            ← Back to road health
          </Link>
          <h1 className="mt-1 font-headline text-headline-lg text-light-on-surface">{segment.name}</h1>
          <p className="font-label text-label-sm text-light-on-surface-variant">
            {segment.road_code ?? "No road code"}
            {segment.jurisdiction ? ` · ${segment.jurisdiction.name} (${segment.jurisdiction.code})` : ""}
          </p>
        </div>
        <Badge tone={HEALTH_GRADE_TONES[grade]}>{HEALTH_GRADE_LABELS[grade]}</Badge>
      </div>

      <div className="grid grid-cols-2 gap-gutter-sm lg:grid-cols-5">
        <StatCard label="Health score" value={score != null ? `${score.toFixed(1)} / 100` : "Not assessed"} hint="0–100, capped at 84 until inspected" />
        <StatCard label="Open damage tickets" value={health?.active_ticket_count ?? segment.active_ticket_count} hint="Active penalties applied" />
        <StatCard label="Verified repairs" value={health?.recent_verified_repairs ?? 0} hint={`${health?.repaired_ticket_count ?? 0} completed in total`} />
        <StatCard
          label="Evidence coverage"
          value={factors?.evidence_coverage != null ? `${Math.round(factors.evidence_coverage * 100)}%` : "—"}
          hint="Tickets with verified evidence"
        />
        <StatCard
          label="Last inspection"
          value={segment.last_inspection_at ? formatDateTime(segment.last_inspection_at) : "Never"}
          hint={factors?.inspection_age_days != null ? `${factors.inspection_age_days} days ago` : "Inspection not recorded"}
        />
      </div>

      <div className="grid grid-cols-1 gap-gutter-md xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader title="Health score trend" description="Recorded score snapshots from ticket and inspection events." />
          <CardBody>
            {trendPoints.length === 0 ? (
              <p className="text-sm text-light-on-surface-variant">No health snapshots recorded yet.</p>
            ) : (
              <>
                <div className="flex h-44 items-end gap-1.5 overflow-x-auto border-b border-light-outline-variant pb-1">
                  {trendPoints.map((point, index) => {
                    const value = point.condition_score;
                    const height = value != null ? Math.max(4, Math.round((value / maxTrend) * 100)) : 4;
                    const tone =
                      value == null
                        ? "bg-slate-300"
                        : value >= 70
                          ? "bg-emerald-500"
                          : value >= 50
                            ? "bg-amber-500"
                            : "bg-red-500";
                    return (
                      <div
                        key={`${point.calculated_at}-${index}`}
                        className="group flex min-w-[18px] flex-1 flex-col items-center justify-end"
                        title={`${value != null ? value.toFixed(1) : "Not assessed"} · ${HEALTH_GRADE_LABELS[point.health_grade]} · ${formatDateTime(point.calculated_at)}`}
                      >
                        <div className={`w-full rounded-t ${tone}`} style={{ height: `${height}%` }} />
                      </div>
                    );
                  })}
                </div>
                <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 font-mono text-[11px] text-light-on-surface-variant">
                  <span>{formatDateTime(trendPoints[0]?.calculated_at)}</span>
                  <span className="ml-auto">{formatDateTime(trendPoints[trendPoints.length - 1]?.calculated_at)}</span>
                </div>
              </>
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Score breakdown" description="Transparent formula inputs from the scoring engine." />
          <CardBody>
            {factors ? (
              <dl className="space-y-2 text-sm">
                {[
                  ["Base health", factors.base_health],
                  ["Active damage penalty", `−${factors.active_damage_penalty}`],
                  ["Reopened penalty", `−${factors.reopened_penalty ?? 0}`],
                  ["Missing evidence penalty", `−${factors.evidence_penalty ?? 0}`],
                  ["Verified repair bonus", `+${factors.verified_repair_bonus}`],
                  ["Inspection adjustment", `${factors.inspection_adjustment >= 0 ? "+" : ""}${factors.inspection_adjustment}`],
                ].map(([label, value]) => (
                  <div key={String(label)} className="flex items-center justify-between gap-3 border-b border-light-outline-variant/60 pb-1.5">
                    <dt className="text-light-on-surface-variant">{label}</dt>
                    <dd className="font-mono tabular-nums text-light-on-surface">{value}</dd>
                  </div>
                ))}
                <div className="flex items-center justify-between gap-3 pt-1">
                  <dt className="font-semibold text-light-on-surface">Final score</dt>
                  <dd className="font-mono font-semibold tabular-nums text-light-on-surface">
                    {score != null ? score.toFixed(1) : "Not assessed"}
                    {factors.uninspected_cap_applied ? " (capped: uninspected)" : ""}
                  </dd>
                </div>
              </dl>
            ) : (
              <p className="text-sm text-light-on-surface-variant">No health calculation available.</p>
            )}
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader title={`Past damage reports (${segment.reports.length})`} description="Original citizen reports and their before photos." />
        <CardBody>
          {segment.reports.length === 0 ? (
            <EmptyState title="No damage reports on this road" />
          ) : (
            <div className="flex flex-col gap-3">
              {segment.reports.map((report) => (
                <article key={report.id} className="rounded-md border border-light-outline-variant bg-light-surface-container-low p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2 text-sm">
                      <span className="font-mono font-semibold text-light-primary">{report.reference_code}</span>
                      <span className="text-light-on-surface">{DAMAGE_TYPE_LABELS[report.damage_type as DamageType] ?? "Unknown"}</span>
                      {report.severity_claim && <Badge tone="warning">{SEVERITY_LABELS[report.severity_claim]}</Badge>}
                      <span className="font-mono text-xs text-light-on-surface-variant">Ticket {report.ticket_number}</span>
                    </div>
                    <span className="font-mono text-xs text-light-on-surface-variant">{formatDateTime(report.submitted_at)}</span>
                  </div>
                  {report.description && <p className="mt-1 text-sm text-light-on-surface-variant">{report.description}</p>}
                  <p className="mt-1 font-mono text-[11px] text-light-on-surface-variant">
                    {report.reporter_name ?? "Citizen"}
                    {report.location ? ` · ${formatCoords(report.location)}` : ""}
                    {report.gps_accuracy_m != null ? ` · ±${report.gps_accuracy_m} m` : ""}
                  </p>
                  <div className="mt-2">
                    <ImageStrip images={report.images} emptyLabel="No photo attached." />
                  </div>
                </article>
              ))}
            </div>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title={`Tickets & repairs (${segment.tickets.length})`} description="Repair dates with before-and-after evidence." />
        <CardBody>
          {segment.tickets.length === 0 ? (
            <EmptyState title="No tickets on this road yet" />
          ) : (
            <div className="flex flex-col gap-3">
              {segment.tickets.map((ticket) => (
                <article key={ticket.id} className="rounded-md border border-light-outline-variant bg-light-surface-container-low p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <Link to={`/authority/tickets/${ticket.id}`} className="font-mono text-sm font-semibold text-light-primary hover:underline">
                        {ticket.ticket_number}
                      </Link>
                      <span className="text-sm text-light-on-surface">{ticket.title}</span>
                      <TicketStatusBadge status={ticket.status} />
                      {ticket.reopen_count > 0 && <Badge tone="danger">Reopened ×{ticket.reopen_count}</Badge>}
                    </div>
                    <span className="font-mono text-xs text-light-on-surface-variant">
                      Reported {formatDateTime(ticket.created_at)}
                    </span>
                  </div>
                  <div className="mt-2 grid grid-cols-1 gap-3 md:grid-cols-2">
                    <div>
                      <p className="mb-1 font-mono text-[11px] uppercase text-light-on-surface-variant">Before repair</p>
                      <ImageStrip images={ticket.before_images} emptyLabel="No before photo." />
                    </div>
                    <div>
                      <p className="mb-1 font-mono text-[11px] uppercase text-light-on-surface-variant">
                        After repair {ticket.repaired_at ? `· ${formatDateTime(ticket.repaired_at)}` : "· Not repaired yet"}
                      </p>
                      <ImageStrip images={ticket.after_images} emptyLabel="No after-repair photo." />
                    </div>
                  </div>
                </article>
              ))}
            </div>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title={`Recurring damage locations (${segment.recurring_damage_locations.length})`} description="Locations with repeated reports, multiple tickets or reopened repairs." />
        <CardBody>
          {segment.recurring_damage_locations.length === 0 ? (
            <p className="text-sm text-light-on-surface-variant">No recurring damage pattern recorded on this road.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-light-outline-variant font-mono text-xs uppercase text-light-on-surface-variant">
                    <th className="py-2 pr-3">Location</th>
                    <th className="py-2 pr-3">Tickets</th>
                    <th className="py-2 pr-3">Reports</th>
                    <th className="py-2 pr-3">Reopened</th>
                    <th className="py-2">Damage types</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-light-outline-variant">
                  {segment.recurring_damage_locations.map((location) => (
                    <tr key={`${location.latitude}:${location.longitude}`}>
                      <td className="py-2 pr-3 font-mono text-xs">{location.latitude.toFixed(4)}, {location.longitude.toFixed(4)}</td>
                      <td className="py-2 pr-3 font-mono tabular-nums">{location.ticket_count}</td>
                      <td className="py-2 pr-3 font-mono tabular-nums">{location.report_count}</td>
                      <td className="py-2 pr-3 font-mono tabular-nums">{location.reopened_tickets}</td>
                      <td className="py-2 text-xs text-light-on-surface-variant">{location.damage_types.join(", ") || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
