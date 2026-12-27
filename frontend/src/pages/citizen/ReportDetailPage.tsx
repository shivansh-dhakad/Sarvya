import { useRef, useState, type ChangeEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { CameraIcon, ShieldIcon } from "../../components/Icons";
import {
  DetailRow,
  PriorityBadge,
  ReportStatusBadge,
  TicketStatusBadge,
} from "../../components/DomainBadges";
import { PredictionPanel } from "../../components/PredictionPanel";
import { Alert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { useToast } from "../../hooks/useToast";
import { useTranslation } from "../../i18n/I18nContext";
import { getApiErrorMessage, resolveMediaUrl } from "../../services/api";
import { reportsService } from "../../services/reports.service";
import { MAX_REPORT_IMAGES } from "../../utils/constants";
import { formatCoords, formatDateTime } from "../../utils/format";

export function ReportDetailPage() {
  const { reportId } = useParams<{ reportId: string }>();
  const navigate = useNavigate();
  const { dict } = useTranslation();
  const { success, error: toastError } = useToast();
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const { data: report, loading, error, reload } = useApi(
    () => reportsService.get(reportId ?? ""),
    [reportId],
  );

  if (loading) return <InlineLoader label={dict.common.loading} />;
  if (error || !report) {
    return (
      <div className="space-y-4">
        <Alert tone="error">{error ?? "Report not found."}</Alert>
        <Link to="/citizen/reports">
          <Button variant="secondary">{dict.reportDetail.backToReports}</Button>
        </Link>
      </div>
    );
  }

  const canEdit = report.status === "submitted" || report.status === "under_review";
  const canWithdraw = canEdit && !report.ticket;
  const canDelete = report.status === "submitted" && !report.ticket;
  const canAddImage = canEdit && report.images.length < MAX_REPORT_IMAGES;

  const handleWithdraw = async () => {
    if (!window.confirm(dict.reportDetail.confirmWithdraw)) return;
    setBusy("withdraw");
    try {
      await reportsService.withdraw(report.id);
      success("Report withdrawn.");
      reload();
    } catch (err) {
      toastError(getApiErrorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  const handleDelete = async () => {
    if (!window.confirm(dict.reportDetail.confirmDelete)) return;
    setBusy("delete");
    try {
      await reportsService.remove(report.id);
      success("Report deleted.");
      navigate("/citizen/reports", { replace: true });
    } catch (err) {
      toastError(getApiErrorMessage(err));
      setBusy(null);
    }
  };

  const handleAddImage = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setBusy("upload");
    try {
      await reportsService.addImage(report.id, file, report.images.length === 0 ? "context" : "detail", new Date().toISOString());
      success("Photo added.");
      reload();
    } catch (err) {
      toastError(getApiErrorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="space-y-5">
      <Link to="/citizen/reports" className="inline-block text-sm font-medium text-brand-700 hover:text-brand-800">
        ← {dict.reportDetail.backToReports}
      </Link>

      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.12em] text-brand-700">
            {dict.reportDetail.eyebrow} {report.reference_code}
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900">
            {dict.reportDetail.title}
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <ReportStatusBadge status={report.status} />
          <Badge tone={report.location_verified ? "success" : "warning"}>
            {report.location_verified ? dict.common.verifiedGps : dict.common.unverifiedLocation}
          </Badge>
        </div>
      </div>

      {report.ticket ? (
        <Card>
          <CardBody className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                {dict.reportDetail.linkedTitle}
              </p>
              <div className="mt-1 flex flex-wrap items-center gap-2">
                <p className="font-mono text-base font-semibold text-slate-900">
                  {report.ticket.ticket_number}
                </p>
                <TicketStatusBadge status={report.ticket.status} />
                <PriorityBadge priority={report.ticket.priority} />
                {report.ticket.is_merged && (
                  <Badge tone="brand">{dict.reports.mergedTag}</Badge>
                )}
              </div>
              <p className="mt-1 text-sm text-slate-600">
                {report.ticket.is_merged ? dict.reportDetail.mergedBody : dict.reportDetail.linkedBody}
              </p>
            </div>
            <Link to={`/citizen/tickets/${report.ticket.id}`} className="shrink-0">
              <Button size="md" className="min-h-[44px]">
                {dict.reportDetail.trackTicket}
              </Button>
            </Link>
          </CardBody>
        </Card>
      ) : (
        <Alert tone="info">{dict.reportDetail.notLinked}</Alert>
      )}

      <PredictionPanel report={report} canRequestReview={canEdit} onChanged={reload} />

      <Card>
        <CardHeader title={dict.reportDetail.whatReported} />
        <CardBody>
          <p className="text-sm leading-relaxed text-slate-800">
            {report.description || dict.reportDetail.noDescription}
          </p>
          <dl className="mt-4 divide-y divide-slate-100">
            <DetailRow label={dict.reports.category}>
              {dict.status.damage[report.damage_type] ?? report.damage_type}
            </DetailRow>
            <DetailRow label={dict.reportDetail.reportedSeverity}>
              {report.severity_claim ? dict.status.severity[report.severity_claim] : dict.reportDetail.notStated}
            </DetailRow>
            <DetailRow label={dict.reportDetail.area}>
              {report.jurisdiction ? `${report.jurisdiction.name} (${report.jurisdiction.code})` : "—"}
            </DetailRow>
            <DetailRow label={dict.reportDetail.address}>{report.address_text || "—"}</DetailRow>
            <DetailRow label={dict.reportDetail.coordinates}>{formatCoords(report.location)}</DetailRow>
            {report.gps_accuracy_m !== undefined && report.gps_accuracy_m !== null && (
              <DetailRow label={dict.reportDetail.gpsAccuracy}>±{Math.round(report.gps_accuracy_m)} m</DetailRow>
            )}
            {report.captured_at && (
              <DetailRow label={dict.reportDetail.capturedAt}>{formatDateTime(report.captured_at)}</DetailRow>
            )}
            <DetailRow label={dict.reportDetail.submittedAt}>{formatDateTime(report.submitted_at)}</DetailRow>
            <DetailRow label={dict.reportDetail.updatedAt}>{formatDateTime(report.updated_at)}</DetailRow>
          </dl>
        </CardBody>
      </Card>

      <Card>
        <CardHeader
          title={dict.reportDetail.evidenceTitle}
          description={dict.reportDetail.evidenceNote}
          action={
            canAddImage ? (
              <>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  className="sr-only"
                  onChange={handleAddImage}
                />
                <Button
                  variant="secondary"
                  size="sm"
                  loading={busy === "upload"}
                  onClick={() => fileInputRef.current?.click()}
                >
                  <CameraIcon className="h-4 w-4" />
                  {dict.reportDetail.addPhoto}
                </Button>
              </>
            ) : undefined
          }
        />
        <CardBody>
          {report.images.length === 0 ? (
            <p className="text-sm text-slate-500">No photos attached to this report.</p>
          ) : (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              {report.images.map((image) => {
                // Always render the privacy-redacted preview version in the citizen interface.
                const previewSrc = resolveMediaUrl(image.redacted_url ?? image.thumbnail_url ?? image.url);
                const redactionLabel =
                  image.redaction_status === "redacted"
                    ? dict.reportDetail.redactionRedacted
                    : image.redaction_status === "clean"
                      ? dict.reportDetail.redactionClean
                      : dict.reportDetail.redactionPending;
                return (
                  <div key={image.id} className="overflow-hidden rounded-xl border border-slate-200 bg-white">
                    <a
                      href={previewSrc}
                      target="_blank"
                      rel="noreferrer"
                      className="block bg-slate-100"
                    >
                      <img
                        src={previewSrc}
                        alt={image.original_filename ?? "Redacted report evidence"}
                        className="h-52 w-full object-cover"
                        loading="lazy"
                      />
                    </a>
                    <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 px-3 py-2 text-xs">
                      <span className="font-semibold text-slate-700">
                        {image.image_role === "detail"
                          ? dict.reportDetail.roleDetail
                          : dict.reportDetail.roleContext}
                      </span>
                      <span className="inline-flex items-center gap-1 text-slate-600">
                        <ShieldIcon className="h-3.5 w-3.5 text-brand-700" />
                        {redactionLabel}
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </CardBody>
      </Card>

      {(canWithdraw || canDelete) && (
        <Card>
          <CardHeader title={dict.reportDetail.manageTitle} />
          <CardBody className="flex flex-wrap gap-2">
            {canWithdraw && (
              <Button variant="secondary" loading={busy === "withdraw"} onClick={handleWithdraw}>
                {dict.reportDetail.withdraw}
              </Button>
            )}
            {canDelete && (
              <Button variant="danger" loading={busy === "delete"} onClick={handleDelete}>
                {dict.reportDetail.delete}
              </Button>
            )}
          </CardBody>
        </Card>
      )}
    </div>
  );
}
