import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Alert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { EmptyState, PageHeader, StatCard } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { useToast } from "../../hooks/useToast";
import { getApiErrorMessage } from "../../services/api";
import { roadSegmentsService } from "../../services/roadSegments.service";
import { HEALTH_GRADE_LABELS, HEALTH_GRADE_TONES } from "../../utils/constants";
import { formatDateTime } from "../../utils/format";
import type { HealthGrade, RoadSegment } from "../../types";

const GRADES: HealthGrade[] = ["healthy", "good", "needs_attention", "poor", "critical", "not_assessed"];

function scoreTone(score: number | null): string {
  if (score == null) return "text-light-on-surface-variant";
  if (score >= 85) return "text-emerald-700";
  if (score >= 70) return "text-lime-700";
  if (score >= 50) return "text-amber-700";
  if (score >= 30) return "text-orange-700";
  return "text-red-700";
}

export function RoadHealthPage() {
  const { success, error: toastError } = useToast();
  const { data: segments, loading, error, reload } = useApi(() => roadSegmentsService.list(), []);
  const [search, setSearch] = useState("");
  const [grade, setGrade] = useState<string>("");
  const [busyId, setBusyId] = useState<string | null>(null);

  const rows = useMemo(() => {
    const term = search.trim().toLowerCase();
    return (segments ?? []).filter((segment) => {
      const segmentGrade = segment.health?.health_grade ?? segment.health_grade ?? "not_assessed";
      if (grade && segmentGrade !== grade) return false;
      if (!term) return true;
      return (
        segment.name.toLowerCase().includes(term) ||
        (segment.road_code ?? "").toLowerCase().includes(term) ||
        (segment.jurisdiction?.name ?? "").toLowerCase().includes(term)
      );
    });
  }, [segments, search, grade]);

  const counts = useMemo(() => {
    const result: Record<string, number> = {};
    for (const segment of segments ?? []) {
      const g = segment.health?.health_grade ?? segment.health_grade ?? "not_assessed";
      result[g] = (result[g] ?? 0) + 1;
    }
    return result;
  }, [segments]);

  const recalc = async (segment: RoadSegment) => {
    setBusyId(segment.id);
    try {
      await roadSegmentsService.recalculateHealth(segment.id);
      success(`Road health recalculated for ${segment.name}.`);
      reload();
    } catch (err) {
      toastError(getApiErrorMessage(err));
    } finally {
      setBusyId(null);
    }
  };

  if (loading) return <InlineLoader label="Loading road health…" />;

  return (
    <div className="flex flex-col gap-gutter-md">
      <PageHeader
        eyebrow="ROAD HEALTH"
        title="Road health by segment"
        description="Transparent, configurable health score built from active damage tickets, severity, verified repairs, reopening history, evidence coverage and inspection recency. Uninspected roads are never given a perfect score."
      />

      {error && <Alert tone="error">{error}</Alert>}

      <div className="grid grid-cols-2 gap-gutter-sm md:grid-cols-3 xl:grid-cols-6">
        {GRADES.map((item) => (
          <button key={item} type="button" onClick={() => setGrade(grade === item ? "" : item)} className="text-left">
            <StatCard
              label={HEALTH_GRADE_LABELS[item]}
              value={counts[item] ?? 0}
              hint={grade === item ? "Filtered — click to clear" : "Click to filter"}
            />
          </button>
        ))}
      </div>

      <Card>
        <CardHeader
          title={`Road segments (${rows.length})`}
          description="Grade boundaries and penalties are configurable in scoring settings."
          action={
            <div className="flex flex-wrap items-center gap-2">
              <input
                type="search"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Search road or ward…"
                className="rounded-md border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1.5 text-sm text-light-on-surface focus:border-light-primary focus:outline-none"
              />
              <select
                value={grade}
                onChange={(event) => setGrade(event.target.value)}
                className="rounded-md border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1.5 text-sm text-light-on-surface focus:border-light-primary focus:outline-none"
              >
                <option value="">All grades</option>
                {GRADES.map((item) => (
                  <option key={item} value={item}>{HEALTH_GRADE_LABELS[item]}</option>
                ))}
              </select>
            </div>
          }
        />
        <CardBody>
          {rows.length === 0 ? (
            <EmptyState
              title="No road segments found"
              description="Road segments are added by administrators or authority users for their ward."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-light-outline-variant font-mono text-xs uppercase text-light-on-surface-variant">
                    <th className="py-2 pr-3">Road</th>
                    <th className="py-2 pr-3">Ward</th>
                    <th className="py-2 pr-3">Health</th>
                    <th className="py-2 pr-3">Score</th>
                    <th className="py-2 pr-3">Active</th>
                    <th className="py-2 pr-3">Reopened</th>
                    <th className="py-2 pr-3">Evidence</th>
                    <th className="py-2 pr-3">Last inspection</th>
                    <th className="py-2">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-light-outline-variant">
                  {rows.map((segment) => {
                    const health = segment.health;
                    const segmentGrade = health?.health_grade ?? segment.health_grade ?? "not_assessed";
                    const score = health?.condition_score ?? segment.condition_score;
                    const coverage = health?.factors?.evidence_coverage;
                    return (
                      <tr key={segment.id}>
                        <td className="py-2.5 pr-3">
                          <p className="font-medium text-light-on-surface">{segment.name}</p>
                          <p className="font-mono text-xs text-light-on-surface-variant">
                            {segment.road_code ?? "No code"}{segment.road_class ? ` · ${segment.road_class}` : ""}
                          </p>
                        </td>
                        <td className="py-2.5 pr-3 text-light-on-surface-variant">{segment.jurisdiction?.name ?? "—"}</td>
                        <td className="py-2.5 pr-3">
                          <Badge tone={HEALTH_GRADE_TONES[segmentGrade]}>{HEALTH_GRADE_LABELS[segmentGrade]}</Badge>
                        </td>
                        <td className={`py-2.5 pr-3 font-mono tabular-nums ${scoreTone(score)}`}>
                          {score != null ? `${score.toFixed(1)} / 100` : "Not assessed"}
                        </td>
                        <td className="py-2.5 pr-3 font-mono tabular-nums">{health?.active_ticket_count ?? segment.active_ticket_count}</td>
                        <td className="py-2.5 pr-3 font-mono tabular-nums">{health?.factors?.reopened_penalty ? "Yes" : "0"}</td>
                        <td className="py-2.5 pr-3 font-mono tabular-nums">
                          {coverage != null ? `${Math.round(coverage * 100)}%` : "—"}
                        </td>
                        <td className="py-2.5 pr-3 font-mono text-xs text-light-on-surface-variant">
                          {formatDateTime(segment.last_inspection_at)}
                        </td>
                        <td className="py-2.5">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Link
                              to={`/authority/road-health/${segment.id}`}
                              className="rounded-full bg-light-primary px-3 py-1 text-xs font-medium text-light-on-primary hover:opacity-90"
                            >
                              History
                            </Link>
                            <button
                              type="button"
                              disabled={busyId === segment.id}
                              onClick={() => void recalc(segment)}
                              className="rounded-full border border-light-outline-variant px-3 py-1 text-xs font-medium text-light-on-surface hover:bg-light-surface-container-low disabled:opacity-60"
                            >
                              {busyId === segment.id ? "Recalculating…" : "Recalculate"}
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
