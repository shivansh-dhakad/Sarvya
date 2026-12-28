import { useEffect, useMemo, useState } from "react";
import { Alert } from "../../components/ui/Alert";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { useToast } from "../../hooks/useToast";
import { getApiErrorMessage } from "../../services/api";
import { scoringService } from "../../services/admin.service";
import { formatDateTime } from "../../utils/format";
import type {
  RecalculationPreviewResult,
  ScoringConfiguration,
  ScoringPreviewResult,
  TicketPriority,
} from "../../types";

const WEIGHTED_KEYS = [
  "damage_severity",
  "road_importance",
  "unique_reports",
  "pending_duration",
  "traffic_exposure",
] as const;

const FACTOR_LABELS: Record<string, string> = {
  damage_severity: "Damage type & assessed extent",
  road_importance: "Road importance & critical locality",
  unique_reports: "Unique report count",
  pending_duration: "Pending duration",
  traffic_exposure: "Traffic exposure",
};

const SETTING_LABELS: Record<string, { label: string; unit: string }> = {
  spatial_matching_radius_m: { label: "Spatial matching radius", unit: "m" },
  matching_time_window_days: { label: "Matching time window", unit: "days" },
  hotspot_radius_m: { label: "Hotspot cluster radius", unit: "m" },
  hotspot_time_window_days: { label: "Hotspot time window", unit: "days" },
  hotspot_min_reporters: { label: "Hotspot min unique reporters", unit: "users" },
  hotspot_min_cluster_reporters: { label: "Hotspot cluster min reporters", unit: "users" },
  road_segment_max_distance_m: { label: "Road segment match distance", unit: "m" },
};

function priorityPillClasses(priority: TicketPriority | null): string {
  if (priority === "critical") return "bg-light-error-container text-light-on-error-container";
  if (priority === "high") return "bg-warning-container text-on-warning-container";
  if (priority === "medium") return "bg-light-secondary-container text-light-on-secondary-container";
  return "bg-light-surface-container text-light-on-surface-variant";
}

const inputClass =
  "w-full rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1.5 font-mono text-mono-sm text-light-on-surface focus:border-light-primary focus:outline-none focus:ring-2 focus:ring-light-primary/20";

