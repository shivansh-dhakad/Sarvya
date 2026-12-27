import { useEffect, useState, type FormEvent } from "react";
import { SlidersIcon } from "../../components/Icons";
import { Alert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { Input } from "../../components/ui/Input";
import { PageHeader } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { useToast } from "../../hooks/useToast";
import { getApiErrorMessage } from "../../services/api";
import { scoringService } from "../../services/admin.service";
import { formatDateTime, labelize } from "../../utils/format";

interface FactorDraft {
  weight: string;
  parameters: string;
}

export function ScoringPage() {
  const { success, error: toastError } = useToast();
  const configs = useApi(() => scoringService.list(), []);
  const meta = useApi(() => scoringService.meta(), []);

  const [drafts, setDrafts] = useState<Record<string, FactorDraft>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [createForm, setCreateForm] = useState({ name: "", description: "", activate: true });
  const [creating, setCreating] = useState(false);

  const activeConfig = configs.data?.find((config) => config.is_active) ?? null;

  useEffect(() => {
    if (!activeConfig) return;
    const next: Record<string, FactorDraft> = {};
    activeConfig.factors.forEach((factor) => {
      next[factor.id] = {
        weight: String(factor.weight),
        parameters: JSON.stringify(factor.parameters ?? {}, null, 2),
      };
    });
    setDrafts(next);
  }, [activeConfig?.id, activeConfig?.updated_at]);

  const saveFactor = async (factorId: string) => {
    const draft = drafts[factorId];
    if (!draft) return;
    const weight = Number(draft.weight);
    if (Number.isNaN(weight) || weight < 0 || weight > 1) {
      toastError("The weight must be a number between 0 and 1.");
      return;
    }
    let parameters: Record<string, unknown>;
    try {
      parameters = JSON.parse(draft.parameters || "{}");
      if (typeof parameters !== "object" || parameters === null || Array.isArray(parameters)) {
        throw new Error("not an object");
      }
    } catch {
      toastError("Parameters must be a valid JSON object.");
      return;
    }
    setBusy(factorId);
    try {
      await scoringService.updateFactor(factorId, { weight, parameters });
      success("Scoring factor saved.");
      configs.reload();
    } catch (err) {
      toastError(getApiErrorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  const activate = async (configId: string) => {
    setBusy(configId);
    try {
      await scoringService.activate(configId);
      success("Scoring configuration activated.");
      configs.reload();
    } catch (err) {
      toastError(getApiErrorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  const createVersion = async (event: FormEvent) => {
    event.preventDefault();
    if (createForm.name.trim().length < 3) {
      toastError("Give the configuration a name with at least 3 characters.");
      return;
    }
    setCreating(true);
    try {
      const created = await scoringService.create({
        name: createForm.name.trim(),
        description: createForm.description.trim() || undefined,
        activate: createForm.activate,
      });
      success(`Configuration ${created.name} v${created.version} created.`);
      setCreateForm({ name: "", description: "", activate: true });
      configs.reload();
    } catch (err) {
      toastError(getApiErrorMessage(err, "Could not create the configuration."));
    } finally {
      setCreating(false);
    }
  };

  const loading = configs.loading || meta.loading;

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Administration"
        title="Scoring model"
        description="Tickets are ranked with explainable, weighted factors. Edit a weight or parameter and new tickets use it immediately."
      />

      {(configs.error || meta.error) && (
        <Alert tone="error">
          {configs.error ?? meta.error}{" "}
          <button type="button" onClick={configs.reload} className="font-semibold underline">
            Try again
          </button>
        </Alert>
      )}

      {loading ? (
        <InlineLoader label="Loading scoring configuration…" />
      ) : (
        <>
          <Alert tone="info">
            Priority score = 100 × (Σ weight × normalised factor value) ÷ (Σ weights). The score maps to priority bands
            (critical ≥ {meta.data?.priority_thresholds.critical ?? 75}, high ≥ {meta.data?.priority_thresholds.high ?? 55},
            medium ≥ {meta.data?.priority_thresholds.medium ?? 35}). Model predictions from Phase 2 will be one input
            among these factors, never the only source of truth.
          </Alert>

          <Card>
            <CardHeader
              title={activeConfig ? `Active model: ${activeConfig.name} v${activeConfig.version}` : "No active configuration"}
              description={activeConfig?.description ?? undefined}
              action={
                activeConfig && (
                  <Badge tone="success">Active since {formatDateTime(activeConfig.effective_from)}</Badge>
                )
              }
            />
            <CardBody className="space-y-5">
              {!activeConfig ? (
                <p className="text-sm text-slate-500">Open this page again or create a configuration below.</p>
              ) : (
                activeConfig.factors.map((factor) => {
                  const draft = drafts[factor.id] ?? { weight: String(factor.weight), parameters: "{}" };
                  const isThresholds = factor.factor_key === "priority_thresholds";
                  return (
                    <div key={factor.id} className="rounded-xl border border-slate-200 p-4">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div>
                          <p className="text-sm font-semibold text-slate-900">{factor.label ?? labelize(factor.factor_key)}</p>
                          <p className="font-mono text-[11px] text-slate-500">{factor.factor_key}</p>
                          {factor.description && <p className="mt-1 max-w-2xl text-sm text-slate-600">{factor.description}</p>}
                        </div>
                        {!isThresholds && (
                          <Badge tone="brand">Weight {factor.weight}</Badge>
                        )}
                      </div>
                      <div className="mt-3 grid gap-4 lg:grid-cols-[160px_1fr_auto] lg:items-start">
                        {!isThresholds ? (
                          <Input
                            label="Weight (0–1)"
                            inputMode="decimal"
                            value={draft.weight}
                            onChange={(event) => setDrafts({ ...drafts, [factor.id]: { ...draft, weight: event.target.value } })}
                          />
                        ) : (
                          <div className="self-end pb-2 text-xs text-slate-500">Weights do not apply to thresholds.</div>
                        )}
                        <div className="space-y-1.5">
                          <label htmlFor={`params-${factor.id}`} className="block text-sm font-medium text-slate-700">
                            Parameters (JSON)
                          </label>
                          <textarea
                            id={`params-${factor.id}`}
                            rows={5}
                            spellCheck={false}
                            value={draft.parameters}
                            onChange={(event) => setDrafts({ ...drafts, [factor.id]: { ...draft, parameters: event.target.value } })}
                            className="block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 font-mono text-xs text-slate-800 shadow-sm focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/25"
                          />
                        </div>
                        <div className="lg:self-end lg:pb-0.5">
                          <Button size="sm" loading={busy === factor.id} onClick={() => saveFactor(factor.id)}>
                            Save factor
                          </Button>
                        </div>
                      </div>
                    </div>
                  );
                })
              )}
            </CardBody>
          </Card>

          <div className="grid gap-5 xl:grid-cols-[1.2fr_0.8fr]">
            <Card>
              <CardHeader title="All configurations" description="Versions are kept for traceability. Activate one to make it current." />
              <CardBody>
                {!configs.data || configs.data.length === 0 ? (
                  <p className="text-sm text-slate-500">No configurations yet.</p>
                ) : (
                  <ul className="divide-y divide-slate-100">
                    {configs.data.map((config) => (
                      <li key={config.id} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-sm font-semibold text-slate-900">
                              {config.name} v{config.version}
                            </span>
                            {config.is_active && <Badge tone="success">Active</Badge>}
                          </div>
                          <p className="mt-0.5 text-xs text-slate-500">
                            Created {formatDateTime(config.created_at)} · {config.factors.length} factors
                          </p>
                        </div>
                        {!config.is_active && (
                          <Button size="sm" variant="secondary" loading={busy === config.id} onClick={() => activate(config.id)}>
                            Activate
                          </Button>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </CardBody>
            </Card>

            <Card>
              <CardHeader title="New version" description="Starts from the default factor set. Adjust its factors after creation." />
              <CardBody>
                <form onSubmit={createVersion} className="space-y-3">
                  <Input
                    label="Configuration name"
                    value={createForm.name}
                    onChange={(event) => setCreateForm({ ...createForm, name: event.target.value })}
                    placeholder="Default severity model"
                    maxLength={100}
                    required
                  />
                  <Input
                    label="Description"
                    value={createForm.description}
                    onChange={(event) => setCreateForm({ ...createForm, description: event.target.value })}
                    placeholder="What changed and why"
                    maxLength={1000}
                  />
                  <label className="flex items-center gap-2 text-sm text-slate-700">
                    <input
                      type="checkbox"
                      className="h-4 w-4 rounded border-slate-300 text-brand-700 focus:ring-brand-500"
                      checked={createForm.activate}
                      onChange={(event) => setCreateForm({ ...createForm, activate: event.target.checked })}
                    />
                    Activate immediately
                  </label>
                  <Button type="submit" fullWidth loading={creating}>
                    <SlidersIcon className="h-4 w-4" />
                    Create version
                  </Button>
                </form>
              </CardBody>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
