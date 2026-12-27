import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { PlusIcon, SearchIcon, TicketIcon } from "../../components/Icons";
import { PriorityBadge, TicketStatusBadge } from "../../components/DomainBadges";
import { Alert } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { Input, Select, Textarea } from "../../components/ui/Input";
import { EmptyState, PageHeader, Pagination } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { TBody, TD, TH, THead, TR, Table } from "../../components/ui/Table";
import { useApi } from "../../hooks/useApi";
import { useDebouncedValue } from "../../hooks/useDebouncedValue";
import { useToast } from "../../hooks/useToast";
import { getApiErrorMessage } from "../../services/api";
import { ticketsService } from "../../services/tickets.service";
import { DAMAGE_TYPE_OPTIONS, PRIORITY_LABELS, TICKET_STATUS_LABELS } from "../../utils/constants";
import { formatDateTime } from "../../utils/format";
import type { TicketPriority, TicketStatus } from "../../types";

interface NewTicketErrors {
  title?: string;
  latitude?: string;
  longitude?: string;
}

export function TicketsPage() {
  const navigate = useNavigate();
  const { success, error: toastError } = useToast();

  const [searchInput, setSearchInput] = useState("");
  const search = useDebouncedValue(searchInput.trim());
  const [status, setStatus] = useState("");
  const [priority, setPriority] = useState("");
  const [page, setPage] = useState(1);

  const [showNew, setShowNew] = useState(false);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [damageType, setDamageType] = useState("unknown");
  const [ticketPriority, setTicketPriority] = useState("");
  const [verifiedSeverity, setVerifiedSeverity] = useState("");
  const [latitude, setLatitude] = useState("");
  const [longitude, setLongitude] = useState("");
  const [errors, setErrors] = useState<NewTicketErrors>({});
  const [creating, setCreating] = useState(false);

  const { data, loading, error, reload } = useApi(
    () =>
      ticketsService.list({
        page,
        per_page: 12,
        search: search || undefined,
        status: status || undefined,
        priority: priority || undefined,
      }),
    [page, search, status, priority],
  );

  const resetFilters = () => {
    setSearchInput("");
    setStatus("");
    setPriority("");
    setPage(1);
  };

  const createTicket = async (event: FormEvent) => {
    event.preventDefault();
    const next: NewTicketErrors = {};
    if (title.trim().length < 3) next.title = "Use at least 3 characters.";
    const lat = Number(latitude);
    const lng = Number(longitude);
    if (latitude === "" || Number.isNaN(lat) || lat < -90 || lat > 90) next.latitude = "Latitude must be between -90 and 90.";
    if (longitude === "" || Number.isNaN(lng) || lng < -180 || lng > 180) next.longitude = "Longitude must be between -180 and 180.";
    setErrors(next);
    if (Object.keys(next).length > 0) return;
    setCreating(true);
    try {
      const ticket = await ticketsService.create({
        title: title.trim(),
        description: description.trim() || undefined,
        damage_type: damageType,
        priority: ticketPriority || undefined,
        verified_severity: verifiedSeverity || undefined,
        latitude: Number(latitude),
        longitude: Number(longitude),
      });
      success(`Ticket ${ticket.ticket_number} created.`);
      navigate(`/authority/tickets/${ticket.id}`);
    } catch (err) {
      toastError(getApiErrorMessage(err, "Could not create the ticket."));
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Maintenance"
        title="Ticket queue"
        description="Triage, assign and resolve maintenance tickets in your jurisdiction."
        actions={
          <Button variant={showNew ? "secondary" : "primary"} onClick={() => setShowNew((value) => !value)}>
            <PlusIcon className="h-4 w-4" />
            {showNew ? "Close form" : "New ticket"}
          </Button>
        }
      />

      {showNew && (
        <Card>
          <CardHeader title="Create a ticket manually" description="Use this for damage found during inspection. To link citizen reports, open a report and choose “Create ticket from report”." />
          <CardBody>
            <form onSubmit={createTicket} className="space-y-4" noValidate>
              <Input
                label="Title"
                placeholder="Example: Repair pothole on Main Road"
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                error={errors.title}
                maxLength={200}
                required
              />
              <Textarea
                label="Description"
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                maxLength={5000}
                rows={3}
              />
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <Select label="Damage type" value={damageType} onChange={(event) => setDamageType(event.target.value)}>
                  {DAMAGE_TYPE_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </Select>
                <Select label="Priority" value={ticketPriority} onChange={(event) => setTicketPriority(event.target.value)}>
                  <option value="">Automatic (scoring model)</option>
                  {(Object.keys(PRIORITY_LABELS) as TicketPriority[]).map((value) => (
                    <option key={value} value={value}>
                      {PRIORITY_LABELS[value]}
                    </option>
                  ))}
                </Select>
                <Select label="Verified severity" value={verifiedSeverity} onChange={(event) => setVerifiedSeverity(event.target.value)}>
                  <option value="">Not verified yet</option>
                  <option value="low">Low</option>
                  <option value="medium">Medium</option>
                  <option value="high">High</option>
                  <option value="critical">Critical</option>
                </Select>
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <Input
                  label="Latitude"
                  inputMode="decimal"
                  placeholder="12.971600"
                  value={latitude}
                  onChange={(event) => setLatitude(event.target.value)}
                  error={errors.latitude}
                  required
                />
                <Input
                  label="Longitude"
                  inputMode="decimal"
                  placeholder="77.594600"
                  value={longitude}
                  onChange={(event) => setLongitude(event.target.value)}
                  error={errors.longitude}
                  required
                />
              </div>
              <div className="flex flex-wrap gap-2">
                <Button type="submit" loading={creating}>
                  Create ticket
                </Button>
                <Button type="button" variant="secondary" onClick={() => setShowNew(false)}>
                  Cancel
                </Button>
              </div>
            </form>
          </CardBody>
        </Card>
      )}

      <Card>
        <CardBody className="space-y-3">
          <div className="grid gap-3 md:grid-cols-[1fr_200px_200px_auto]">
            <div className="relative">
              <SearchIcon className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                type="search"
                value={searchInput}
                onChange={(event) => {
                  setSearchInput(event.target.value);
                  setPage(1);
                }}
                placeholder="Search ticket number or title"
                aria-label="Search tickets"
                className="block h-10 w-full rounded-lg border border-slate-300 bg-white pl-9 pr-3 text-sm text-slate-900 placeholder:text-slate-400 shadow-sm focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/25"
              />
            </div>
            <Select
              aria-label="Filter by status"
              value={status}
              onChange={(event) => {
                setStatus(event.target.value);
                setPage(1);
              }}
            >
              <option value="">All statuses</option>
              {(Object.keys(TICKET_STATUS_LABELS) as TicketStatus[]).map((value) => (
                <option key={value} value={value}>
                  {TICKET_STATUS_LABELS[value]}
                </option>
              ))}
            </Select>
            <Select
              aria-label="Filter by priority"
              value={priority}
              onChange={(event) => {
                setPriority(event.target.value);
                setPage(1);
              }}
            >
              <option value="">All priorities</option>
              {(Object.keys(PRIORITY_LABELS) as TicketPriority[]).map((value) => (
                <option key={value} value={value}>
                  {PRIORITY_LABELS[value]}
                </option>
              ))}
            </Select>
            <Button variant="ghost" onClick={resetFilters}>
              Reset
            </Button>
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
        <InlineLoader label="Loading tickets…" />
      ) : !data || data.items.length === 0 ? (
        <EmptyState
          icon={<TicketIcon className="h-5 w-5" />}
          title="No tickets found"
          description="Adjust the filters, or create a ticket from a citizen report."
        />
      ) : (
        <>
          <Table>
            <THead>
              <TR>
                <TH>Ticket</TH>
                <TH>Title</TH>
                <TH>Priority</TH>
                <TH>Status</TH>
                <TH>Reports</TH>
                <TH>Assignee</TH>
                <TH>Created</TH>
              </TR>
            </THead>
            <TBody>
              {data.items.map((ticket) => (
                <TR key={ticket.id} onClick={() => navigate(`/authority/tickets/${ticket.id}`)}>
                  <TD className="whitespace-nowrap font-semibold text-slate-900">{ticket.ticket_number}</TD>
                  <TD className="max-w-[320px]">
                    <p className="truncate font-medium text-slate-800">{ticket.title}</p>
                    <p className="truncate text-xs text-slate-500">
                      {ticket.road_segment?.name ?? ticket.jurisdiction?.name ?? "—"}
                      {ticket.priority_score != null ? ` · score ${ticket.priority_score}` : ""}
                    </p>
                  </TD>
                  <TD>
                    <PriorityBadge priority={ticket.priority} />
                  </TD>
                  <TD>
                    <TicketStatusBadge status={ticket.status} />
                  </TD>
                  <TD>{ticket.report_count}</TD>
                  <TD className="whitespace-nowrap">{ticket.assignee ? ticket.assignee.full_name : <span className="text-slate-400">Unassigned</span>}</TD>
                  <TD className="whitespace-nowrap text-xs text-slate-500">{formatDateTime(ticket.created_at)}</TD>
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
