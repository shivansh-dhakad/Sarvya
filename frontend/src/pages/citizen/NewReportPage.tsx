import { useCallback, useEffect, useRef, useState, type ChangeEvent, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  CameraIcon,
  CheckCircleIcon,
  MapPinIcon,
  ShieldIcon,
  WarningIcon,
} from "../../components/Icons";
import { CameraCaptureModal } from "../../components/citizen/CameraCaptureModal";
import { CitizenMapPicker } from "../../components/citizen/CitizenMapPicker";
import { Alert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { Input, Select, Textarea } from "../../components/ui/Input";
import { useToast } from "../../hooks/useToast";
import { useTranslation } from "../../i18n/I18nContext";
import { getApiErrorMessage } from "../../services/api";
import { jurisdictionsService } from "../../services/jurisdictions.service";
import { reportsService } from "../../services/reports.service";
import type { DamageType, Report, ReportPredictions, SeverityLevel } from "../../types";
import { MAX_IMAGE_MB } from "../../utils/constants";
import {
  clearPendingDraft,
  loadPendingDraft,
  savePendingDraft,
  type PendingReportDraft,
} from "../../utils/draftStore";
import { formatBytes, formatDateTime } from "../../utils/format";
import { analyzeImageQuality, type ImageQualityReport } from "../../utils/imageQuality";

type PhotoSlot = "context" | "detail";

interface PhotoSlotState {
  file: File | null;
  previewUrl: string | null;
  capturedAt: string | null;
  checking: boolean;
  quality: ImageQualityReport | null;
  error: string | null;
}

const EMPTY_SLOT: PhotoSlotState = {
  file: null,
  previewUrl: null,
  capturedAt: null,
  checking: false,
  quality: null,
  error: null,
};

interface FormErrors {
  contextPhoto?: string;
  jurisdiction_id?: string;
  coords?: string;
}

function makeUuid(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `rpt-${Date.now()}-${Math.random().toString(16).slice(2, 10)}`;
}

export function NewReportPage() {
  const navigate = useNavigate();
  const { success, error: toastError } = useToast();
  const { dict, format } = useTranslation();

  const [clientUuid, setClientUuid] = useState<string>(() => makeUuid());
  const [jurisdictions, setJurisdictions] = useState<{ id: string; name: string; code: string }[]>([]);
  const [jurisdictionsError, setJurisdictionsError] = useState<string | null>(null);

  const [contextSlot, setContextSlot] = useState<PhotoSlotState>(EMPTY_SLOT);
  const [detailSlot, setDetailSlot] = useState<PhotoSlotState>(EMPTY_SLOT);
  const [cameraSlot, setCameraSlot] = useState<PhotoSlot | null>(null);

  const contextInputRef = useRef<HTMLInputElement | null>(null);
  const detailInputRef = useRef<HTMLInputElement | null>(null);

  const [description, setDescription] = useState("");
  const [damageType, setDamageType] = useState<DamageType>("unknown");
  const [severity, setSeverity] = useState<SeverityLevel | "">("");
  const [jurisdictionId, setJurisdictionId] = useState("");
  const [address, setAddress] = useState("");

  const [latitude, setLatitude] = useState("");
  const [longitude, setLongitude] = useState("");
  const [gpsAccuracyM, setGpsAccuracyM] = useState<number | null>(null);
  const [locationSource, setLocationSource] = useState<"gps" | "manual">("manual");
  const [locationCapturedAt, setLocationCapturedAt] = useState<string | null>(null);
  const [locating, setLocating] = useState(false);
  const [gpsMessage, setGpsMessage] = useState<{ tone: "info" | "warning" | "success"; text: string } | null>(null);
  const [showManualMap, setShowManualMap] = useState(true);

  const [errors, setErrors] = useState<FormErrors>({});
  const [submitting, setSubmitting] = useState(false);
  const [networkError, setNetworkError] = useState<string | null>(null);
  const [draftRestored, setDraftRestored] = useState(false);

  // Post-submission tracking state
  const [submittedReport, setSubmittedReport] = useState<Report | null>(null);
  const [submittedPrediction, setSubmittedPrediction] = useState<ReportPredictions | null>(null);
  const [refreshingStatus, setRefreshingStatus] = useState(false);

  const updateSlotFile = useCallback(
    async (slot: PhotoSlot, file: File, capturedAtOverride?: string | null) => {
      const setter = slot === "context" ? setContextSlot : setDetailSlot;
      if (!["image/jpeg", "image/png", "image/webp"].includes(file.type)) {
        setter((prev) => ({ ...prev, error: "Only JPEG, PNG, and WebP images are accepted." }));
        return;
      }
      if (file.size > MAX_IMAGE_MB * 1024 * 1024) {
        setter((prev) => ({ ...prev, error: `Image must be smaller than ${MAX_IMAGE_MB} MB.` }));
        return;
      }
      const capturedAt = capturedAtOverride ?? new Date().toISOString();
      const previewUrl = URL.createObjectURL(file);
      setter({ file, previewUrl, capturedAt, checking: true, quality: null, error: null });
      if (slot === "context") {
        setErrors((curr) => ({ ...curr, contextPhoto: undefined }));
      }
      try {
        const quality = await analyzeImageQuality(file);
        setter((prev) => (prev.file === file ? { ...prev, checking: false, quality } : prev));
      } catch {
        setter((prev) => (prev.file === file ? { ...prev, checking: false, quality: null } : prev));
      }
    },
    [],
  );

  // Load jurisdictions + restore interrupted draft if present.
  useEffect(() => {
    let active = true;
    jurisdictionsService
      .publicList()
      .then((items) => {
        if (!active) return;
        setJurisdictions(items);
        if (items.length === 1) setJurisdictionId((prev) => prev || items[0].id);
      })
      .catch((err) => {
        if (active) setJurisdictionsError(getApiErrorMessage(err, "Could not load jurisdictions."));
      });

    void loadPendingDraft().then((draft) => {
      if (!active || !draft) return;
      setClientUuid(draft.clientUuid);
      setDescription(draft.description);
      setDamageType((draft.damageType as DamageType) || "unknown");
      setSeverity((draft.severity as SeverityLevel | "") || "");
      setJurisdictionId(draft.jurisdictionId);
      setAddress(draft.address);
      setLatitude(draft.latitude);
      setLongitude(draft.longitude);
      setGpsAccuracyM(draft.gpsAccuracyM);
      setLocationSource(draft.locationSource);
      setLocationCapturedAt(draft.capturedAt);
      if (draft.contextPhoto instanceof File) {
        void updateSlotFile("context", draft.contextPhoto, draft.capturedAt);
      }
      if (draft.detailPhoto instanceof File) {
        void updateSlotFile("detail", draft.detailPhoto, draft.capturedAt);
      }
      setDraftRestored(true);
    });

    return () => {
      active = false;
    };
  }, [updateSlotFile]);

  // Cleanup preview object URLs on unmount.
  useEffect(() => {
    return () => {
      if (contextSlot.previewUrl) URL.revokeObjectURL(contextSlot.previewUrl);
      if (detailSlot.previewUrl) URL.revokeObjectURL(detailSlot.previewUrl);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Poll processing status on post-submission confirmation card (stops once done).
  const refreshSubmissionStatus = useCallback(async (reportId: string) => {
    setRefreshingStatus(true);
    try {
      const [latest, preds] = await Promise.all([
        reportsService.get(reportId),
        reportsService.getPredictions(reportId),
      ]);
      setSubmittedReport(latest);
      setSubmittedPrediction(preds);
    } catch {
      // Keep current confirmation view if polling fails transiently.
    } finally {
      setRefreshingStatus(false);
    }
  }, []);

  useEffect(() => {
    if (!submittedReport) return;
    const status = submittedPrediction?.processing_status ?? submittedReport.processing_status;
    if (status !== "queued" && status !== "processing") return;
    const timer = window.setInterval(() => {
      void refreshSubmissionStatus(submittedReport.id);
    }, 3500);
    return () => window.clearInterval(timer);
  }, [submittedReport, submittedPrediction, refreshSubmissionStatus]);

  const handleFileChange = (slot: PhotoSlot) => (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    void updateSlotFile(slot, file);
  };

  const clearSlot = (slot: PhotoSlot) => {
    const current = slot === "context" ? contextSlot : detailSlot;
    if (current.previewUrl) URL.revokeObjectURL(current.previewUrl);
    if (slot === "context") setContextSlot(EMPTY_SLOT);
    else setDetailSlot(EMPTY_SLOT);
  };

  const requestGps = () => {
    if (!("geolocation" in navigator)) {
      setGpsMessage({ tone: "warning", text: dict.reportForm.gpsDeniedFallback });
      setShowManualMap(true);
      return;
    }
    setLocating(true);
    setGpsMessage(null);
    navigator.geolocation.getCurrentPosition(
      (position) => {
        const lat = position.coords.latitude;
        const lng = position.coords.longitude;
        const acc = Math.round(position.coords.accuracy);
        setLatitude(lat.toFixed(6));
        setLongitude(lng.toFixed(6));
        setGpsAccuracyM(acc);
        setLocationSource("gps");
        setLocationCapturedAt(new Date(position.timestamp || Date.now()).toISOString());
        setErrors((curr) => ({ ...curr, coords: undefined }));
        setLocating(false);
        if (acc > 60) {
          setGpsMessage({
            tone: "warning",
            text: format(dict.reportForm.gpsPoorAccuracy, { m: acc }),
          });
          setShowManualMap(true);
        } else {
          setGpsMessage({
            tone: "success",
            text: format(dict.reportForm.gpsAccuracy, { m: acc }),
          });
        }
      },
      () => {
        setLocating(false);
        setGpsMessage({ tone: "warning", text: dict.reportForm.gpsDeniedFallback });
        setShowManualMap(true);
      },
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 0 },
    );
  };

  const handleManualPick = (lat: number, lng: number) => {
    setLatitude(String(lat));
    setLongitude(String(lng));
    setGpsAccuracyM(null);
    setLocationSource("manual");
    setLocationCapturedAt(new Date().toISOString());
    setErrors((curr) => ({ ...curr, coords: undefined }));
    setGpsMessage({
      tone: "info",
      text: dict.reportForm.manualMapHint,
    });
  };

  const parsedLat = latitude !== "" && !Number.isNaN(Number(latitude)) ? Number(latitude) : null;
  const parsedLng = longitude !== "" && !Number.isNaN(Number(longitude)) ? Number(longitude) : null;
  const isVerifiedGps = locationSource === "gps" && gpsAccuracyM !== null && parsedLat !== null && parsedLng !== null;

  const validate = (): boolean => {
    const next: FormErrors = {};
    if (!contextSlot.file) next.contextPhoto = dict.reportForm.contextRequiredError;
    if (!jurisdictionId) next.jurisdiction_id = dict.reportForm.jurisdictionRequiredError;
    if (
      parsedLat === null ||
      parsedLng === null ||
      parsedLat < -90 ||
      parsedLat > 90 ||
      parsedLng < -180 ||
      parsedLng > 180
    ) {
      next.coords = dict.reportForm.coordsRequiredError;
    }
    setErrors(next);
    return Object.keys(next).length === 0;
  };

  const performSubmit = async () => {
    if (!validate() || !contextSlot.file) return;
    setSubmitting(true);
    setNetworkError(null);

    const draft: PendingReportDraft = {
      clientUuid,
      description: description.trim(),
      damageType,
      severity,
      jurisdictionId,
      address: address.trim(),
      latitude,
      longitude,
      gpsAccuracyM,
      locationSource,
      capturedAt: contextSlot.capturedAt ?? locationCapturedAt ?? new Date().toISOString(),
      contextPhoto: contextSlot.file,
      detailPhoto: detailSlot.file,
      savedAt: new Date().toISOString(),
    };
    // Save draft with the exact Idempotency-Key BEFORE sending so retries never duplicate.
    await savePendingDraft(draft);

    const files: File[] = [contextSlot.file];
    const roles: ("context" | "detail")[] = ["context"];
    if (detailSlot.file) {
      files.push(detailSlot.file);
      roles.push("detail");
    }

    try {
      const report = await reportsService.createWithImages(
        {
          description: draft.description || undefined,
          damage_type: draft.damageType,
          severity_claim: draft.severity || null,
          latitude: Number(draft.latitude),
          longitude: Number(draft.longitude),
          jurisdiction_id: draft.jurisdictionId,
          address_text: draft.address || undefined,
          client_uuid: draft.clientUuid,
          gps_accuracy_m: draft.locationSource === "gps" ? draft.gpsAccuracyM : null,
          captured_at: draft.capturedAt,
          location_source: draft.locationSource,
          image_roles: roles,
        },
        files,
      );
      await clearPendingDraft();
      setDraftRestored(false);
      setSubmittedReport(report);
      success(dict.reportForm.submittedTitle);
      void refreshSubmissionStatus(report.id);
    } catch (err) {
      const msg = getApiErrorMessage(err, dict.reportForm.networkRetryBody);
      setNetworkError(msg);
      toastError(msg);
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    void performSubmit();
  };

  const renderQualityNotes = (slot: PhotoSlotState) => {
    if (slot.checking) {
      return <p className="text-xs text-slate-500">{dict.reportForm.qualityChecking}</p>;
    }
    if (!slot.quality) return null;
    if (slot.quality.issues.length === 0) {
      return (
        <p className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-700">
          <CheckCircleIcon className="h-4 w-4" />
          {dict.reportForm.qualityGood} ({slot.quality.width}×{slot.quality.height} px)
        </p>
      );
    }
    return (
      <div className="space-y-1.5 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
        {slot.quality.issues.map((issue, idx) => (
          <div key={`${issue.code}-${idx}`} className="flex items-start gap-2">
            <WarningIcon className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-700" />
            <span>
              {issue.code === "blur" && dict.reportForm.qualityBlur}
              {issue.code === "dark" && dict.reportForm.qualityDark}
              {issue.code === "bright" && dict.reportForm.qualityBright}
              {issue.code === "low_res" &&
                format(dict.reportForm.qualityLowRes, { w: issue.width ?? 0, h: issue.height ?? 0 })}
              {issue.code === "edge_crop" && dict.reportForm.qualityEdge}
            </span>
          </div>
        ))}
        <p className="border-t border-amber-200 pt-1.5 text-[11px] text-amber-800">
          {dict.reportForm.qualityLargeAreaNote}
        </p>
      </div>
    );
  };

  const renderPhotoSlot = (
    slot: PhotoSlot,
    state: PhotoSlotState,
    title: string,
    badge: string,
    help: string,
    inputRef: React.RefObject<HTMLInputElement>,
    requiredBadge: boolean,
  ) => (
    <div className="space-y-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4">
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
            <Badge tone={requiredBadge ? "brand" : "neutral"}>{badge}</Badge>
          </div>
          <p className="mt-0.5 text-xs text-slate-600">{help}</p>
        </div>
      </div>

      <input
        ref={inputRef}
        type="file"
        accept="image/jpeg,image/png,image/webp"
        className="sr-only"
        onChange={handleFileChange(slot)}
      />

      {state.error && <Alert tone="error">{state.error}</Alert>}

      {state.previewUrl && state.file ? (
        <div className="space-y-3">
          <div className="overflow-hidden rounded-lg border border-slate-200 bg-white">
            <img
              src={state.previewUrl}
              alt={title}
              className="max-h-64 w-full object-contain bg-slate-100"
            />
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
            <span className="truncate">
              {state.file.name} · {formatBytes(state.file.size)}
            </span>
            {state.capturedAt && (
              <span>
                {dict.reportForm.captureTimestamp}: {formatDateTime(state.capturedAt)}
              </span>
            )}
          </div>
          {renderQualityNotes(state)}
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="secondary" onClick={() => setCameraSlot(slot)}>
              <CameraIcon className="h-4 w-4" />
              {dict.reportForm.retake}
            </Button>
            <Button size="sm" variant="secondary" onClick={() => inputRef.current?.click()}>
              {dict.reportForm.uploadGallery}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => clearSlot(slot)}>
              {dict.reportForm.remove}
            </Button>
          </div>
        </div>
      ) : (
        <div className="grid gap-2.5 sm:grid-cols-2">
          <Button size="lg" fullWidth onClick={() => setCameraSlot(slot)} className="min-h-[48px]">
            <CameraIcon className="h-5 w-5" />
            {dict.reportForm.openCamera}
          </Button>
          <Button
            size="lg"
            variant="secondary"
            fullWidth
            onClick={() => inputRef.current?.click()}
            className="min-h-[48px]"
          >
            {dict.reportForm.uploadGallery}
          </Button>
        </div>
      )}
    </div>
  );

  // Post-submission confirmation screen
  if (submittedReport) {
    const processingStatus = submittedPrediction?.processing_status ?? submittedReport.processing_status;
    const requiresReview = submittedPrediction?.requires_manual_review ?? submittedReport.requires_manual_review;
    const decision = submittedPrediction?.decision ?? submittedReport.prediction?.decision ?? null;
    const categories = submittedPrediction?.damage_categories ?? submittedReport.prediction?.damage_categories ?? [];
    const ticket = submittedReport.ticket;

    return (
      <div className="mx-auto max-w-2xl space-y-5">
        <Card>
          <CardBody className="space-y-5 p-6">
            <div className="flex items-start gap-3">
              <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-emerald-50 text-emerald-700">
                <CheckCircleIcon className="h-6 w-6" />
              </div>
              <div>
                <h1 className="text-xl font-semibold text-slate-900">{dict.reportForm.submittedTitle}</h1>
                <p className="mt-1 text-sm text-slate-600">{dict.reportForm.submittedBody}</p>
              </div>
            </div>

            <dl className="divide-y divide-slate-100 rounded-xl border border-slate-200 bg-slate-50 px-4">
              <div className="flex items-center justify-between gap-4 py-3 text-sm">
                <dt className="font-medium text-slate-500">{dict.reportForm.reportIdLabel}</dt>
                <dd className="font-mono font-semibold text-slate-900">{submittedReport.reference_code}</dd>
              </div>
              <div className="flex items-center justify-between gap-4 py-3 text-sm">
                <dt className="font-medium text-slate-500">{dict.reportForm.processingLabel}</dt>
                <dd>
                  <Badge tone={processingStatus === "completed" ? "success" : processingStatus === "failed" ? "warning" : "info"}>
                    {dict.status.processing[processingStatus] ?? processingStatus}
                  </Badge>
                </dd>
              </div>
              <div className="flex items-center justify-between gap-4 py-3 text-sm">
                <dt className="font-medium text-slate-500">{dict.reportForm.predictionLabel}</dt>
                <dd className="text-right text-slate-900">
                  {decision === "damage_detected" && categories.length > 0
                    ? categories.map((code) => dict.status.damage[code as DamageType] ?? code).join(", ")
                    : decision === "no_damage_detected"
                      ? submittedPrediction?.decision_message ?? "No damage detected"
                      : decision === "manual_review"
                        ? dict.reportForm.manualReviewNeeded
                        : dict.common.pending}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-4 py-3 text-sm">
                <dt className="font-medium text-slate-500">{dict.reportForm.manualReviewLabel}</dt>
                <dd className="text-right text-slate-900">
                  {requiresReview ? dict.reportForm.manualReviewNeeded : dict.reportForm.manualReviewNotNeeded}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-4 py-3 text-sm">
                <dt className="font-medium text-slate-500">{dict.reportForm.mergedLabel}</dt>
                <dd className="text-right text-slate-900">
                  {ticket
                    ? ticket.is_merged
                      ? format(dict.reportForm.mergedYes, { ticket: ticket.ticket_number })
                      : format(dict.reportForm.mergedLinked, { ticket: ticket.ticket_number })
                    : dict.reportForm.mergedNo}
                </dd>
              </div>
            </dl>

            <div className="flex flex-col gap-2.5 sm:flex-row sm:flex-wrap">
              <Link to={`/citizen/reports/${submittedReport.id}`} className="sm:flex-1">
                <Button size="lg" fullWidth>
                  {dict.reportForm.viewReportDetail}
                </Button>
              </Link>
              {ticket && (
                <Link to={`/citizen/tickets/${ticket.id}`} className="sm:flex-1">
                  <Button size="lg" variant="secondary" fullWidth>
                    {dict.reportForm.trackTicketButton}
                  </Button>
                </Link>
              )}
              <Button
                size="lg"
                variant="secondary"
                loading={refreshingStatus}
                onClick={() => void refreshSubmissionStatus(submittedReport.id)}
              >
                {dict.reportForm.checkStatus}
              </Button>
            </div>
            <button
              type="button"
              onClick={() => {
                setSubmittedReport(null);
                setSubmittedPrediction(null);
                setClientUuid(makeUuid());
                clearSlot("context");
                clearSlot("detail");
                setDescription("");
              }}
              className="text-sm font-medium text-brand-700 hover:underline"
            >
              {dict.reportForm.submitAnother}
            </button>
          </CardBody>
        </Card>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <div>
        <p className="text-xs font-semibold uppercase tracking-[0.12em] text-brand-700">
          {dict.reportForm.eyebrow}
        </p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900">
          {dict.reportForm.title}
        </h1>
        <p className="mt-1 text-sm text-slate-600">{dict.reportForm.subtitle}</p>
      </div>

      {jurisdictionsError && <Alert tone="error">{jurisdictionsError}</Alert>}

      {draftRestored && (
        <Alert tone="info">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span>{dict.dashboard.pendingDraftBody}</span>
            <button
              type="button"
              onClick={async () => {
                await clearPendingDraft();
                setDraftRestored(false);
                setClientUuid(makeUuid());
              }}
              className="text-xs font-semibold underline"
            >
              {dict.dashboard.pendingDraftDiscard}
            </button>
          </div>
        </Alert>
      )}

      {networkError && (
        <Alert tone="warning">
          <div className="space-y-2">
            <p className="font-semibold text-slate-900">{dict.reportForm.networkRetryTitle}</p>
            <p className="text-sm">{networkError}</p>
            <p className="text-xs text-slate-700">{dict.reportForm.networkRetryBody}</p>
            <Button size="sm" loading={submitting} onClick={() => void performSubmit()}>
              {dict.reportForm.retrySubmit}
            </Button>
          </div>
        </Alert>
      )}

      <form onSubmit={handleSubmit} className="space-y-5" noValidate>
        {/* STEP 1: Photos & framing guidance */}
        <Card>
          <CardHeader title={dict.reportForm.stepPhotos} />
          <CardBody className="space-y-4">
            {/* Distance & Safety Guidance */}
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
              <h2 className="text-sm font-semibold text-slate-900">{dict.reportForm.framingTitle}</h2>
              <p className="mt-1 text-sm font-medium text-brand-800">{dict.reportForm.framingDistance}</p>
              <ul className="mt-2.5 grid gap-1.5 text-xs text-slate-700 sm:grid-cols-2">
                <li>• {dict.reportForm.tipFullDamage}</li>
                <li>• {dict.reportForm.tipSurroundingRoad}</li>
                <li>• {dict.reportForm.tipAvoidCloseUp}</li>
                <li>• {dict.reportForm.tipAvoidFar}</li>
                <li>• {dict.reportForm.tipLighting}</li>
                <li className="font-semibold text-amber-800">• {dict.reportForm.tipNoTraffic}</li>
              </ul>
              <p className="mt-2.5 text-[11px] text-slate-500">{dict.reportForm.framingDisclaimer}</p>
            </div>

            {errors.contextPhoto && <Alert tone="error">{errors.contextPhoto}</Alert>}

            {renderPhotoSlot(
              "context",
              contextSlot,
              dict.reportForm.contextPhotoTitle,
              dict.reportForm.contextPhotoBadge,
              dict.reportForm.contextPhotoHelp,
              contextInputRef,
              true,
            )}

            {renderPhotoSlot(
              "detail",
              detailSlot,
              dict.reportForm.detailPhotoTitle,
              dict.reportForm.detailPhotoBadge,
              dict.reportForm.detailPhotoHelp,
              detailInputRef,
              false,
            )}

            {/* Privacy note */}
            <div className="flex items-start gap-2.5 rounded-lg border border-slate-200 bg-white px-3.5 py-3 text-xs text-slate-600">
              <ShieldIcon className="mt-0.5 h-4 w-4 shrink-0 text-brand-700" />
              <div>
                <p className="font-semibold text-slate-900">{dict.reportForm.privacyNoteTitle}</p>
                <p className="mt-0.5">{dict.reportForm.privacyNoteBody}</p>
              </div>
            </div>
          </CardBody>
        </Card>

        {/* STEP 2: Location verification */}
        <Card>
          <CardHeader title={dict.reportForm.stepLocation} description={dict.reportForm.locationTitle} />
          <CardBody className="space-y-4">
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5 text-xs text-slate-700">
              <p className="font-semibold text-slate-900">{dict.reportForm.locationWhyTitle}</p>
              <p className="mt-0.5">{dict.reportForm.locationWhyBody}</p>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <Button size="lg" variant="secondary" loading={locating} onClick={requestGps} className="min-h-[48px]">
                <MapPinIcon className="h-5 w-5" />
                {locating ? dict.reportForm.locating : dict.reportForm.useGps}
              </Button>
              {parsedLat !== null && parsedLng !== null && (
                <Badge tone={isVerifiedGps ? "success" : "warning"}>
                  {isVerifiedGps ? dict.common.verifiedGps : dict.common.unverifiedLocation}
                </Badge>
              )}
              {gpsAccuracyM !== null && (
                <span className="text-xs font-medium text-slate-600">
                  {format(dict.reportForm.gpsAccuracy, { m: gpsAccuracyM })}
                </span>
              )}
            </div>

            {gpsMessage && <Alert tone={gpsMessage.tone}>{gpsMessage.text}</Alert>}
            {errors.coords && <Alert tone="error">{errors.coords}</Alert>}

            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <p className="text-xs font-medium text-slate-600">{dict.reportForm.manualMapHint}</p>
                <button
                  type="button"
                  onClick={() => setShowManualMap((v) => !v)}
                  className="text-xs font-semibold text-brand-700 hover:underline"
                >
                  {showManualMap ? dict.common.close : dict.reportForm.manualToggle}
                </button>
              </div>
              {showManualMap && (
                <CitizenMapPicker
                  latitude={parsedLat}
                  longitude={parsedLng}
                  accuracyM={gpsAccuracyM}
                  verified={isVerifiedGps}
                  onSelect={handleManualPick}
                />
              )}
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <Select
                label={dict.reportForm.jurisdiction}
                value={jurisdictionId}
                onChange={(event) => {
                  setJurisdictionId(event.target.value);
                  setErrors((curr) => ({ ...curr, jurisdiction_id: undefined }));
                }}
                error={errors.jurisdiction_id}
                required
              >
                <option value="">{dict.reportForm.selectJurisdiction}</option>
                {jurisdictions.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name} ({item.code})
                  </option>
                ))}
              </Select>
              <Input
                label={dict.reportForm.addressLabel}
                placeholder={dict.reportForm.addressPlaceholder}
                value={address}
                onChange={(event) => setAddress(event.target.value)}
                maxLength={255}
              />
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <Input
                label={dict.reportForm.latitude}
                inputMode="decimal"
                placeholder="12.971600"
                value={latitude}
                onChange={(event) => {
                  setLatitude(event.target.value);
                  setLocationSource("manual");
                  setGpsAccuracyM(null);
                }}
              />
              <Input
                label={dict.reportForm.longitude}
                inputMode="decimal"
                placeholder="77.594600"
                value={longitude}
                onChange={(event) => {
                  setLongitude(event.target.value);
                  setLocationSource("manual");
                  setGpsAccuracyM(null);
                }}
              />
            </div>

            {locationCapturedAt && (
              <p className="text-xs text-slate-500">
                {dict.reportForm.captureTimestamp}: {formatDateTime(locationCapturedAt)}
              </p>
            )}
          </CardBody>
        </Card>

        {/* STEP 3: Optional details */}
        <Card>
          <CardHeader title={dict.reportForm.stepDetails} />
          <CardBody className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <Select
                label={dict.reportForm.damageTypeLabel}
                value={damageType}
                onChange={(event) => setDamageType(event.target.value as DamageType)}
              >
                {(["unknown", "D00", "D10", "D20", "D40"] as const).map((code) => (
                  <option key={code} value={code}>
                    {dict.status.damage[code]}
                  </option>
                ))}
              </Select>
              <Select
                label={dict.reportForm.severityLabel}
                value={severity}
                onChange={(event) => setSeverity(event.target.value as SeverityLevel | "")}
              >
                <option value="">{dict.reportForm.notSure}</option>
                {(["low", "medium", "high", "critical"] as const).map((level) => (
                  <option key={level} value={level}>
                    {dict.status.severity[level]}
                  </option>
                ))}
              </Select>
            </div>
            <Textarea
              label={dict.reportForm.descriptionLabel}
              placeholder={dict.reportForm.descriptionPlaceholder}
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              hint={dict.reportForm.descriptionHint}
              maxLength={2000}
            />
          </CardBody>
        </Card>

        <div className="flex flex-col gap-3 sm:flex-row">
          <Button type="submit" size="lg" loading={submitting} fullWidth className="min-h-[50px] sm:w-auto sm:px-8">
            {submitting ? dict.reportForm.submittingButton : dict.reportForm.submitButton}
          </Button>
          <Button
            type="button"
            variant="secondary"
            size="lg"
            onClick={() => navigate("/citizen")}
            fullWidth
            className="min-h-[50px] sm:w-auto"
          >
            {dict.common.cancel}
          </Button>
        </div>
      </form>

      <CameraCaptureModal
        open={cameraSlot !== null}
        slotLabel={
          cameraSlot === "detail" ? dict.reportForm.detailPhotoTitle : dict.reportForm.contextPhotoTitle
        }
        onClose={() => setCameraSlot(null)}
        onCapture={(file) => {
          if (cameraSlot) void updateSlotFile(cameraSlot, file);
        }}
        onFallbackUpload={() => {
          if (cameraSlot === "detail") detailInputRef.current?.click();
          else contextInputRef.current?.click();
        }}
      />
    </div>
  );
}
