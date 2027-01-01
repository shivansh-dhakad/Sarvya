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
import { analyzeImageQuality, type ImageQualityReport } from "../../utils/imageQuality";
import { readExifGps } from "../../utils/exifGps";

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

const FIELD_CLASS =
  "w-full rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3.5 py-1.5 font-body text-body-md text-light-on-surface placeholder:text-light-outline focus:border-light-primary focus:outline-none focus:ring-2 focus:ring-light-primary";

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

  const getGpsPosition = (options: PositionOptions) =>
    new Promise<GeolocationPosition>((resolve, reject) => {
      navigator.geolocation.getCurrentPosition(resolve, reject, options);
    });

  const applyGpsPosition = (position: GeolocationPosition) => {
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
    } else {
      setGpsMessage({
        tone: "success",
        text: format(dict.reportForm.gpsAccuracy, { m: acc }),
      });
    }
  };

  const applyExifLocation = (lat: number, lng: number) => {
    setLatitude(lat.toFixed(6));
    setLongitude(lng.toFixed(6));
    setGpsAccuracyM(null);
    setLocationSource("manual");
    setLocationCapturedAt(new Date().toISOString());
    setErrors((curr) => ({ ...curr, coords: undefined }));
    setGpsMessage({ tone: "info", text: dict.reportForm.exifLocationFound });
  };

  // Resolve the device position. Falls back to a cached / network fix when the
  // high-accuracy attempt times out. Returns null when permission is denied.
  const resolveGpsPosition = async (): Promise<GeolocationPosition | null> => {
    if (!("geolocation" in navigator)) return null;
    try {
      return await getGpsPosition({ enableHighAccuracy: true, timeout: 10000, maximumAge: 0 });
    } catch (firstError) {
      if ((firstError as GeolocationPositionError | undefined)?.code === 1) return null;
      try {
        return await getGpsPosition({ enableHighAccuracy: false, timeout: 12000, maximumAge: 60000 });
      } catch {
        return null;
      }
    }
  };

  const requestGps = async () => {
    if (!("geolocation" in navigator)) {
      setGpsMessage({ tone: "warning", text: dict.reportForm.gpsDeniedFallback });
      return;
    }
    setLocating(true);
    setGpsMessage({ tone: "info", text: dict.reportForm.locating });
    const position = await resolveGpsPosition();
    if (position) {
      applyGpsPosition(position);
      return;
    }
    setLocating(false);
    setGpsMessage({ tone: "warning", text: dict.reportForm.gpsDeniedFallback });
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

  // Auto-select the location as soon as a photo is captured or uploaded.
  // Order: device GPS, then the photo's own EXIF GPS data, then a manual map hint.
  // The value is stored in the form state and saved with the report on submit.
  const autoLocationPhotoRef = useRef<File | null>(null);
  useEffect(() => {
    const photo = contextSlot.file ?? detailSlot.file;
    if (!photo) return;
    if (locationCapturedAt || (latitude !== "" && longitude !== "")) return;
    if (autoLocationPhotoRef.current === photo) return;
    autoLocationPhotoRef.current = photo;
    let cancelled = false;
    setLocating(true);
    setGpsMessage({ tone: "info", text: dict.reportForm.locating });
    void (async () => {
      const position = await resolveGpsPosition();
      if (cancelled) return;
      if (position) {
        applyGpsPosition(position);
        return;
      }
      const exif = await readExifGps(photo);
      if (cancelled) return;
      if (exif) {
        applyExifLocation(exif.latitude, exif.longitude);
        setLocating(false);
        return;
      }
      setLocating(false);
      autoLocationPhotoRef.current = null;
      setGpsMessage({ tone: "warning", text: dict.reportForm.gpsDeniedFallback });
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [contextSlot.file, detailSlot.file, locationCapturedAt, latitude, longitude]);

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
      return <p className="text-[11px] text-light-on-surface-variant">{dict.reportForm.qualityChecking}</p>;
    }
    if (!slot.quality) return null;
    if (slot.quality.issues.length === 0) {
      return (
        <p className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-700">
          <CheckCircleIcon className="h-3.5 w-3.5 shrink-0" />
          {dict.reportForm.qualityGood}
        </p>
      );
    }
    return (
      <div className="space-y-1 rounded-md border border-amber-200 bg-amber-50 p-2 text-[11px] text-amber-900">
        {slot.quality.issues.map((issue, idx) => (
          <div key={`${issue.code}-${idx}`} className="flex items-start gap-1.5">
            <WarningIcon className="mt-0.5 h-3 w-3 shrink-0 text-amber-700" />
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
        <p className="border-t border-amber-200 pt-1 text-[10px] text-amber-800">
          {dict.reportForm.qualityLargeAreaNote}
        </p>
      </div>
    );
  };

  const renderPhotoSlot = (
    slot: PhotoSlot,
    state: PhotoSlotState,
    titleShort: string,
    badge: string,
    help: string,
    inputRef: React.RefObject<HTMLInputElement>,
    requiredBadge: boolean,
  ) => (
    <div className="flex flex-col gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-low p-2.5">
      <div className="flex items-center justify-between gap-1">
        <h3 className="font-title text-label-lg text-light-on-surface">{titleShort}</h3>
        <span
          className={`rounded-full px-1.5 py-0.5 font-label text-label-sm ${
            requiredBadge
              ? "bg-light-secondary-container text-light-on-secondary-container"
              : "bg-light-surface-container text-light-on-surface-variant"
          }`}
        >
          {badge}
        </span>
      </div>
      <p className="font-label text-label-sm text-light-on-surface-variant">{help}</p>

      <input
        ref={inputRef}
        type="file"
        accept="image/jpeg,image/png,image/webp"
        className="sr-only"
        onChange={handleFileChange(slot)}
      />

      {state.error && <p className="font-label text-label-sm text-light-error">{state.error}</p>}

      {state.previewUrl && state.file ? (
        <div className="flex flex-col gap-1.5">
          <div className="overflow-hidden rounded-md border border-light-outline-variant bg-light-surface-container-lowest">
            <img src={state.previewUrl} alt={titleShort} className="h-24 w-full object-cover" />
          </div>
          {renderQualityNotes(state)}
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setCameraSlot(slot)}
              className="inline-flex items-center gap-1 rounded-full bg-light-primary px-2.5 py-1 font-label text-label-sm text-light-on-primary"
            >
              <CameraIcon className="h-3.5 w-3.5" />
              {dict.reportForm.retake}
            </button>
            <button
              type="button"
              onClick={() => inputRef.current?.click()}
              className="inline-flex items-center rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-2.5 py-1 font-label text-label-sm text-light-on-surface"
            >
              {dict.reportForm.galleryShort}
            </button>
            <button
              type="button"
              onClick={() => clearSlot(slot)}
              className="px-1.5 py-1 font-label text-label-sm text-light-tertiary-container hover:underline"
            >
              {dict.reportForm.remove}
            </button>
          </div>
        </div>
      ) : (
        <div className="mt-auto flex flex-col gap-1.5">
          <button
            type="button"
            onClick={() => setCameraSlot(slot)}
            className={`inline-flex w-full items-center justify-center gap-1 rounded-full px-2.5 py-1.5 font-label text-label-sm text-light-on-primary ${
              requiredBadge ? "bg-light-primary" : "bg-light-primary-container"
            }`}
          >
            <CameraIcon className="h-4 w-4" />
            {dict.reportForm.cameraShort}
          </button>
          <button
            type="button"
            onClick={() => inputRef.current?.click()}
            className="inline-flex w-full items-center justify-center gap-1 rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-2.5 py-1 font-label text-label-sm text-light-on-surface"
          >
            {dict.reportForm.galleryShort}
          </button>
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

    const rows = [
      {
        label: dict.reportForm.reportIdLabel,
        value: <span className="font-mono text-mono-sm text-light-on-surface">{submittedReport.reference_code}</span>,
      },
      {
        label: dict.reportForm.processingLabel,
        value: (
          <Badge tone={processingStatus === "completed" ? "success" : processingStatus === "failed" ? "warning" : "info"}>
            {dict.status.processing[processingStatus] ?? processingStatus}
          </Badge>
        ),
      },
      {
        label: dict.reportForm.predictionLabel,
        value: (
          <span className="font-body text-body-md text-light-on-surface">
            {decision === "damage_detected" && categories.length > 0
              ? categories.map((code) => dict.status.damage[code as DamageType] ?? code).join(", ")
              : decision === "no_damage_detected"
                ? submittedPrediction?.decision_message ?? "No damage detected"
                : decision === "manual_review"
                  ? dict.reportForm.manualReviewNeeded
                  : dict.common.pending}
          </span>
        ),
      },
      {
        label: dict.reportForm.manualReviewLabel,
        value: (
          <span className="font-body text-body-md text-light-on-surface">
            {requiresReview ? dict.reportForm.manualReviewNeeded : dict.reportForm.manualReviewNotNeeded}
          </span>
        ),
      },
      {
        label: dict.reportForm.mergedLabel,
        value: (
          <span className="font-body text-body-md text-light-on-surface">
            {ticket
              ? ticket.is_merged
                ? format(dict.reportForm.mergedYes, { ticket: ticket.ticket_number })
                : format(dict.reportForm.mergedLinked, { ticket: ticket.ticket_number })
              : dict.reportForm.mergedNo}
          </span>
        ),
      },
    ];

    return (
      <div className="mx-auto flex w-full max-w-md flex-col gap-gutter-sm">
        <section className="flex flex-col gap-gutter-md rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
          <div className="flex items-start gap-3">
            <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-success-container text-on-success-container">
              <CheckCircleIcon className="h-6 w-6" />
            </div>
            <div>
              <h1 className="font-headline text-headline-md text-light-on-surface">{dict.reportForm.submittedTitle}</h1>
              <p className="mt-1 font-body text-body-md text-light-on-surface-variant">
                {dict.reportForm.submittedBody}
              </p>
            </div>
          </div>

          <dl className="divide-y divide-light-outline-variant rounded-md border border-light-outline-variant bg-light-surface-container-low px-3">
            {rows.map((row) => (
              <div key={row.label} className="flex items-center justify-between gap-3 py-3">
                <dt className="shrink-0 font-label text-label-sm text-light-on-surface-variant">{row.label}</dt>
                <dd className="min-w-0 text-right">{row.value}</dd>
              </div>
            ))}
          </dl>

          <div className="flex flex-col gap-2">
            <Link
              to={`/citizen/reports/${submittedReport.id}`}
              className="inline-flex items-center justify-center rounded-full bg-light-primary px-4 py-2.5 font-body text-label-lg text-light-on-primary"
            >
              {dict.reportForm.viewReportDetail}
            </Link>
            {ticket && (
              <Link
                to={`/citizen/tickets/${ticket.id}`}
                className="inline-flex items-center justify-center rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-4 py-2.5 font-body text-label-lg text-light-on-surface"
              >
                {dict.reportForm.trackTicketButton}
              </Link>
            )}
            <button
              type="button"
              disabled={refreshingStatus}
              onClick={() => void refreshSubmissionStatus(submittedReport.id)}
              className="inline-flex items-center justify-center rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-4 py-2.5 font-body text-label-lg text-light-on-surface disabled:opacity-60"
            >
              {dict.reportForm.checkStatus}
            </button>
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
            className="self-start font-label text-label-lg text-light-primary hover:underline"
          >
            {dict.reportForm.submitAnother}
          </button>
        </section>
      </div>
    );
  }

  return (
    <div className="mx-auto flex w-full max-w-md flex-col gap-gutter-sm">
      {/* Compact header row */}
      <section className="flex items-center justify-between gap-gutter-sm">
        <div className="flex flex-col">
          <h1 className="font-headline text-headline-md text-light-on-surface">{dict.reportForm.title}</h1>
          <p className="font-label text-label-sm text-light-on-surface-variant">{dict.reportForm.compactSubtitle}</p>
        </div>
        <span className="shrink-0 rounded-full bg-light-primary px-2.5 py-1 font-mono text-mono-sm uppercase text-light-on-primary">
          {dict.reportForm.stepsBadge}
        </span>
      </section>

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
            <p className="font-semibold text-light-on-surface">{dict.reportForm.networkRetryTitle}</p>
            <p className="text-sm">{networkError}</p>
            <p className="text-xs text-light-on-surface-variant">{dict.reportForm.networkRetryBody}</p>
            <button
              type="button"
              disabled={submitting}
              onClick={() => void performSubmit()}
              className="rounded-full bg-light-primary px-4 py-1.5 font-label text-label-sm text-light-on-primary disabled:opacity-60"
            >
              {dict.reportForm.retrySubmit}
            </button>
          </div>
        </Alert>
      )}

      <form onSubmit={handleSubmit} className="flex flex-col gap-gutter-sm" noValidate>
        {/* STEP 1: Photos */}
        <section className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
          <div className="flex items-center justify-between gap-gutter-sm">
            <h2 className="font-headline text-title-md text-light-on-surface">{dict.reportForm.stepPhotosTitle}</h2>
            <span className="font-mono text-mono-sm text-light-primary">
              {format(dict.reportForm.stepCounter, { n: 1 })}
            </span>
          </div>

          <div className="flex items-center gap-2 rounded-md bg-light-primary px-3 py-2">
            <ShieldIcon className="h-4 w-4 shrink-0 text-light-on-tertiary-container" />
            <p className="text-pretty font-label text-label-sm text-light-on-primary-container">
              {dict.reportForm.safetyLead}{" "}
              <span className="text-light-on-tertiary-container">{dict.reportForm.safetyWarn}</span>
            </p>
          </div>

          {errors.contextPhoto && <Alert tone="error">{errors.contextPhoto}</Alert>}

          <div className="grid grid-cols-2 gap-2">
            {renderPhotoSlot(
              "context",
              contextSlot,
              dict.reportForm.slotContext,
              dict.reportForm.badgeRequiredShort,
              dict.reportForm.contextShortHelp,
              contextInputRef,
              true,
            )}
            {renderPhotoSlot(
              "detail",
              detailSlot,
              dict.reportForm.slotDetail,
              dict.reportForm.badgeOptionalShort,
              dict.reportForm.detailShortHelp,
              detailInputRef,
              false,
            )}
          </div>

          <div className="flex items-center gap-1.5 px-1 text-light-on-surface-variant">
            <ShieldIcon className="h-4 w-4 shrink-0 text-light-primary" />
            <span className="font-label text-label-sm">{dict.reportForm.privacyShort}</span>
          </div>
        </section>

        {/* STEP 2: Location */}
        <section className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
          <div className="flex items-center justify-between gap-gutter-sm">
            <h2 className="font-headline text-title-md text-light-on-surface">{dict.reportForm.stepLocationTitle}</h2>
            <button
              type="button"
              disabled={locating}
              onClick={requestGps}
              className="inline-flex items-center gap-1 rounded-full bg-light-secondary-container px-2.5 py-1 font-label text-label-sm text-light-on-secondary-container disabled:opacity-60"
            >
              <MapPinIcon className="h-4 w-4" />
              {locating ? dict.reportForm.locating : dict.reportForm.useGpsShort}
            </button>
          </div>

          <div className="relative overflow-hidden rounded-md border border-light-outline-variant bg-light-surface-container-low">
            <CitizenMapPicker
              latitude={parsedLat}
              longitude={parsedLng}
              accuracyM={gpsAccuracyM}
              verified={isVerifiedGps}
              height="clamp(260px, 55vw, 360px)"
              onSelect={handleManualPick}
            />
            <span className="pointer-events-none absolute bottom-1.5 left-1.5 rounded border border-light-outline-variant bg-light-surface-container-lowest px-2 py-0.5 font-label text-label-sm text-light-on-surface">
              {dict.reportForm.mapTapHint}
            </span>
            <span className="pointer-events-none absolute bottom-1.5 right-1.5 rounded bg-light-primary px-2 py-0.5 font-mono text-mono-sm tabular-nums text-light-on-primary">
              {parsedLat !== null && parsedLng !== null
                ? `${parsedLat.toFixed(4)}, ${parsedLng.toFixed(4)}`
                : "—"}
            </span>
          </div>

          {(parsedLat !== null && parsedLng !== null) || gpsAccuracyM !== null ? (
            <div className="flex flex-wrap items-center gap-2">
              {parsedLat !== null && parsedLng !== null && (
                <Badge tone={isVerifiedGps ? "success" : "warning"}>
                  {isVerifiedGps ? dict.common.verifiedGps : dict.common.unverifiedLocation}
                </Badge>
              )}
              {gpsAccuracyM !== null && (
                <span className="font-label text-label-sm text-light-on-surface-variant">
                  {format(dict.reportForm.gpsAccuracy, { m: gpsAccuracyM })}
                </span>
              )}
            </div>
          ) : null}

          {gpsMessage && <Alert tone={gpsMessage.tone}>{gpsMessage.text}</Alert>}
          {errors.coords && <Alert tone="error">{errors.coords}</Alert>}

          <div className="flex flex-col gap-2">
            <div className="flex flex-col gap-1">
              <label htmlFor="report-jurisdiction" className="font-label text-label-sm text-light-on-surface">
                {dict.reportForm.jurisdiction} *
              </label>
              <select
                id="report-jurisdiction"
                value={jurisdictionId}
                onChange={(event) => {
                  setJurisdictionId(event.target.value);
                  setErrors((curr) => ({ ...curr, jurisdiction_id: undefined }));
                }}
                className={FIELD_CLASS}
              >
                <option value="">{dict.reportForm.selectJurisdiction}</option>
                {jurisdictions.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name} ({item.code})
                  </option>
                ))}
              </select>
              {errors.jurisdiction_id && (
                <p className="font-label text-label-sm text-light-error">{errors.jurisdiction_id}</p>
              )}
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor="report-address" className="font-label text-label-sm text-light-on-surface">
                {dict.reportForm.addressLabel}
              </label>
              <input
                id="report-address"
                type="text"
                value={address}
                onChange={(event) => setAddress(event.target.value)}
                maxLength={255}
                placeholder={dict.reportForm.addressPlaceholder}
                className={FIELD_CLASS}
              />
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div className="flex flex-col gap-1">
                <label htmlFor="report-lat" className="font-label text-label-sm text-light-on-surface">
                  {dict.reportForm.latitude}
                </label>
                <input
                  id="report-lat"
                  inputMode="decimal"
                  placeholder="12.971600"
                  value={latitude}
                  onChange={(event) => {
                    setLatitude(event.target.value);
                    setLocationSource("manual");
                    setGpsAccuracyM(null);
                  }}
                  className={FIELD_CLASS}
                />
              </div>
              <div className="flex flex-col gap-1">
                <label htmlFor="report-lng" className="font-label text-label-sm text-light-on-surface">
                  {dict.reportForm.longitude}
                </label>
                <input
                  id="report-lng"
                  inputMode="decimal"
                  placeholder="77.594600"
                  value={longitude}
                  onChange={(event) => {
                    setLongitude(event.target.value);
                    setLocationSource("manual");
                    setGpsAccuracyM(null);
                  }}
                  className={FIELD_CLASS}
                />
              </div>
            </div>
          </div>
        </section>

        {/* STEP 3: Details & submit */}
        <section className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
          <div className="flex items-center justify-between gap-gutter-sm">
            <h2 className="font-headline text-title-md text-light-on-surface">{dict.reportForm.stepDetailsTitle}</h2>
            <span className="font-mono text-mono-sm text-light-on-surface-variant">{dict.common.optional}</span>
          </div>

          <div className="flex flex-col gap-2">
            <div className="flex flex-col gap-1">
              <label htmlFor="report-damage" className="font-label text-label-sm text-light-on-surface">
                {dict.reportForm.damageTypeLabel}
              </label>
              <select
                id="report-damage"
                value={damageType}
                onChange={(event) => setDamageType(event.target.value as DamageType)}
                className={FIELD_CLASS}
              >
                {(["unknown", "D00", "D10", "D20", "D40"] as const).map((code) => (
                  <option key={code} value={code}>
                    {dict.status.damage[code]}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor="report-severity" className="font-label text-label-sm text-light-on-surface">
                {dict.reportForm.severityLabel}
              </label>
              <select
                id="report-severity"
                value={severity}
                onChange={(event) => setSeverity(event.target.value as SeverityLevel | "")}
                className={FIELD_CLASS}
              >
                <option value="">{dict.reportForm.notSure}</option>
                {(["low", "medium", "high", "critical"] as const).map((level) => (
                  <option key={level} value={level}>
                    {dict.status.severity[level]}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor="report-notes" className="font-label text-label-sm text-light-on-surface">
                {dict.reportForm.descriptionLabel}
              </label>
              <textarea
                id="report-notes"
                rows={2}
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                maxLength={2000}
                placeholder={dict.reportForm.descriptionPlaceholder}
                className="w-full rounded-lg border border-light-outline-variant bg-light-surface-container-lowest px-3.5 py-1.5 font-body text-body-md text-light-on-surface placeholder:text-light-outline focus:border-light-primary focus:outline-none focus:ring-2 focus:ring-light-primary"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2 pt-1">
            <button
              type="button"
              onClick={() => navigate("/citizen")}
              className="inline-flex items-center justify-center rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-4 py-2 font-body text-label-lg text-light-on-surface"
            >
              {dict.common.cancel}
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex items-center justify-center rounded-full bg-light-primary px-4 py-2 font-body text-label-lg text-light-on-primary disabled:opacity-60"
            >
              {submitting ? dict.reportForm.submittingButton : dict.reportForm.submitButton}
            </button>
          </div>
        </section>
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
