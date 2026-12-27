import { useState } from "react";
import { HistoryIcon, SearchIcon } from "../../components/Icons";
import { Alert } from "../../components/ui/Alert";
import { Card, CardBody } from "../../components/ui/Card";
import { EmptyState, PageHeader, Pagination } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { TBody, TD, TH, THead, TR, Table } from "../../components/ui/Table";
import { useApi } from "../../hooks/useApi";
import { useDebouncedValue } from "../../hooks/useDebouncedValue";
import { auditService } from "../../services/admin.service";
import { formatDateTime } from "../../utils/format";

export function AuditLogsPage() {
  const [actionInput, setActionInput] = useState("");
  const action = useDebouncedValue(actionInput.trim());
  const [page, setPage] = useState(1);

  const { data, loading, error, reload } = useApi(
    () => auditService.list({ action: action || undefined, page, per_page: 15 }),
    [action, page],
  );

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Administration"
        title="Audit log"
        description="Sign-ins, report and ticket changes, user management and configuration updates."
      />

      <Card>
        <CardBody>
          <div className="relative max-w-md">
            <SearchIcon className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="search"
              value={actionInput}
              onChange={(event) => {
                setActionInput(event.target.value);
                setPage(1);
              }}
              placeholder="Filter by exact action, e.g. ticket.status_change"
              aria-label="Filter audit log by action"
              className="block h-10 w-full rounded-lg border border-slate-300 bg-white pl-9 pr-3 text-sm text-slate-900 placeholder:text-slate-400 shadow-sm focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/25"
            />
          </div>
        </CardBody>
      </Card>

      {error && (
        <Alert tone="error">
          {error}{" "}
          <button type="button" onClick={reload} className="font-semibold underline">
            Try again
          </button>
        </Alert>
      )}

      {loading ? (
        <InlineLoader label="Loading audit log…" />
      ) : !data || data.items.length === 0 ? (
        <EmptyState
          icon={<HistoryIcon className="h-5 w-5" />}
          title="No audit entries found"
          description={action ? "Try a different action filter." : "Actions will appear here as users work in the platform."}
        />
      ) : (
        <>
          <Table>
            <THead>
              <TR>
                <TH>Time</TH>
                <TH>Actor</TH>
                <TH>Action</TH>
                <TH>Entity</TH>
                <TH>IP address</TH>
              </TR>
            </THead>
            <TBody>
              {data.items.map((entry) => (
                <TR key={entry.id}>
                  <TD className="whitespace-nowrap text-xs text-slate-500">{formatDateTime(entry.created_at)}</TD>
                  <TD>
                    {entry.actor ? (
                      <>
                        <p className="text-sm font-medium text-slate-800">{entry.actor.full_name}</p>
                        <p className="text-xs text-slate-500">{entry.actor.email}</p>
                      </>
                    ) : (
                      <span className="text-sm text-slate-500">System</span>
                    )}
                  </TD>
                  <TD>
                    <span className="font-mono text-xs text-slate-800">{entry.action}</span>
                    {entry.details && (
                      <p className="mt-1 max-w-md truncate font-mono text-[11px] text-slate-500" title={JSON.stringify(entry.details)}>
                        {JSON.stringify(entry.details)}
                      </p>
                    )}
                  </TD>
                  <TD className="whitespace-nowrap text-xs text-slate-600">
                    {entry.entity_type ?? "—"}
                    {entry.entity_id && <span className="block font-mono text-[11px] text-slate-400">{entry.entity_id}</span>}
                  </TD>
                  <TD className="whitespace-nowrap font-mono text-xs text-slate-500">{entry.ip_address ?? "—"}</TD>
                </TR>
              ))}
            </TBody>
          </Table>
          <Pagination page={data.pagination.page} pages={data.pagination.pages} total={data.pagination.total} onChange={setPage} />
        </>
      )}
    </div>
  );
}
