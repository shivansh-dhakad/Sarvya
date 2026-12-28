import { Badge } from "../ui/Badge";
import { ReportStatusBadge, SeverityBadge } from "../DomainBadges";
import { resolveMediaUrl } from "../../services/api";
import { DAMAGE_TYPE_LABELS } from "../../utils/constants";
import { formatCoords, formatDateTime } from "../../utils/format";
import type { PredictionDecision, TicketReportEntry } from "../../types";

const DECISION_LABELS: Record<string, string> = {
  damage_detected: "Damage detected",
  no_damage_detected: "No damage detected",
  manual_review: "Manual review needed",
  failed: "AI check failed",
};

const DECISION_TONES: Record<string, "success" | "neutral" | "warning" | "danger"> = {
  damage_detected: "success",
  no_damage_detected: "neutral",
  manual_review: "warning",
  failed: "danger",
};

function modelVersionEntries(versions?: Record<string, unknown> | null): [string, string][] {
  if (!versions) return [];
  return Object.entries(versions)
    .filter(([key, value]) => {
      if (value === null || value === undefined || value === "") return false;
      if (/sha|hash|checksum/i.test(key)) return false;
      if (typeof value === "object") return false;
      return String(value).length <= 60;
    })
    .map(([key, value]) => [key, String(value)]);
}

