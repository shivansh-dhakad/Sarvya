import { Alert } from "../../components/ui/Alert";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { dashboardService } from "../../services/dashboard.service";
import { formatDateTime } from "../../utils/format";

export function MonitoringPage() {
  const { data, loading, error, reload } = useApi(() => dashboardService.adminMonitoring(), []);

  const healthOk = data?.health.status !== "degraded";
  const metrics = data?.metrics;
  const classEntries = Object.entries(data?.class_distribution ?? {}).sort((a, b) => b[1] - a[1]);
  const classTotal = classEntries.reduce((sum, [, count]) => sum + count, 0);
  const decisionEntries = Object.entries(data?.decision_distribution ?? {}).sort((a, b) => b[1] - a[1]);

  return (
    <div className="flex flex-col gap-gutter-md">
      {/* Dark-Teal Header Strip */}
      <section className="flex flex-col gap-gutter-sm rounded-lg bg-light-primary p-gutter-md text-light-on-primary shadow-sm md:flex-row md:items-center md:justify-between">
        <div className="flex flex-col gap-0.5">
          <span className="font-mono text-mono-sm uppercase text-light-on-primary-container">
            OBSERVABILITY · INFERENCE PIPELINE
          </span>
          <h1 className="font-headline text-headline-lg text-light-on-primary">Model &amp; system monitoring</h1>
          <p className="font-body text-body-md text-light-on-primary-container">
            Inference latency, queue depth, worker heartbeats, failure logs, and prediction distributions.
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <span
            className={`rounded-full px-3 py-1 font-mono text-mono-sm ${
              healthOk ? "bg-success-container text-on-success-container" : "bg-light-error-container text-light-on-error-container"
            }`}
          >
            {loading ? "Checking…" : healthOk ? "Status: Healthy" : "Status: Degraded"}
          </span>
          <button
            type="button"
            onClick={reload}
            className="rounded-full bg-light-primary-container px-3.5 py-1.5 font-label text-label-sm text-light-on-primary hover:opacity-90"
          >
            Refresh
          </button>
        </div>
      </section>

      {error && (
        <Alert tone="error">
          {error}{" "}
          <button type="button" onClick={reload} className="font-semibold underline">
            Try again
          </button>
        </Alert>
      )}

      {loading && !data ? (
        <InlineLoader label="Loading monitoring metrics…" />
      ) : data ? (
        <>
          {/* 6 KPI Tiles */}
          <section className="grid grid-cols-2 gap-gutter-sm lg:grid-cols-3 xl:grid-cols-6">
            <div className="rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
              <span className="font-label text-label-sm uppercase text-light-on-surface-variant">REQUESTS</span>
              <p className="font-headline text-headline-lg tabular-nums text-light-primary">
                {metrics?.inference_request_count ?? 0}
              </p>
              <span className="font-label text-label-sm text-light-on-surface-variant">
                {metrics?.completed_jobs ?? 0} completed
              </span>
            </div>

            <div className="rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
              <span className="font-label text-label-sm uppercase text-light-on-surface-variant">AVG LATENCY</span>
              <p className="font-headline text-headline-lg tabular-nums text-light-on-surface">
                {metrics?.avg_latency_ms != null ? `${metrics.avg_latency_ms} ms` : "—"}
              </p>
              <span className="font-label text-label-sm text-light-on-surface-variant">
                {metrics?.total_predictions ?? 0} predictions
              </span>
            </div>

            <div className="rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
              <span className="font-label text-label-sm uppercase text-light-on-surface-variant">QUEUE DEPTH</span>
              <p className="font-headline text-headline-lg tabular-nums text-light-on-surface">
                {metrics?.queue_depth ?? 0}
              </p>
              <span className="font-label text-label-sm text-light-on-surface-variant">
                {data.health.queue.backend ?? "auto"}
              </span>
            </div>

            <div className="rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
              <span className="font-label text-label-sm uppercase text-light-on-surface-variant">FAILED JOBS</span>
              <p
                className={`font-headline text-headline-lg tabular-nums ${
                  (metrics?.failed_jobs ?? 0) > 0 ? "text-light-error" : "text-success"
                }`}
              >
                {metrics?.failed_jobs ?? 0}
              </p>
              <span className="font-label text-label-sm text-light-on-surface-variant">all-time failed</span>
            </div>

            <div className="rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
              <span className="font-label text-label-sm uppercase text-light-on-surface-variant">MANUAL REVIEW</span>
              <p className="font-headline text-headline-lg tabular-nums text-light-tertiary-container">
                {metrics?.manual_review_rate ?? 0}%
              </p>
              <span className="font-label text-label-sm text-light-on-surface-variant">
                {metrics?.manual_review_count ?? 0} flagged
              </span>
            </div>

            <div className="rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
              <span className="font-label text-label-sm uppercase text-light-on-surface-variant">WORKERS</span>
              <p className="font-headline text-headline-lg tabular-nums text-light-on-surface">
                {data.health.workers.active} / {data.health.workers.total}
              </p>
              <span className="font-label text-label-sm text-light-on-surface-variant">active / total</span>
            </div>
          </section>

          {data.health.degraded_reasons.length > 0 && (
            <Alert tone="warning">
              Degraded reasons: {data.health.degraded_reasons.join(", ")}
            </Alert>
          )}

          {/* Distributions + Model Versions */}
          <div className="grid grid-cols-1 gap-gutter-md lg:grid-cols-12">
            <section className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm lg:col-span-4">
              <h2 className="font-headline text-title-md text-light-on-surface">Model versions</h2>
              <dl className="divide-y divide-light-outline-variant text-sm">
                <div className="flex justify-between gap-2 py-2">
                  <dt className="font-label text-label-sm text-light-on-surface-variant">Main weights</dt>
                  <dd className="font-mono text-mono-sm text-light-on-surface">
                    {data.model_versions.configured.main_weights || "—"}
                  </dd>
                </div>
                <div className="flex justify-between gap-2 py-2">
                  <dt className="font-label text-label-sm text-light-on-surface-variant">Secondary weights</dt>
                  <dd className="font-mono text-mono-sm text-light-on-surface">
                    {data.model_versions.configured.secondary_weights || "—"}
                  </dd>
                </div>
                <div className="flex justify-between gap-2 py-2">
                  <dt className="font-label text-label-sm text-light-on-surface-variant">Device</dt>
                  <dd className="font-mono text-mono-sm text-light-on-surface">
                    {data.model_versions.configured.device || "auto"}
                  </dd>
                </div>
                <div className="flex justify-between gap-2 py-2">
                  <dt className="font-label text-label-sm text-light-on-surface-variant">Last checked</dt>
                  <dd className="font-mono text-mono-sm text-light-on-surface-variant">
                    {formatDateTime(data.health.checked_at)}
                  </dd>
                </div>
              </dl>
              {data.model_versions.observed.length > 0 && (
                <div className="border-t border-light-outline-variant pt-2">
                  <p className="mb-1 font-label text-label-sm uppercase text-light-on-surface-variant">Observed in predictions</p>
                  <div className="flex flex-wrap gap-1.5">
                    {data.model_versions.observed.map((v) => (
                      <span key={v} className="rounded bg-light-surface-container-low px-2 py-0.5 font-mono text-[11px]">
                        {v}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </section>

            <section className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm lg:col-span-4">
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-headline text-title-md text-light-on-surface">Prediction class distribution</h2>
                <span className="font-mono text-mono-sm text-light-on-surface-variant">{classTotal} labels</span>
              </div>
              {classEntries.length === 0 ? (
                <p className="py-6 text-center font-body text-body-md text-light-on-surface-variant">
                  No predictions recorded yet.
                </p>
              ) : (
                <div className="flex flex-col gap-2">
                  {classEntries.map(([label, count]) => {
                    const pct = classTotal > 0 ? Math.round((count / classTotal) * 100) : 0;
                    return (
                      <div key={label} className="flex flex-col gap-1">
                        <div className="flex justify-between gap-2">
                          <span className="font-mono text-mono-sm text-light-on-surface">{label}</span>
                          <span className="font-mono text-mono-sm tabular-nums text-light-on-surface-variant">
                            {count} ({pct}%)
                          </span>
                        </div>
                        <div className="h-2 overflow-hidden rounded-full bg-light-surface-container">
                          <div className="h-full rounded-full bg-light-primary" style={{ width: `${Math.max(pct, 4)}%` }} />
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </section>

            <section className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm lg:col-span-4">
              <h2 className="font-headline text-title-md text-light-on-surface">Decision outcomes</h2>
              {decisionEntries.length === 0 ? (
                <p className="py-6 text-center font-body text-body-md text-light-on-surface-variant">
                  No decision outcomes yet.
                </p>
              ) : (
                <div className="flex flex-col gap-2">
                  {decisionEntries.map(([decision, count]) => (
                    <div key={decision} className="flex items-center justify-between rounded-md bg-light-surface-container-low px-3 py-2">
                      <span className="font-label text-label-sm capitalize text-light-on-surface">
                        {decision.replace(/_/g, " ")}
                      </span>
                      <span className="font-mono text-mono-sm tabular-nums text-light-primary">{count}</span>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>

          {/* Evaluation Metrics (Honest — Never From Unverified Citizen Reports) */}
          <section className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-headline text-title-md text-light-on-surface">Offline model evaluation (Precision / Recall / mAP)</h2>
              <span className="rounded-full bg-light-secondary-container px-2.5 py-0.5 font-mono text-mono-sm text-light-on-secondary-container">
                {data.evaluation_metrics.available ? "Verified dataset" : "Not loaded"}
              </span>
            </div>
            {!data.evaluation_metrics.available || data.evaluation_metrics.runs.length === 0 ? (
              <div className="rounded-md border border-dashed border-light-outline-variant bg-light-surface-container-low p-4">
                <p className="font-body text-body-md text-light-on-surface-variant">
                  {data.evaluation_metrics.note}
                </p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left">
                  <thead>
                    <tr className="border-b border-light-outline-variant bg-light-surface-container-low">
                      <th className="px-3 py-2 font-label text-label-sm uppercase">Dataset</th>
                      <th className="px-3 py-2 font-label text-label-sm uppercase">Evaluated</th>
                      <th className="px-3 py-2 font-label text-label-sm uppercase">Precision</th>
                      <th className="px-3 py-2 font-label text-label-sm uppercase">Recall</th>
                      <th className="px-3 py-2 font-label text-label-sm uppercase">mAP@50</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-light-outline-variant">
                    {data.evaluation_metrics.runs.map((run, i) => (
                      <tr key={i}>
                        <td className="px-3 py-2 font-title text-label-lg">{run.dataset_name}</td>
                        <td className="px-3 py-2 font-mono text-mono-sm">{formatDateTime(run.evaluated_at)}</td>
                        <td className="px-3 py-2 font-mono text-mono-sm">{run.precision}</td>
                        <td className="px-3 py-2 font-mono text-mono-sm">{run.recall}</td>
                        <td className="px-3 py-2 font-mono text-mono-sm">{run.map50}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {/* Recent Failed Jobs + Workers */}
          <div className="grid grid-cols-1 gap-gutter-md lg:grid-cols-12">
            <section className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm lg:col-span-7">
              <h2 className="font-headline text-title-md text-light-on-surface">Recent failed inference jobs</h2>
              {data.recent_failed_jobs.length === 0 ? (
                <p className="py-4 text-center font-body text-body-md text-light-on-surface-variant">
                  No failed inference jobs recorded.
                </p>
              ) : (
                <div className="flex flex-col gap-2">
                  {data.recent_failed_jobs.map((job) => (
                    <div key={job.id} className="rounded-md border border-light-error/40 bg-light-error-container/40 p-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-mono text-mono-sm text-light-on-surface">{job.job_key}</span>
                        <span className="font-mono text-[11px] text-light-on-surface-variant">
                          Attempts {job.attempts}/{job.max_attempts} · {formatDateTime(job.updated_at)}
                        </span>
                      </div>
                      {job.last_error && (
                        <p className="mt-1 break-words font-mono text-xs text-light-error">{job.last_error}</p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm lg:col-span-5">
              <h2 className="font-headline text-title-md text-light-on-surface">Inference workers</h2>
              {data.health.workers.items.length === 0 ? (
                <p className="py-4 text-center font-body text-body-md text-light-on-surface-variant">
                  No worker heartbeats recorded yet.
                </p>
              ) : (
                <div className="flex flex-col gap-2">
                  {data.health.workers.items.map((w) => (
                    <div key={w.worker_id} className="flex items-center justify-between gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-low p-2.5">
                      <div className="min-w-0">
                        <p className="truncate font-mono text-mono-sm text-light-on-surface">{w.worker_id}</p>
                        <p className="font-label text-label-sm text-light-on-surface-variant">
                          {w.device ?? "cpu"} · {w.processed_jobs} ok · {w.failed_jobs} failed
                        </p>
                      </div>
                      <span
                        className={`shrink-0 rounded-full px-2 py-0.5 font-label text-label-sm ${
                          w.healthy ? "bg-success-container text-on-success-container" : "bg-light-error-container text-light-on-error-container"
                        }`}
                      >
                        {w.healthy ? "Healthy" : "Stale"}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>
        </>
      ) : null}
    </div>
  );
}
