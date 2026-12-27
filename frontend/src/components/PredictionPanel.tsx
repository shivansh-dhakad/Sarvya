import { useCallback, useEffect, useRef, useState } from "react";
import { useToast } from "../hooks/useToast";
import { getApiErrorMessage, resolveMediaUrl } from "../services/api";
import { reportsService } from "../services/reports.service";
import type { DamageType, Report, ReportPredictions } from "../types";
import { DAMAGE_TYPE_LABELS } from "../utils/constants";
import { Alert } from "./ui/Alert";
import { Button } from "./ui/Button";
import { Card, CardBody, CardHeader } from "./ui/Card";
import { InlineLoader } from "./ui/Spinner";

interface PredictionPanelProps {
  report: Report;
  /** True while the report is still open (submitted / under review). */
  canRequestReview: boolean;
  /** Reload the parent report (used when the analysis finishes or a review is requested). */
  onChanged: () => void;
}

const FINAL_STATUSES = new Set(["completed", "failed"]);

export function PredictionPanel({ report, canRequestReview, onChanged }: PredictionPanelProps) {
  const { success, error: toastError } = useToast();
  const [predictions, setPredictions] = useState<ReportPredictions | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [requesting, setRequesting] = useState(false);
  const [requestedHere, setRequestedHere] = useState(false);
  const onChangedRef = useRef(onChanged);
  onChangedRef.current = onChanged;
  const notifiedStatusRef = useRef<string | null>(null);

  const status = predictions?.processing_status ?? report.processing_status;
  const isActive = status === "queued" || status === "processing";

  const load = useCallback(async () => {
    try {
      const data = await reportsService.getPredictions(report.id);
      setPredictions(data);
      setLoadError(null);
      return data;
    } catch (err) {
      setLoadError(getApiErrorMessage(err, "Could not load the image check."));
      return null;
    }
  }, [report.id]);

  // Fetch when the page opens and whenever the report changes (for example a new photo).
  useEffect(() => {
    let cancelled = false;
    reportsService
      .getPredictions(report.id)
      .then((data) => {
        if (cancelled) return;
        setPredictions(data);
        setLoadError(null);
      })
      .catch((err) => {
        if (!cancelled) setLoadError(getApiErrorMessage(err, "Could not load the image check."));
      });
    return () => {
      cancelled = true;
    };
  }, [report.id, report.updated_at]);

  // Poll while the queue/worker is still analysing an image.
  useEffect(() => {
    if (!isActive) return;
    const timer = window.setInterval(() => {
      void load();
    }, 3000);
    return () => window.clearInterval(timer);
  }, [isActive, load]);

  // When the analysis reaches a final state, refresh the parent report once.
  useEffect(() => {
    const current = predictions?.processing_status ?? null;
    if (!current) return;
    if (FINAL_STATUSES.has(current) && notifiedStatusRef.current !== current) {
      notifiedStatusRef.current = current;
      onChangedRef.current();
    } else if (!FINAL_STATUSES.has(current)) {
      notifiedStatusRef.current = current;
    }
  }, [predictions]);

  const manualReview = predictions?.manual_review ?? report.manual_review;
  const reviewRequested = requestedHere || report.manual_review.requested || manualReview.requested;
  const decision = predictions?.decision ?? report.prediction?.decision ?? null;
  const message = predictions?.decision_message ?? report.prediction?.decision_message ?? null;
  const previewUrl = predictions?.annotated_preview_url ?? report.prediction?.annotated_preview_url ?? null;
  const categories = predictions?.damage_categories ?? report.prediction?.damage_categories ?? [];
  const boxes = predictions?.bounding_boxes ?? [];
  const warnings = predictions?.image_quality_warnings ?? [];
  const severeWarnings = warnings.filter((warning) => warning.severity === "severe");
  const reasons = Array.from(
    new Map(
      (predictions?.images ?? [])
        .flatMap((image) => image.prediction?.decision_reasons ?? [])
        .map((reason) => [reason.code, reason]),
    ).values(),
  );
  const hasImages = report.images.length > 0;

  const handleManualReview = async () => {
    setRequesting(true);
    try {
      await reportsService.requestManualReview(report.id, "The citizen asked for a human review of this image.");
      setRequestedHere(true);
      success("Manual review requested. An authority will review your report.");
      onChangedRef.current();
      void load();
    } catch (err) {
      toastError(getApiErrorMessage(err, "Could not request a manual review."));
    } finally {
      setRequesting(false);
    }
  };

  return (
    <Card>
      <CardHeader
        title="Automatic image check"
        description="The model highlights visible damage. It does not set the damage severity."
      />
      <CardBody className="space-y-3">
        {loadError && <Alert tone="error">{loadError}</Alert>}

        {!hasImages && (
          <p className="text-sm text-slate-500">Add a photo of the damage to run the automatic image check.</p>
        )}

        {hasImages && !predictions && !loadError && <InlineLoader label="Loading image check…" />}

        {hasImages && isActive && (
          <div className="flex items-center gap-2 text-sm text-slate-600">
            <span className="h-2 w-2 animate-pulse rounded-full bg-brand-500" />
            Your photo is being analyzed. This page updates on its own.
          </div>
        )}

        {decision === "damage_detected" && (
          <>
            <Alert tone="info">{message ?? "Damage detected in this image."}</Alert>
            {categories.length > 0 && (
              <p className="text-sm text-slate-700">
                Detected:{" "}
                {categories.map((code) => DAMAGE_TYPE_LABELS[code as DamageType] ?? code).join(", ")}
              </p>
            )}
            {boxes.length > 0 && (
              <p className="text-xs text-slate-500">
                {boxes.length} area{boxes.length === 1 ? "" : "s"} highlighted in the preview. Model confidence is
                not a severity rating.
              </p>
            )}
            {previewUrl && (
              <a
                href={resolveMediaUrl(previewUrl)}
                target="_blank"
                rel="noreferrer"
                className="block overflow-hidden rounded-lg border border-slate-200 bg-slate-50"
              >
                <img
                  src={resolveMediaUrl(previewUrl)}
                  alt="Annotated damage preview"
                  className="max-h-80 w-full object-contain"
                />
              </a>
            )}
          </>
        )}

        {decision === "no_damage_detected" && (
          <>
            <Alert tone="info">{message ?? "No damage detected in this image."}</Alert>
            <p className="text-sm text-slate-600">
              This does not confirm that the road is damage-free. You can ask an authority to review the report.
            </p>
          </>
        )}

        {decision === "manual_review" && (
          <Alert tone="info">{message ?? "This image needs a manual review."}</Alert>
        )}

        {decision === "failed" && (
          <Alert tone="error">{message ?? "The image could not be analyzed. It needs a manual review."}</Alert>
        )}

        {warnings.length > 0 && (
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Image quality notes</p>
            <ul className="mt-1 list-disc space-y-1 pl-5 text-sm text-slate-600">
              {warnings.map((warning, index) => (
                <li key={`${warning.code}-${index}`}>{warning.message}</li>
              ))}
            </ul>
          </div>
        )}

        {decision === "manual_review" && severeWarnings.length === 0 && reasons.length > 0 && (
          <ul className="list-disc space-y-1 pl-5 text-sm text-slate-600">
            {reasons.map((reason) => (
              <li key={reason.code}>{reason.message}</li>
            ))}
          </ul>
        )}

        {decision === "manual_review" && severeWarnings.length > 0 && (
          <p className="text-sm text-slate-600">
            You can add a sharper photo to this report, or continue with a manual review.
          </p>
        )}

        {reviewRequested ? (
          <Alert tone="info">
            Manual review requested
            {manualReview.reason ? `: ${manualReview.reason}` : "."} An authority will review your report.
          </Alert>
        ) : (
          canRequestReview &&
          hasImages &&
          decision !== null &&
          decision !== "damage_detected" && (
            <Button variant="secondary" loading={requesting} onClick={handleManualReview}>
              Request manual review
            </Button>
          )
        )}
      </CardBody>
    </Card>
  );
}