export function ScoringPage() {
  const { success, error: toastError } = useToast();
  const configs = useApi(() => scoringService.list(), []);
  const meta = useApi(() => scoringService.meta(), []);

  const activeConfig = configs.data?.find((c) => c.is_active) ?? null;

  const [weights, setWeights] = useState<Record<string, number>>({
    damage_severity: 40,
    road_importance: 25,
    unique_reports: 15,
    pending_duration: 10,
    traffic_exposure: 10,
  });
  const [thresholds, setThresholds] = useState({ critical: 75, high: 55, medium: 35 });
  const [categoryScores, setCategoryScores] = useState<Record<string, number>>({
    D00: 35,
    D10: 40,
    D20: 65,
    D40: 80,
    unknown: 50,
  });
  const [extentMultipliers, setExtentMultipliers] = useState<Record<string, number>>({
    low: 0.6,
    medium: 0.8,
    high: 1.0,
    critical: 1.25,
  });
  const [settings, setSettings] = useState<Record<string, number>>({
    spatial_matching_radius_m: 25,
    matching_time_window_days: 30,
    hotspot_radius_m: 60,
    hotspot_time_window_days: 30,
    hotspot_min_reporters: 10,
    hotspot_min_cluster_reporters: 3,
    road_segment_max_distance_m: 30,
  });
  const [saturationReports, setSaturationReports] = useState(10);
  const [saturationDays, setSaturationDays] = useState(30);
  const [trafficScaleMax, setTrafficScaleMax] = useState(5);
  const [versionName, setVersionName] = useState("Default severity model");
  const [versionDesc, setVersionDesc] = useState("");
  const [preview, setPreview] = useState<ScoringPreviewResult | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [confirmPublish, setConfirmPublish] = useState(false);
  const [recalcPreview, setRecalcPreview] = useState<RecalculationPreviewResult | null>(null);
  const [recalcBusy, setRecalcBusy] = useState(false);
  const [inspectedVersion, setInspectedVersion] = useState<ScoringConfiguration | null>(null);
  const [activatingId, setActivatingId] = useState<string | null>(null);

  useEffect(() => {
    if (!activeConfig) return;
    setVersionName(activeConfig.name);
    const nextWeights: Record<string, number> = {};
    for (const f of activeConfig.factors) {
      if (WEIGHTED_KEYS.includes(f.factor_key as (typeof WEIGHTED_KEYS)[number])) {
        nextWeights[f.factor_key] = Math.round(Number(f.weight) * 1000) / 10;
      }
      if (f.factor_key === "priority_thresholds" && f.parameters) {
        setThresholds({
          critical: Number(f.parameters.critical ?? 75),
          high: Number(f.parameters.high ?? 55),
          medium: Number(f.parameters.medium ?? 35),
        });
      }
      if (f.factor_key === "damage_severity" && f.parameters) {
        if (f.parameters.category_scores && typeof f.parameters.category_scores === "object") {
          setCategoryScores(f.parameters.category_scores as Record<string, number>);
        }
        if (f.parameters.extent_multipliers && typeof f.parameters.extent_multipliers === "object") {
          setExtentMultipliers(f.parameters.extent_multipliers as Record<string, number>);
        }
      }
      if (f.factor_key === "unique_reports" && f.parameters?.saturation_reports) {
        setSaturationReports(Number(f.parameters.saturation_reports));
      }
      if (f.factor_key === "pending_duration" && f.parameters?.saturation_days) {
        setSaturationDays(Number(f.parameters.saturation_days));
      }
      if (f.factor_key === "traffic_exposure" && f.parameters?.scale_max) {
        setTrafficScaleMax(Number(f.parameters.scale_max));
      }
    }
    if (Object.keys(nextWeights).length === WEIGHTED_KEYS.length) {
      setWeights(nextWeights);
    }
    if (activeConfig.settings) {
      setSettings((prev) => ({
        ...prev,
        ...(Object.fromEntries(
          Object.entries(activeConfig.settings ?? {}).map(([k, v]) => [k, Number(v)]),
        ) as Record<string, number>),
      }));
    }
  }, [activeConfig?.id]);

  const weightTotal = useMemo(
    () => Math.round(WEIGHTED_KEYS.reduce((sum, key) => sum + Number(weights[key] ?? 0), 0) * 10) / 10,
    [weights],
  );

  const validationErrors = useMemo(() => {
    const errs: string[] = [];
    if (Math.abs(weightTotal - 100) > 0.1) {
      errs.push(`Factor weights must total exactly 100% (currently ${weightTotal}%).`);
    }
    if (!(thresholds.critical > thresholds.high && thresholds.high > thresholds.medium && thresholds.medium > 0 && thresholds.critical <= 100)) {
      errs.push("Priority thresholds must satisfy: 100 ≥ Critical > High > Medium > 0.");
    }
    for (const [k, v] of Object.entries(categoryScores)) {
      if (Number.isNaN(v) || v < 0 || v > 100) errs.push(`Damage category ${k} score must be 0–100.`);
    }
    if (settings.hotspot_min_cluster_reporters > settings.hotspot_min_reporters) {
      errs.push("Hotspot cluster min reporters cannot exceed hotspot min unique reporters.");
    }
    const limits = meta.data?.setting_limits ?? {};
    for (const [k, val] of Object.entries(settings)) {
      const lim = limits[k];
      if (lim && (val < lim.min || val > lim.max)) {
        errs.push(`${SETTING_LABELS[k]?.label ?? k} must be between ${lim.min} and ${lim.max}.`);
      }
    }
    return errs;
  }, [weightTotal, thresholds, categoryScores, settings, meta.data]);

  const buildFactorsPayload = () => [
    {
      factor_key: "damage_severity",
      weight: Math.round((weights.damage_severity / 100) * 10000) / 10000,
      parameters: {
        category_scores: categoryScores,
        extent_multipliers: extentMultipliers,
        critical_score_threshold: 80,
      },
    },
    {
      factor_key: "road_importance",
      weight: Math.round((weights.road_importance / 100) * 10000) / 10000,
      parameters: {
        road_class_scores: { arterial: 1.0, collector: 0.7, local: 0.4 },
        critical_locality_bonus: 0.2,
      },
    },
    {
      factor_key: "unique_reports",
      weight: Math.round((weights.unique_reports / 100) * 10000) / 10000,
      parameters: { saturation_reports: saturationReports },
    },
    {
      factor_key: "pending_duration",
      weight: Math.round((weights.pending_duration / 100) * 10000) / 10000,
      parameters: { saturation_days: saturationDays },
    },
    {
      factor_key: "traffic_exposure",
      weight: Math.round((weights.traffic_exposure / 100) * 10000) / 10000,
      parameters: { scale_max: trafficScaleMax },
    },
    {
      factor_key: "priority_thresholds",
      weight: 0,
      parameters: {
        critical: thresholds.critical,
        high: thresholds.high,
        medium: thresholds.medium,
      },
    },
  ];

  const runLivePreview = async () => {
    if (validationErrors.length > 0) {
      toastError(validationErrors[0]);
      return;
    }
    setPreviewLoading(true);
    try {
      const result = await scoringService.preview({
        factors: buildFactorsPayload(),
        settings,
      });
      setPreview(result);
    } catch (err) {
      toastError(getApiErrorMessage(err, "Could not run live preview."));
    } finally {
      setPreviewLoading(false);
    }
  };

  const publishNewVersion = async () => {
    if (validationErrors.length > 0) {
      toastError(validationErrors[0]);
      return;
    }
    setPublishing(true);
    try {
      const created = await scoringService.create({
        name: versionName.trim() || "Default severity model",
        description: versionDesc.trim() || "Updated weights and thresholds from admin console.",
        activate: true,
        factors: buildFactorsPayload(),
        settings,
      });
      success(`Published ${created.name} v${created.version}. Historical versions preserved.`);
      setVersionDesc("");
      setConfirmPublish(false);
      setRecalcPreview(null);
      configs.reload();
    } catch (err) {
      toastError(getApiErrorMessage(err, "Could not publish configuration."));
    } finally {
      setPublishing(false);
    }
  };

  const loadRecalcPreview = async () => {
    if (!activeConfig) return;
    setRecalcBusy(true);
    try {
      const res = await scoringService.previewRecalculate(activeConfig.id);
      setRecalcPreview(res);
    } catch (err) {
      toastError(getApiErrorMessage(err, "Could not preview recalculation."));
    } finally {
      setRecalcBusy(false);
    }
  };

  const executeRecalculate = async () => {
    if (!activeConfig) return;
    setRecalcBusy(true);
    try {
      const res = await scoringService.recalculate(activeConfig.id);
      success(`Recalculated ${res.recalculated} open ticket(s) with v${res.configuration_version}. Closed tickets unchanged.`);
      setRecalcPreview(null);
      configs.reload();
    } catch (err) {
      toastError(getApiErrorMessage(err, "Recalculation failed."));
    } finally {
      setRecalcBusy(false);
    }
  };

  const activateOldVersion = async (config: ScoringConfiguration) => {
    if (!window.confirm(`Activate ${config.name} v${config.version}? The current active version will remain in history.`)) return;
    setActivatingId(config.id);
    try {
      await scoringService.activate(config.id);
      success(`Activated ${config.name} v${config.version}.`);
      setRecalcPreview(null);
      configs.reload();
    } catch (err) {
      toastError(getApiErrorMessage(err));
    } finally {
      setActivatingId(null);
    }
  };

  const loading = configs.loading || meta.loading;

  return (
    <div className="flex flex-col gap-gutter-md">
      {/* Dark-Teal Header Strip */}
      <section className="flex flex-col gap-gutter-sm rounded-lg bg-light-primary p-gutter-md text-light-on-primary shadow-sm md:flex-row md:items-center md:justify-between">
        <div className="flex flex-col gap-0.5">
          <span className="font-mono text-mono-sm uppercase text-light-on-primary-container">
            GOVERNANCE · EXPLAINABLE SCORING
          </span>
          <h1 className="font-headline text-headline-lg text-light-on-primary">Scoring &amp; thresholds</h1>
          <p className="font-body text-body-md text-light-on-primary-container">
            Every update creates a new immutable version with audit tracking. Invalid configs cannot be published.
          </p>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <span className="rounded-full bg-light-primary-container px-3 py-1 font-mono text-mono-sm text-light-on-primary">
            Active: {activeConfig ? `v${activeConfig.version}` : "None"}
          </span>
          <button
            type="button"
            disabled={recalcBusy || !activeConfig}
            onClick={loadRecalcPreview}
            className="rounded-full bg-warning-container px-4 py-1.5 font-label text-label-sm text-on-warning-container transition-opacity hover:opacity-90 disabled:opacity-60"
          >
            Preview recalculate open tickets
          </button>
        </div>
      </section>

      {(configs.error || meta.error) && (
        <Alert tone="error">{configs.error ?? meta.error}</Alert>
      )}

      {loading ? (
        <InlineLoader label="Loading scoring configuration…" />
      ) : (
        <>
          {/* Validation Banner */}
          {validationErrors.length > 0 && (
            <Alert tone="warning">
              <ul className="list-disc space-y-0.5 pl-4">
                {validationErrors.map((err, i) => (
                  <li key={i}>{err}</li>
                ))}
              </ul>
            </Alert>
          )}

          {/* Main 2-Column Editor */}
          <div className="grid grid-cols-1 items-start gap-gutter-md xl:grid-cols-12">
            {/* Left: Weights + Damage + Normalization + Hotspot Settings (7 cols) */}
            <div className="flex flex-col gap-gutter-md xl:col-span-7">
              {/* Repair Priority Factor Weights */}
              <section className="flex flex-col gap-3 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-light-outline-variant pb-2">
                  <div>
                    <h2 className="font-headline text-title-md text-light-on-surface">Repair priority factor weights</h2>
                    <p className="font-label text-label-sm text-light-on-surface-variant">Must total exactly 100% before publishing.</p>
                  </div>
                  <span
                    className={`rounded-full px-3 py-0.5 font-mono text-mono-sm ${
                      Math.abs(weightTotal - 100) <= 0.1
                        ? "bg-success-container text-on-success-container"
                        : "bg-light-error-container text-light-on-error-container"
                    }`}
                  >
                    Total: {weightTotal}%
                  </span>
                </div>

                <div className="flex flex-col gap-3">
                  {WEIGHTED_KEYS.map((key) => (
                    <div key={key} className="grid grid-cols-1 items-center gap-2 sm:grid-cols-[1fr_160px_84px]">
                      <label htmlFor={`weight-${key}`} className="font-title text-label-lg text-light-on-surface">
                        {FACTOR_LABELS[key]}
                      </label>
                      <input
                        id={`weight-${key}`}
                        type="range"
                        min={0}
                        max={100}
                        step={1}
                        value={weights[key] ?? 0}
                        onChange={(e) => setWeights({ ...weights, [key]: Number(e.target.value) })}
                        className="accent-light-primary"
                      />
                      <input
                        type="number"
                        min={0}
                        max={100}
                        step={0.5}
                        aria-label={`${FACTOR_LABELS[key]} percentage`}
                        value={weights[key] ?? 0}
                        onChange={(e) => setWeights({ ...weights, [key]: Number(e.target.value) })}
                        className={inputClass}
                      />
                    </div>
                  ))}
                </div>
              </section>

              {/* Priority Thresholds & Normalization */}
              <section className="grid grid-cols-1 gap-gutter-md md:grid-cols-2">
                <div className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
                  <h2 className="font-headline text-title-md text-light-on-surface">Priority thresholds</h2>
                  <p className="font-label text-label-sm text-light-on-surface-variant">Critical &gt; High &gt; Medium &gt; 0</p>
                  <div className="flex flex-col gap-2">
                    {(["critical", "high", "medium"] as const).map((tier) => (
                      <div key={tier} className="flex items-center justify-between gap-2">
                        <span className="font-label text-label-sm uppercase text-light-on-surface">{tier} (≥)</span>
                        <input
                          type="number"
                          min={1}
                          max={100}
                          value={thresholds[tier]}
                          onChange={(e) => setThresholds({ ...thresholds, [tier]: Number(e.target.value) })}
                          className="w-24 rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1 font-mono text-mono-sm text-light-on-surface"
                        />
                      </div>
                    ))}
                  </div>
                </div>

                <div className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
                  <h2 className="font-headline text-title-md text-light-on-surface">Score normalization</h2>
                  <p className="font-label text-label-sm text-light-on-surface-variant">Saturation caps (0–1 scale).</p>
                  <div className="flex flex-col gap-2">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-label text-label-sm text-light-on-surface">Reports saturation</span>
                      <input type="number" min={1} max={500} value={saturationReports} onChange={(e) => setSaturationReports(Number(e.target.value))} className="w-24 rounded-full border border-light-outline-variant px-3 py-1 font-mono text-mono-sm" />
                    </div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-label text-label-sm text-light-on-surface">Pending days cap</span>
                      <input type="number" min={1} max={365} value={saturationDays} onChange={(e) => setSaturationDays(Number(e.target.value))} className="w-24 rounded-full border border-light-outline-variant px-3 py-1 font-mono text-mono-sm" />
                    </div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-label text-label-sm text-light-on-surface">Traffic scale max</span>
                      <input type="number" min={1} max={100} value={trafficScaleMax} onChange={(e) => setTrafficScaleMax(Number(e.target.value))} className="w-24 rounded-full border border-light-outline-variant px-3 py-1 font-mono text-mono-sm" />
                    </div>
                  </div>
                </div>
              </section>

              {/* Damage Category & Extent Scoring */}
              <section className="flex flex-col gap-3 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
                <h2 className="font-headline text-title-md text-light-on-surface">Damage category &amp; extent scoring</h2>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
                  {Object.entries(categoryScores).map(([code, val]) => (
                    <div key={code} className="flex flex-col gap-1">
                      <label className="font-mono text-mono-sm text-light-on-surface-variant">{code}</label>
                      <input
                        type="number"
                        min={0}
                        max={100}
                        value={val}
                        onChange={(e) => setCategoryScores({ ...categoryScores, [code]: Number(e.target.value) })}
                        className={inputClass}
                      />
                    </div>
                  ))}
                </div>
                <div className="grid grid-cols-2 gap-2 border-t border-light-outline-variant pt-2.5 sm:grid-cols-4">
                  {Object.entries(extentMultipliers).map(([ext, val]) => (
                    <div key={ext} className="flex flex-col gap-1">
                      <label className="font-label text-label-sm uppercase text-light-on-surface-variant">{ext} ×</label>
                      <input
                        type="number"
                        min={0.1}
                        max={3}
                        step={0.05}
                        value={val}
                        onChange={(e) => setExtentMultipliers({ ...extentMultipliers, [ext]: Number(e.target.value) })}
                        className={inputClass}
                      />
                    </div>
                  ))}
                </div>
              </section>

              {/* Spatial Matching & Hotspot Thresholds */}
              <section className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
                <h2 className="font-headline text-title-md text-light-on-surface">Hotspot, radius &amp; time windows</h2>
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                  {Object.entries(settings).map(([key, val]) => {
                    const info = SETTING_LABELS[key] ?? { label: key, unit: "" };
                    return (
                      <div key={key} className="flex items-center justify-between gap-2 rounded-md bg-light-surface-container-low px-3 py-2">
                        <span className="font-label text-label-sm text-light-on-surface">{info.label}</span>
                        <div className="flex items-center gap-1.5">
                          <input
                            type="number"
                            value={val}
                            onChange={(e) => setSettings({ ...settings, [key]: Number(e.target.value) })}
                            className="w-20 rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-2.5 py-1 font-mono text-mono-sm text-light-on-surface"
                          />
                          <span className="w-10 font-mono text-[11px] text-light-on-surface-variant">{info.unit}</span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </section>
            </div>

            {/* Right: Live Preview + Publish + Version History (5 cols) */}
            <div className="flex flex-col gap-gutter-md xl:col-span-5">
              {/* Live Scoring Preview */}
              <section className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
                <div className="flex items-center justify-between gap-2">
                  <h2 className="font-headline text-title-md text-light-on-surface">Live scoring preview</h2>
                  <button
                    type="button"
                    disabled={previewLoading || validationErrors.length > 0}
                    onClick={runLivePreview}
                    className="rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3.5 py-1 font-label text-label-sm text-light-primary hover:bg-light-surface-container-low disabled:opacity-50"
                  >
                    {previewLoading ? "Scoring…" : "Run preview"}
                  </button>
                </div>
                {!preview ? (
                  <p className="py-3 font-body text-body-md text-light-on-surface-variant">
                    Click <strong>Run preview</strong> to test your draft weights against sample tickets before publishing.
                  </p>
                ) : (
                  <div className="flex flex-col gap-2">
                    {preview.samples.map((sample, idx) => (
                      <div key={idx} className="flex items-center justify-between gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-low p-2.5">
                        <div className="min-w-0">
                          <p className="truncate font-title text-label-lg text-light-on-surface">{sample.label}</p>
                          <p className="font-mono text-[11px] text-light-on-surface-variant">
                            {sample.damage_type} · {sample.unique_reports} rep · {sample.pending_days}d pending
                          </p>
                        </div>
                        <div className="flex shrink-0 items-center gap-2">
                          <span className="font-headline text-title-md tabular-nums text-light-primary">{sample.score}</span>
                          <span className={`rounded-full px-2 py-0.5 font-label text-label-sm uppercase ${priorityPillClasses(sample.priority)}`}>
                            {sample.priority}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </section>

              {/* Publish New Version */}
              <section className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
                <h2 className="font-headline text-title-md text-light-on-surface">Publish new version</h2>
                <input
                  type="text"
                  value={versionName}
                  onChange={(e) => setVersionName(e.target.value)}
                  placeholder="Configuration name"
                  className={inputClass}
                />
                <input
                  type="text"
                  value={versionDesc}
                  onChange={(e) => setVersionDesc(e.target.value)}
                  placeholder="Reason / change summary for audit log"
                  className={inputClass}
                />
                {!confirmPublish ? (
                  <button
                    type="button"
                    disabled={validationErrors.length > 0 || publishing}
                    onClick={() => setConfirmPublish(true)}
                    className="w-full rounded-full bg-light-primary px-4 py-2.5 font-label text-label-lg text-light-on-primary transition-opacity hover:opacity-90 disabled:opacity-50"
                  >
                    Publish as new version
                  </button>
                ) : (
                  <div className="flex flex-col gap-2 rounded-md border border-warning bg-warning-container p-3">
                    <p className="font-label text-label-sm text-on-warning-container">
                      Confirm publishing a new active scoring version? Previous versions remain stored and immutable.
                    </p>
                    <div className="flex justify-end gap-2">
                      <button
                        type="button"
                        onClick={() => setConfirmPublish(false)}
                        className="rounded-full bg-light-surface-container-lowest px-3.5 py-1 font-label text-label-sm text-light-on-surface"
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        disabled={publishing}
                        onClick={publishNewVersion}
                        className="rounded-full bg-light-primary px-4 py-1 font-label text-label-sm text-light-on-primary"
                      >
                        {publishing ? "Publishing…" : "Confirm publish"}
                      </button>
                    </div>
                  </div>
                )}
              </section>

              {/* Recalculation Preview */}
              {recalcPreview && (
                <section className="flex flex-col gap-2.5 rounded-lg border border-warning bg-light-surface-container-lowest p-gutter-md shadow-sm">
                  <div className="flex items-center justify-between gap-2">
                    <h2 className="font-headline text-title-md text-light-on-surface">
                      Recalculation preview (v{recalcPreview.configuration_version})
                    </h2>
                    <span className="rounded-full bg-warning-container px-2 py-0.5 font-mono text-mono-sm text-on-warning-container">
                      {recalcPreview.changed_count} / {recalcPreview.affected_count} changed
                    </span>
                  </div>
                  <p className="font-label text-label-sm text-light-on-surface-variant">
                    Only open tickets are affected. Closed, resolved, and rejected tickets are never modified.
                  </p>
                  <div className="max-h-56 overflow-y-auto rounded-md border border-light-outline-variant">
                    <table className="w-full text-left text-xs">
                      <thead className="bg-light-surface-container-low">
                        <tr>
                          <th className="px-2 py-1.5">Ticket</th>
                          <th className="px-2 py-1.5">Prev</th>
                          <th className="px-2 py-1.5">New</th>
                          <th className="px-2 py-1.5">Δ</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-light-outline-variant">
                        {recalcPreview.tickets.slice(0, 20).map((t) => (
                          <tr key={t.ticket_id}>
                            <td className="px-2 py-1.5 font-mono">{t.ticket_number}</td>
                            <td className="px-2 py-1.5 tabular-nums">{t.previous_score ?? "—"}</td>
                            <td className="px-2 py-1.5 font-semibold tabular-nums">{t.new_score}</td>
                            <td className={`px-2 py-1.5 font-mono tabular-nums ${(t.delta ?? 0) > 0 ? "text-light-error" : (t.delta ?? 0) < 0 ? "text-success" : ""}`}>
                              {t.delta != null ? `${t.delta > 0 ? "+" : ""}${t.delta}` : "—"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="flex justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => setRecalcPreview(null)}
                      className="rounded-full border border-light-outline-variant px-3.5 py-1.5 font-label text-label-sm"
                    >
                      Cancel
                    </button>
                    <button
                      type="button"
                      disabled={recalcBusy}
                      onClick={executeRecalculate}
                      className="rounded-full bg-light-primary px-4 py-1.5 font-label text-label-sm text-light-on-primary"
                    >
                      {recalcBusy ? "Running…" : "Confirm & recalculate"}
                    </button>
                  </div>
                </section>
              )}

              {/* Version History */}
              <section className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
                <h2 className="font-headline text-title-md text-light-on-surface">Version history</h2>
                <div className="flex max-h-64 flex-col gap-2 overflow-y-auto pr-0.5">
                  {(configs.data ?? []).map((cfg) => (
                    <div
                      key={cfg.id}
                      className="flex flex-col gap-1 rounded-md border border-light-outline-variant bg-light-surface-container-low p-2.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-title text-label-lg text-light-on-surface">
                          {cfg.name} v{cfg.version}
                        </span>
                        {cfg.is_active ? (
                          <span className="rounded-full bg-success-container px-2 py-0.5 font-label text-label-sm text-on-success-container">
                            Active
                          </span>
                        ) : (
                          <button
                            type="button"
                            disabled={activatingId === cfg.id}
                            onClick={() => activateOldVersion(cfg)}
                            className="font-label text-label-sm text-light-primary hover:underline"
                          >
                            {activatingId === cfg.id ? "Activating…" : "Activate"}
                          </button>
                        )}
                      </div>
                      <span className="font-mono text-[11px] text-light-on-surface-variant">
                        {formatDateTime(cfg.created_at)}
                      </span>
                      <button
                        type="button"
                        onClick={() => setInspectedVersion(inspectedVersion?.id === cfg.id ? null : cfg)}
                        className="self-start font-label text-[11px] text-light-on-surface-variant underline"
                      >
                        {inspectedVersion?.id === cfg.id ? "Hide details" : "Inspect weights"}
                      </button>
                      {inspectedVersion?.id === cfg.id && (
                        <div className="mt-1 grid grid-cols-2 gap-1 border-t border-light-outline-variant pt-1.5 font-mono text-[11px]">
                          {cfg.factors
                            .filter((f) => WEIGHTED_KEYS.includes(f.factor_key as (typeof WEIGHTED_KEYS)[number]))
                            .map((f) => (
                              <span key={f.id}>
                                {f.factor_key}: {Math.round(Number(f.weight) * 100)}%
                              </span>
                            ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </section>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