export function PredictionDetails({
  report,
  showEvidence = true,
}: {
  report: TicketReportEntry;
  showEvidence?: boolean;
}) {
  const prediction = report.prediction;
  const boxes = prediction?.bounding_boxes ?? [];
  const confidence = boxes.length > 0 ? boxes.map((box) => box.confidence) : prediction?.confidence_scores ?? [];
  const labels = boxes.length > 0 ? boxes.map((box) => box.class_label) : prediction?.class_labels ?? [];
  const versions = modelVersionEntries(prediction?.model_versions);
  const reasons = prediction?.decision_reasons ?? [];
  const warnings = prediction?.image_quality_warnings ?? [];

  return (
    <div className="space-y-4">
      {showEvidence && (
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <p className="mb-1.5 font-label text-[11px] uppercase tracking-wide text-light-on-surface-variant">Original citizen image</p>
            {report.images.length === 0 ? (
              <div className="flex h-40 items-center justify-center rounded-lg border border-dashed border-light-outline-variant text-xs text-light-on-surface-variant">
                No image in this report
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-2">
                {report.images.map((image) => (
                  <a
                    key={image.id}
                    href={resolveMediaUrl(image.url)}
                    target="_blank"
                    rel="noreferrer"
                    className="block h-32 overflow-hidden rounded-lg border border-light-outline-variant bg-light-surface-container-low"
                  >
                    <img
                      src={resolveMediaUrl(image.url)}
                      alt={image.original_filename ?? `Evidence image for ${report.reference_code}`}
                      className="h-full w-full object-cover"
                      loading="lazy"
                    />
                  </a>
                ))}
              </div>
            )}
          </div>
          <div>
            <p className="mb-1.5 font-label text-[11px] uppercase tracking-wide text-light-on-surface-variant">Annotated AI image</p>
            {prediction?.annotated_preview_url ? (
              <a
                href={resolveMediaUrl(prediction.annotated_preview_url)}
                target="_blank"
                rel="noreferrer"
                className="block h-40 overflow-hidden rounded-lg border border-light-outline-variant bg-light-surface-container-low"
              >
                <img
                  src={resolveMediaUrl(prediction.annotated_preview_url)}
                  alt={`Annotated AI check for ${report.reference_code}`}
                  className="h-full w-full object-contain"
                  loading="lazy"
                />
              </a>
            ) : (
              <div className="flex h-40 items-center justify-center rounded-lg border border-dashed border-light-outline-variant px-4 text-center text-xs text-light-on-surface-variant">
                {prediction ? "No annotated image is available for this report." : "AI predictions are not ready yet for this report."}
              </div>
            )}
          </div>
        </div>
      )}

      <div className="rounded-lg border border-light-outline-variant bg-light-surface-container-low px-4 py-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-xs font-medium text-light-on-surface">{report.reference_code}</span>
            <ReportStatusBadge status={report.status} />
            {report.severity_claim && <SeverityBadge severity={report.severity_claim} />}
            {report.distance_from_ticket_m != null && (
              <Badge tone="neutral">{report.distance_from_ticket_m} m from ticket</Badge>
            )}
            {!report.is_primary && <Badge tone="neutral">Related report</Badge>}
            {report.is_primary && <Badge tone="brand">Primary report</Badge>}
          </div>
          <p className="text-xs text-light-on-surface-variant">Submitted {formatDateTime(report.submitted_at)}</p>
        </div>

        <div className="mt-3 grid gap-x-6 gap-y-1.5 text-sm sm:grid-cols-2">
          <p><span className="text-light-on-surface-variant">Reporter: </span>{report.reporter?.full_name ?? "Citizen"}{report.reporter?.email ? ` (${report.reporter.email})` : ""}</p>
          <p><span className="text-light-on-surface-variant">Damage category: </span>{DAMAGE_TYPE_LABELS[report.damage_type] ?? report.damage_type}</p>
          <p><span className="text-light-on-surface-variant">GPS location: </span>{formatCoords(report.location)}</p>
          <p><span className="text-light-on-surface-variant">GPS accuracy: </span>{report.gps_accuracy_m != null ? `±${report.gps_accuracy_m} m` : "Not recorded"}</p>
          <p className="sm:col-span-2"><span className="text-light-on-surface-variant">Address: </span>{report.address_text || "Not recorded"}</p>
          {report.description && <p className="sm:col-span-2"><span className="text-light-on-surface-variant">Citizen note: </span>{report.description}</p>}
        </div>

        <div className="mt-3 border-t border-light-outline-variant/60 pt-3">
          <div className="flex flex-wrap items-center gap-2">
            <p className="font-label text-[11px] uppercase tracking-wide text-light-on-surface-variant">YOLO predictions</p>
            {prediction ? (
              <>
                <Badge tone={DECISION_TONES[prediction.decision ?? ""] ?? "neutral"}>
                  {DECISION_LABELS[prediction.decision ?? ""] ?? prediction.decision ?? "Not checked"}
                </Badge>
                {versions.length > 0 && (
                  <Badge tone="brand" className="max-w-full !whitespace-normal break-words">
                    Model {versions.map(([, value]) => value).slice(0, 2).join(" · ")}
                  </Badge>
                )}
                {prediction.requires_manual_review && <Badge tone="warning">Manual check advised</Badge>}
              </>
            ) : (
              <Badge tone="neutral">Not checked yet</Badge>
            )}
          </div>

          {!prediction ? (
            <p className="mt-2 text-xs text-light-on-surface-variant">
              No AI prediction is stored for this report. The report is still available for manual review.
            </p>
          ) : (
            <div className="mt-2 space-y-2">
              {prediction.decision_message && <p className="text-sm text-light-on-surface">{prediction.decision_message}</p>}

              {(labels.length > 0 || confidence.length > 0) && (
                <div className="overflow-x-auto">
                  <table className="min-w-[320px] w-full text-left text-xs">
                    <thead className="text-[11px] uppercase tracking-wide text-light-on-surface-variant">
                      <tr>
                        <th className="py-1 pr-4 font-medium">Detected label</th>
                        <th className="py-1 pr-4 font-medium">Confidence</th>
                        <th className="py-1 font-medium">Box (x1, y1, x2, y2)</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-light-outline-variant/40">
                      {Math.max(labels.length, confidence.length, boxes.length) > 0 ? (
                        Array.from({ length: Math.max(labels.length, confidence.length, boxes.length) }).map((_, index) => {
                          const box = boxes[index];
                          return (
                            <tr key={index}>
                              <td className="py-1 pr-4 text-light-on-surface">{box?.class_label ?? labels[index] ?? "Unknown"}</td>
                              <td className="py-1 pr-4 font-mono text-light-on-surface">
                                {confidence[index] != null ? `${(Number(confidence[index]) * 100).toFixed(1)}%` : "—"}
                              </td>
                              <td className="py-1 font-mono text-light-on-surface-variant">
                                {box ? `${box.x_min}, ${box.y_min}, ${box.x_max}, ${box.y_max}` : "—"}
                              </td>
                            </tr>
                          );
                        })
                      ) : (
                        <tr>
                          <td colSpan={3} className="py-1 text-light-on-surface-variant">No bounding boxes were found.</td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              )}

              <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-light-on-surface-variant">
                {prediction.inference_duration_ms != null && <span>Check time: {prediction.inference_duration_ms} ms</span>}
                {prediction.image_width && prediction.image_height && (
                  <span>Image size: {prediction.image_width} × {prediction.image_height}</span>
                )}
                {prediction.status && <span>Status: {prediction.status}</span>}
                {report.captured_at && <span>Photo taken: {formatDateTime(report.captured_at)}</span>}
                {report.processing_status && <span>Processing: {report.processing_status}</span>}
              </div>

              {versions.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {versions.map(([key, value]) => (
                    <span key={key} className="max-w-full break-all rounded-md border border-light-outline-variant bg-white px-2 py-0.5 font-mono text-[11px] text-light-on-surface-variant">
                      {key}: {value}
                    </span>
                  ))}
                </div>
              )}

              {reasons.length > 0 && (
                <ul className="list-disc space-y-0.5 pl-4 text-xs text-light-on-surface-variant">
                  {reasons.map((reason, index) => (
                    <li key={`${reason.code}-${index}`}>{reason.message}</li>
                  ))}
                </ul>
              )}

              {warnings.length > 0 && (
                <ul className="space-y-1 text-xs text-warning">
                  {warnings.map((warning, index) => (
                    <li key={`${warning.code}-${index}`}>Image note: {warning.message}</li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export function predictionDecisionLabel(decision: PredictionDecision | null | undefined): string {
  return DECISION_LABELS[decision ?? ""] ?? "Not checked";
}
