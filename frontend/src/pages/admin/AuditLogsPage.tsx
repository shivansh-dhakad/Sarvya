import { useState } from "react";
import { HistoryIcon } from "../../components/Icons";
import { Alert } from "../../components/ui/Alert";
import { EmptyState, Pagination } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { useDebouncedValue } from "../../hooks/useDebouncedValue";
import { auditService } from "../../services/admin.service";
import { formatDateTime } from "../../utils/format";

export function AuditLogsPage() {
  const [actionInput, setActionInput] = useState("");
  const [entityType, setEntityType] = useState("");
  const action = useDebouncedValue(actionInput.trim());
  const [page, setPage] = useState(1);
  const [expandedId, setExpandedId] = useState<number | null>(null);

  const { data, loading, error, reload } = useApi(
    () =>
      auditService.list({
        action: action || undefined,
        entity_type: entityType || undefined,
        page,
        per_page: 15,
      }),
    [action, entityType, page],
  );

  return (
    <div className="flex flex-col gap-gutter-md">
      {/* Dark-Teal Header Strip */}
      <section className="flex flex-col gap-gutter-sm rounded-lg bg-light-primary p-gutter-md text-light-on-primary shadow-sm md:flex-row md:items-center md:justify-between">
        <div className="flex flex-col gap-0.5">
          <span className="font-mono text-mono-sm uppercase text-light-on-primary-container">
            GOVERNANCE · IMMUTABLE LOG
          </span>
          <h1 className="font-headline text-headline-lg text-light-on-primary">Audit log</h1>
          <p className="font-body text-body-md text-light-on-primary-container">
            Sign-ins, scoring versions, recalculations, user changes, and ticket actions across the platform.
          </p>
        </div>
        <span className="self-start rounded-full bg-light-primary-container px-3 py-1 font-mono text-mono-sm text-light-on-primary md:self-center">
          {data?.pagination.total ?? 0} total entries
        </span>
      </section>

      {/* Filter Bar */}
      <section className="grid grid-cols-1 gap-2 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm md:grid-cols-12">
        <div className="relative flex items-center md:col-span-8">
          <span className="material-symbols-outlined pointer-events-none absolute left-3 text-title-md text-light-on-surface-variant" aria-hidden="true">
            search
          </span>
          <input
            type="search"
            value={actionInput}
            onChange={(event) => {
              setActionInput(event.target.value);
              setPage(1);
            }}
            placeholder="Exact action, e.g. scoring.create, user.update, ticket.status_change..."
            aria-label="Filter audit log by action"
            className="w-full rounded-full border border-light-outline-variant bg-light-surface-container-low py-1.5 pl-9 pr-3 font-mono text-mono-sm"
          />
        </div>
        <div className="md:col-span-4">
          <select
            aria-label="Filter by entity type"
            value={entityType}
            onChange={(event) => {
              setEntityType(event.target.value);
              setPage(1);
            }}
            className="w-full rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1.5 font-body text-body-md"
          >
            <option value="">All entities</option>
            <option value="scoring_configuration">Scoring configuration</option>
            <option value="user">User</option>
            <option value="jurisdiction">Jurisdiction</option>
            <option value="ticket">Ticket</option>
            <option value="report">Report</option>
            <option value="team">Repair team</option>
          </select>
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

      <section className="overflow-hidden rounded-lg border border-light-outline-variant bg-light-surface-container-lowest shadow-sm">
        {loading ? (
          <div className="p-6"><InlineLoader label="Loading audit log…" /></div>
        ) : !data || data.items.length === 0 ? (
          <div className="p-6">
            <EmptyState
              icon={<HistoryIcon className="h-5 w-5" />}
              title="No audit entries found"
              description={action || entityType ? "Try clearing your filters." : "Actions will appear here as users work in the platform."}
            />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left">
              <thead>
                <tr className="border-b border-light-outline-variant bg-light-surface-container-low">
                  <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">Time</th>
                  <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">Actor</th>
                  <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">Action &amp; details</th>
                  <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">Entity</th>
                  <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">IP</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-light-outline-variant">
                {data.items.map((entry) => {
                  const expanded = expandedId === entry.id;
                  return (
                    <tr key={entry.id} className="align-top hover:bg-light-surface-container-low">
                      <td className="whitespace-nowrap px-3 py-2.5 font-mono text-[11px] text-light-on-surface-variant">
                        {formatDateTime(entry.created_at)}
                      </td>
                      <td className="px-3 py-2.5">
                        {entry.actor ? (
                          <>
                            <p className="font-title text-label-lg text-light-on-surface">{entry.actor.full_name}</p>
                            <p className="font-mono text-[11px] text-light-on-surface-variant">{entry.actor.email}</p>
                          </>
                        ) : (
                          <span className="font-body text-body-md text-light-on-surface-variant">System</span>
                        )}
                      </td>
                      <td className="px-3 py-2.5">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-mono-sm text-light-primary">{entry.action}</span>
                          {entry.details && (
                            <button
                              type="button"
                              onClick={() => setExpandedId(expanded ? null : entry.id)}
                              className="font-label text-[11px] text-light-on-surface-variant underline"
                            >
                              {expanded ? "Hide JSON" : "Inspect"}
                            </button>
                          )}
                        </div>
                        {entry.details && expanded && (
                          <pre className="mt-1.5 max-w-lg overflow-x-auto rounded bg-light-surface-container p-2 font-mono text-[11px] text-light-on-surface">
                            {JSON.stringify(entry.details, null, 2)}
                          </pre>
                        )}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2.5 font-mono text-[11px] text-light-on-surface-variant">
                        {entry.entity_type ?? "—"}
                        {entry.entity_id && <span className="block">{entry.entity_id.slice(0, 12)}…</span>}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2.5 font-mono text-[11px] text-light-on-surface-variant">
                        {entry.ip_address ?? "—"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {data && data.pagination.pages > 1 && (
        <Pagination page={data.pagination.page} pages={data.pagination.pages} total={data.pagination.total} onChange={setPage} />
      )}
    </div>
  );
}
