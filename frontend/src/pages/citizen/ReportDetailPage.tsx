import { useRef, useState, type ChangeEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { CameraIcon } from "../../components/Icons";
import { DetailRow, ReportStatusBadge, TicketStatusBadge, PriorityBadge } from "../../components/DomainBadges";
import { PredictionPanel } from "../../components/PredictionPanel";
import { Alert } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { useToast } from "../../hooks/useToast";
import { getApiErrorMessage, resolveMediaUrl } from "../../services/api";
import { reportsService } from "../../services/reports.service";
import { DAMAGE_TYPE_LABELS, MAX_REPORT_IMAGES, SEVERITY_LABELS } from "../../utils/constants";
import { formatCoords, formatDateTime } from "../../utils/format";

export function ReportDetailPage() {
  const { reportId } = useParams<{ reportId: string }>();
  const navigate = useNavigate();
  const { success, error: toastError } = useToast();
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const { data: report, loading, error, reload } = useApi(
    () => reportsService.get(reportId ?? ""),
    [reportId],
  );

  if (loading) return <InlineLoader label="Loading report…" />;
  if (error || !report) {
    return (
      <div className="space-y-4">
        <Alert tone="error">{error ?? "Report not found."}</Alert>
        <Link to="/citizen/reports">
          <Button variant="secondary">Back to my reports</Button>
        </Link>
      </div>
    );
  }

  const canEdit = report.status === "submitted" || report.status === "under_review";
  const canWithdraw = canEdit && !report.ticket;
  const canDelete = report.status === "submitted" && !report.ticket;
  const canAddImage = canEdit && report.images.length < MAX_REPORT_IMAGES;

  const handleWithdraw = async () => {
    if (!window.confirm("Withdraw this report? The authority will no longer review it.")) return;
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
    if (!window.confirm("Delete this report? This cannot be undone.")) return;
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
      await reportsService.addImage(report.id, file);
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
        ← Back to my reports
      </Link>

      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.12em] text-brand-700">Report {report.reference_code}</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900">Report details</h1>
        </div>
        <ReportStatusBadge status={report.status} />
      </div>

      {report.ticket ? (
        <Card>
          <CardBody className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Maintenance ticket</p>
              <p className="mt-1 text-base font-semibold text-slate-900">{report.ticket.ticket_number}</p>
              <p className="mt-0.5 text-sm text-slate-600">
                An authority linked your report to this ticket. You will get an alert when its status changes.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <TicketStatusBadge status={report.ticket.status} />
              <PriorityBadge priority={report.ticket.priority} />
            </div>
          </CardBody>
        </Card>
      ) : (
        <Alert tone="info">This report is not linked to a maintenance ticket yet.</Alert>
      )}

      <PredictionPanel report={report} canRequestReview={canEdit} onChanged={reload} />

      <Card>
        <CardHeader title="What you reported" />
        <CardBody>
          <p className="text-sm leading-relaxed text-slate-800">{report.description}</p>
          <dl className="mt-4 divide-y divide-slate-100">
            <DetailRow label="Damage type">{DAMAGE_TYPE_LABELS[report.damage_type]}</DetailRow>
            <DetailRow label="Reported severity">{report.severity_claim ? SEVERITY_LABELS[report.severity_claim] : "Not stated"}</DetailRow>
            <DetailRow label="Area">{report.jurisdiction ? `${report.jurisdiction.name} (${report.jurisdiction.code})` : "—"}</DetailRow>
            <DetailRow label="Address / landmark">{report.address_text || "—"}</DetailRow>
            <DetailRow label="Coordinates">{formatCoords(report.location)}</DetailRow>
            <DetailRow label="Submitted">{formatDateTime(report.submitted_at)}</DetailRow>
          </dl>
        </CardBody>
      </Card>

      <Card>
        <CardHeader
          title="Photo evidence"
          description={`${report.images.length} of ${MAX_REPORT_IMAGES} photos attached`}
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
                <Button variant="secondary" size="sm" loading={busy === "upload"} onClick={() => fileInputRef.current?.click()}>
                  <CameraIcon className="h-4 w-4" />
                  Add photo
                </Button>
              </>
            ) : undefined
          }
        />
        <CardBody>
          {report.images.length === 0 ? (
            <p className="text-sm text-slate-500">No photos attached to this report.</p>
          ) : (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              {report.images.map((image) => (
                <a
                  key={image.id}
                  href={resolveMediaUrl(image.url)}
                  target="_blank"
                  rel="noreferrer"
                  className="group block overflow-hidden rounded-lg border border-slate-200 bg-slate-100"
                >
                  <img
                    src={resolveMediaUrl(image.url)}
                    alt={image.original_filename ?? "Report evidence"}
                    className="h-32 w-full object-cover transition-transform group-hover:scale-[1.02]"
                    loading="lazy"
                  />
                </a>
              ))}
            </div>
          )}
        </CardBody>
      </Card>

      {(canWithdraw || canDelete) && (
        <Card>
          <CardHeader title="Manage this report" />
          <CardBody className="flex flex-wrap gap-2">
            {canWithdraw && (
              <Button variant="secondary" loading={busy === "withdraw"} onClick={handleWithdraw}>
                Withdraw report
              </Button>
            )}
            {canDelete && (
              <Button variant="danger" loading={busy === "delete"} onClick={handleDelete}>
                Delete report
              </Button>
            )}
          </CardBody>
        </Card>
      )}
    </div>
  );
}
