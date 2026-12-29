import { Link } from "react-router-dom";
import { Alert } from "../../components/ui/Alert";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { PageHeader, StatCard } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { analyticsService } from "../../services/analytics.service";
import { HEALTH_GRADE_LABELS } from "../../utils/constants";
import { formatDateTime } from "../../utils/format";
import type { HealthGrade } from "../../types";

const GRADES: HealthGrade[] = ["healthy", "good", "needs_attention", "poor", "critical", "not_assessed"];

function percent(value: number | null): string {
  return value != null ? `${value.toFixed(1)}%` : "No data";
}

export function AuthorityAnalyticsPage() {
  const { data, loading, error } = useApi(() => analyticsService.authority(), []);

  if (loading) return <InlineLoader label="Loading analytics…" />;
  if (error || !data) {
    return <Alert tone="error">{error ?? "Could not load analytics."}</Alert>;
  }

  const maxTrend = Math.max(1, ...data.critical_ticket_resolution_trends.map((row) => Math.max(row.created, row.resolved)));

  return (
    <div className="flex flex-col gap-gutter-md">
      <PageHeader
        eyebrow="REPAIR ANALYTICS"
        title="Repair & road health analytics"
        description="Calculated only from recorded tickets, evidence, feedback and road inspections in your jurisdiction."
      />
      <p className="-mt-3 font-mono text-xs text-light-on-surface-variant">Generated {formatDateTime(data.generated_at)}</p>

      <div className="grid grid-cols-1 gap-gutter-sm sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Average repair duration"
          value={data.average_repair_duration.average_days != null ? `${data.average_repair_duration.average_days.toFixed(1)} days` : "No data"}
          hint={`${data.average_repair_duration.sample_size} repaired ticket(s)`}
        />
        <StatCard
          label="Repair completion rate"
          value={percent(data.repair_completion_rate.rate_percent)}
          hint={`${data.repair_completion_rate.completed_tickets} of ${data.repair_completion_rate.total_tickets} tickets`}
        />
        <StatCard
          label="Reopened ticket rate"
          value={percent(data.reopened_ticket_rate.rate_percent)}
          hint={`${data.reopened_ticket_rate.reopened_tickets} of ${data.reopened_ticket_rate.total_tickets} tickets`}
        />
        <StatCard
          label="Recurring damage areas"
          value={data.recurring_damage_areas.length}
          hint="Locations with repeat damage or reopened repairs"
        />
      </div>

      <div className="grid grid-cols-1 gap-gutter-md xl:grid-cols-2">
        <Card>
          <CardHeader title="Ward-wise road health" description="Current segment health grouped by ward." />
          <CardBody>
            {data.ward_wise_road_health.length === 0 ? (
              <p className="text-sm text-light-on-surface-variant">No wards in scope.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-sm">
                  <thead>
                    <tr className="border-b border-light-outline-variant font-mono text-xs uppercase text-light-on-surface-variant">
                      <th className="py-2 pr-3">Ward</th>
                      <th className="py-2 pr-3">Avg score</th>
                      <th className="py-2 pr-3">Segments</th>
                      <th className="py-2">Grade mix</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-light-outline-variant">
                    {data.ward_wise_road_health.map((ward) => (
                      <tr key={ward.ward_id}>
                        <td className="py-2 pr-3">
                          <p className="font-medium text-light-on-surface">{ward.ward_name}</p>
                          <p className="font-mono text-xs text-light-on-surface-variant">{ward.code ?? "—"}</p>
                        </td>
                        <td className="py-2 pr-3 font-mono tabular-nums">
                          {ward.average_health_score != null ? ward.average_health_score.toFixed(1) : "Not assessed"}
                        </td>
                        <td className="py-2 pr-3 font-mono tabular-nums">
                          {ward.assessed_segments}/{ward.total_segments}
                        </td>
                        <td className="py-2">
                          <div className="flex flex-wrap gap-1 text-[11px] text-light-on-surface-variant">
                            {GRADES.filter((grade) => (ward.grade_counts[grade] ?? 0) > 0).map((grade) => (
                              <span key={grade} className="rounded-full bg-light-surface-container px-2 py-0.5 font-mono">
                                {HEALTH_GRADE_LABELS[grade]}: {ward.grade_counts[grade]}
                              </span>
                            ))}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Critical ticket resolution trends" description="Created vs repaired critical tickets per month." />
          <CardBody>
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-light-outline-variant font-mono text-xs uppercase text-light-on-surface-variant">
                    <th className="py-2 pr-3">Month</th>
                    <th className="py-2 pr-3">Created</th>
                    <th className="py-2 pr-3">Resolved</th>
                    <th className="py-2 pr-3">Avg days</th>
                    <th className="py-2 w-2/5">Volume</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-light-outline-variant">
                  {data.critical_ticket_resolution_trends.map((row) => (
                    <tr key={row.period}>
                      <td className="py-2 pr-3 font-mono text-xs">{row.period}</td>
                      <td className="py-2 pr-3 font-mono tabular-nums">{row.created}</td>
                      <td className="py-2 pr-3 font-mono tabular-nums">{row.resolved}</td>
                      <td className="py-2 pr-3 font-mono tabular-nums">{row.average_resolution_days != null ? row.average_resolution_days.toFixed(1) : "—"}</td>
                      <td className="py-2">
                        <div className="flex flex-col gap-1">
                          <div className="h-2 rounded bg-red-200" style={{ width: `${(row.created / maxTrend) * 100}%` }} title={`Created: ${row.created}`} />
                          <div className="h-2 rounded bg-emerald-500" style={{ width: `${(row.resolved / maxTrend) * 100}%` }} title={`Resolved: ${row.resolved}`} />
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader title="Recurring damage areas" description="Segments or coordinate clusters with repeated reports or reopened tickets." />
        <CardBody>
          {data.recurring_damage_areas.length === 0 ? (
            <p className="text-sm text-light-on-surface-variant">No recurring damage area recorded yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-light-outline-variant font-mono text-xs uppercase text-light-on-surface-variant">
                    <th className="py-2 pr-3">Area</th>
                    <th className="py-2 pr-3">Tickets</th>
                    <th className="py-2 pr-3">Reports</th>
                    <th className="py-2 pr-3">Active</th>
                    <th className="py-2 pr-3">Reopened</th>
                    <th className="py-2">Damage types</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-light-outline-variant">
                  {data.recurring_damage_areas.map((area) => (
                    <tr key={area.key}>
                      <td className="py-2 pr-3">
                        {area.road_segment_id ? (
                          <Link to={`/authority/road-health/${area.road_segment_id}`} className="font-medium text-light-primary hover:underline">
                            {area.road_segment_name ?? "Road segment"}
                          </Link>
                        ) : (
                          <span className="font-medium text-light-on-surface">Unassigned location</span>
                        )}
                        <p className="font-mono text-xs text-light-on-surface-variant">
                          {area.road_segment_code ?? (area.latitude != null && area.longitude != null ? `${area.latitude.toFixed(4)}, ${area.longitude.toFixed(4)}` : "—")}
                        </p>
                      </td>
                      <td className="py-2 pr-3 font-mono tabular-nums">{area.ticket_count}</td>
                      <td className="py-2 pr-3 font-mono tabular-nums">{area.report_count}</td>
                      <td className="py-2 pr-3 font-mono tabular-nums">{area.active_tickets}</td>
                      <td className="py-2 pr-3 font-mono tabular-nums">{area.reopened_tickets}</td>
                      <td className="py-2 text-xs text-light-on-surface-variant">{area.damage_types.join(", ") || "—"}</td>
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
