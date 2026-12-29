import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { CheckCircleIcon, InfoIcon, WarningIcon } from "../../components/Icons";
import { PriorityBadge, TicketStatusBadge } from "../../components/DomainBadges";
import { Alert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { Textarea } from "../../components/ui/Input";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { useToast } from "../../hooks/useToast";
import { useTranslation } from "../../i18n/I18nContext";
import { getApiErrorMessage, resolveMediaUrl } from "../../services/api";
import { ticketsService } from "../../services/tickets.service";
import { formatDateTime } from "../../utils/format";

export function CitizenTicketTrackingPage() {
  const { ticketId } = useParams<{ ticketId: string }>();
  const { dict, format } = useTranslation();
  const { success, error: toastError } = useToast();

  const [comment, setComment] = useState("");
  const [submitting, setSubmitting] = useState<"confirm_repair" | "dispute_repair" | "comment" | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const { data: ticket, loading, error, reload } = useApi(
    () => ticketsService.track(ticketId ?? ""),
    [ticketId],
  );

  if (loading) return <InlineLoader label={dict.common.loading} />;
  if (error || !ticket) {
    return (
      <div className="space-y-4">
        <Alert tone="error">{error ?? "Ticket not found."}</Alert>
        <Link to="/citizen/reports">
          <Button variant="secondary">{dict.ticket.backToReports}</Button>
        </Link>
      </div>
    );
  }

  const submitFeedback = async (type: "confirm_repair" | "dispute_repair" | "comment") => {
    setFormError(null);
    if (type === "dispute_repair" && comment.trim().length < 3) {
      setFormError(dict.ticket.disputeReasonRequired);
      return;
    }
    if (type === "comment" && comment.trim().length < 3) {
      setFormError("Write a short comment first.");
      return;
    }
    setSubmitting(type);
    try {
      const result = await ticketsService.submitFeedback(ticket.id, {
        feedback_type: type,
        comment: comment.trim() || undefined,
      });
      success(result.message);
      setComment("");
      reload();
    } catch (err) {
      const msg = getApiErrorMessage(err);
      setFormError(msg);
      toastError(msg);
    } finally {
      setSubmitting(null);
    }
  };

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <Link to="/citizen/reports" className="inline-block text-sm font-medium text-brand-700 hover:text-brand-800">
        ← {dict.ticket.backToReports}
      </Link>

      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.12em] text-brand-700">
            {dict.ticket.eyebrow} · {ticket.ticket_number}
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900">
            {ticket.title}
          </h1>
          {ticket.jurisdiction && (
            <p className="mt-1 text-sm text-slate-600">
              {ticket.jurisdiction.name} ({ticket.jurisdiction.code})
              {ticket.assigned_team ? ` · ${dict.ticket.assignedCrew}: ${ticket.assigned_team}` : ""}
            </p>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <TicketStatusBadge status={ticket.status} />
          <PriorityBadge priority={ticket.priority} />
        </div>
      </div>

      {ticket.is_merged_ticket && (
        <Alert tone="info">
          {format(dict.ticket.mergedNotice, { count: ticket.report_count })}
        </Alert>
      )}

      {/* 7-stage citizen timeline */}
      <Card>
        <CardHeader title={dict.ticket.timelineTitle} />
        <CardBody>
          <ol className="relative space-y-4 border-l-2 border-slate-200 pl-6">
            {ticket.timeline.map((step) => {
              const isCompleted = step.state === "completed";
              const isCurrent = step.state === "current";
              return (
                <li key={step.key} className="relative">
                  <span
                    className={`absolute -left-[33px] top-0.5 flex h-5 w-5 items-center justify-center rounded-full border-2 ${
                      isCompleted
                        ? "border-emerald-600 bg-emerald-600 text-white"
                        : isCurrent
                          ? "border-brand-700 bg-white text-brand-700"
                          : "border-slate-300 bg-white text-slate-300"
                    }`}
                    aria-hidden="true"
                  >
                    {isCompleted ? (
                      <svg viewBox="0 0 16 16" className="h-3 w-3" fill="none" stroke="currentColor" strokeWidth="2.5">
                        <path d="M3 8.5l3 3 7-7" strokeLinecap="round" strokeLinejoin="round" />
                      </svg>
                    ) : (
                      <span className={`h-2 w-2 rounded-full ${isCurrent ? "bg-brand-700" : "bg-slate-300"}`} />
                    )}
                  </span>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p
                      className={`text-sm font-semibold ${
                        isCompleted || isCurrent ? "text-slate-900" : "text-slate-500"
                      }`}
                    >
                      {dict.ticket.stages[step.key]}
                    </p>
                    {step.timestamp && (
                      <span className="text-xs text-slate-500">{formatDateTime(step.timestamp)}</span>
                    )}
                  </div>
                </li>
              );
            })}
          </ol>
        </CardBody>
      </Card>

      {/* Citizen repair confirmation or dispute (never closes ticket alone) */}
      {ticket.can_submit_feedback && (
        <Card>
          <CardHeader title={dict.ticket.feedbackTitle} description={dict.ticket.feedbackRule} />
          <CardBody className="space-y-4">
            <Alert tone="info">
              <div className="flex items-start gap-2 text-xs">
                <InfoIcon className="mt-0.5 h-4 w-4 shrink-0" />
                <span>{dict.ticket.feedbackRule}</span>
              </div>
            </Alert>
            {formError && <Alert tone="error">{formError}</Alert>}
            <Textarea
              label={dict.ticket.feedbackCommentLabel}
              placeholder={dict.ticket.feedbackCommentPlaceholder}
              value={comment}
              onChange={(event) => setComment(event.target.value)}
              maxLength={1000}
            />
            <div className="flex flex-col gap-2.5 sm:flex-row">
              <Button
                size="lg"
                loading={submitting === "confirm_repair"}
                disabled={submitting !== null}
                onClick={() => void submitFeedback("confirm_repair")}
                className="min-h-[48px] sm:flex-1"
              >
                <CheckCircleIcon className="h-5 w-5" />
                {dict.ticket.confirmRepair}
              </Button>
              <Button
                size="lg"
                variant="secondary"
                loading={submitting === "dispute_repair"}
                disabled={submitting !== null}
                onClick={() => void submitFeedback("dispute_repair")}
                className="min-h-[48px] sm:flex-1"
              >
                <WarningIcon className="h-5 w-5 text-amber-700" />
                {dict.ticket.disputeRepair}
              </Button>
            </div>
            <Button
              variant="secondary"
              loading={submitting === "comment"}
              disabled={submitting !== null || comment.trim().length < 3}
              onClick={() => void submitFeedback("comment")}
              className="w-full"
            >
              {dict.ticket.addComment}
            </Button>
          </CardBody>
        </Card>
      )}

      {ticket.feedback.length > 0 && (
        <Card>
          <CardHeader title={dict.ticket.previousFeedback} />
          <CardBody>
            <ul className="space-y-3">
              {ticket.feedback.map((item) => (
                <li key={item.id} className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <Badge
                      tone={
                        item.feedback_type === "confirm_repair"
                          ? "success"
                          : item.feedback_type === "dispute_repair"
                            ? "warning"
                            : "neutral"
                      }
                    >
                      {item.feedback_type === "confirm_repair"
                        ? dict.ticket.confirmedTag
                        : item.feedback_type === "dispute_repair"
                          ? dict.ticket.disputedTag
                          : "Comment"}
                    </Badge>
                    <span className="text-xs text-slate-500">{formatDateTime(item.created_at)}</span>
                  </div>
                  {item.comment && <p className="mt-1.5 text-slate-700">{item.comment}</p>}
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      )}

      {/* Repair evidence */}
      <Card>
        <CardHeader title={dict.ticket.evidenceTitle} />
        <CardBody>
          {ticket.repair_evidence.length === 0 ? (
            <p className="text-sm text-slate-500">{dict.ticket.noEvidence}</p>
          ) : (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              {ticket.repair_evidence.map((ev) => (
                <div key={ev.id} className="overflow-hidden rounded-xl border border-slate-200 bg-white">
                  {ev.url && (
                    <a href={resolveMediaUrl(ev.url)} target="_blank" rel="noreferrer" className="block bg-slate-100">
                      <img
                        src={resolveMediaUrl(ev.url)}
                        alt={ev.note ?? "Repair evidence"}
                        className="h-48 w-full object-cover"
                        loading="lazy"
                      />
                    </a>
                  )}
                  <div className="space-y-1 px-3 py-2 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold capitalize text-slate-800">{ev.evidence_type}</span>
                      <span className="text-slate-500">{formatDateTime(ev.created_at)}</span>
                    </div>
                    {ev.note && <p className="text-slate-600">{ev.note}</p>}
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardBody>
      </Card>

      {/* Authority updates */}
      <Card>
        <CardHeader title={dict.ticket.updatesTitle} />
        <CardBody>
          {ticket.authority_updates.length === 0 ? (
            <p className="text-sm text-slate-500">{dict.ticket.noUpdates}</p>
          ) : (
            <ul className="divide-y divide-slate-100">
              {ticket.authority_updates.map((update) => (
                <li key={update.id} className="py-3 first:pt-0 last:pb-0 text-sm">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">
                      {dict.status.ticket[update.to_status] ?? update.to_status}
                    </span>
                    <span className="text-xs text-slate-500">
                      {update.changed_at ? formatDateTime(update.changed_at) : ""}
                    </span>
                  </div>
                  {update.reason && <p className="mt-1 text-slate-600">{update.reason}</p>}
                </li>
              ))}
            </ul>
          )}
        </CardBody>
      </Card>

      {/* Citizen's linked reports */}
      <Card>
        <CardHeader title={dict.ticket.linkedReportsTitle} />
        <CardBody>
          <ul className="divide-y divide-slate-100">
            {ticket.my_reports.map((report) => (
              <li key={report.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5 first:pt-0 last:pb-0 text-sm">
                <div className="flex items-center gap-2">
                  <Link to={`/citizen/reports/${report.id}`} className="font-mono font-semibold text-brand-700 hover:underline">
                    {report.reference_code}
                  </Link>
                  {report.is_merged && <Badge tone="brand">{dict.reports.mergedTag}</Badge>}
                </div>
                <span className="text-xs text-slate-500">
                  {report.submitted_at ? formatDateTime(report.submitted_at) : ""}
                </span>
              </li>
            ))}
          </ul>
        </CardBody>
      </Card>
    </div>
  );
}
