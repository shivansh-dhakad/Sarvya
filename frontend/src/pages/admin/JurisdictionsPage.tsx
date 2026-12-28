import { useState, type FormEvent } from "react";
import { MapPinIcon } from "../../components/Icons";
import { Alert } from "../../components/ui/Alert";
import { EmptyState } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { useToast } from "../../hooks/useToast";
import { getApiErrorMessage } from "../../services/api";
import { roadSegmentsService } from "../../services/admin.service";
import { jurisdictionsService, type JurisdictionInput } from "../../services/jurisdictions.service";
import { formatCoords, formatDate } from "../../utils/format";
import type { Jurisdiction } from "../../types";

interface FormState {
  name: string;
  code: string;
  description: string;
  center_latitude: string;
  center_longitude: string;
  boundary: string;
  is_active: boolean;
}

const emptyForm: FormState = {
  name: "",
  code: "",
  description: "",
  center_latitude: "",
  center_longitude: "",
  boundary: "",
  is_active: true,
};

const pillInput =
  "w-full rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3.5 py-1.5 font-body text-body-md text-light-on-surface placeholder:text-light-outline focus:border-light-primary focus:outline-none focus:ring-2 focus:ring-light-primary/20";

export function JurisdictionsPage() {
  const { success, error: toastError } = useToast();
  const { data, loading, error, reload } = useApi(() => jurisdictionsService.list(true), []);

  const [showCreate, setShowCreate] = useState(false);
  const [createForm, setCreateForm] = useState<FormState>(emptyForm);
  const [createError, setCreateError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const [editing, setEditing] = useState<Jurisdiction | null>(null);
  const [editForm, setEditForm] = useState<FormState>(emptyForm);
  const [editError, setEditError] = useState<string | null>(null);

  const [selectedWard, setSelectedWard] = useState<Jurisdiction | null>(null);
  const segments = useApi(
    () => (selectedWard ? roadSegmentsService.list(selectedWard.id, true) : Promise.resolve([])),
    [selectedWard?.id],
  );
  const [segForm, setSegForm] = useState({
    name: "",
    road_code: "",
    road_class: "collector",
    traffic_exposure: "3",
    near_school_hospital: false,
  });
  const [segSaving, setSegSaving] = useState(false);

  const buildPayload = (form: FormState): { input?: JurisdictionInput; error?: string } => {
    if (form.name.trim().length < 2) return { error: "Enter a name of at least 2 characters." };
    if (!/^[A-Za-z0-9_-]{2,30}$/.test(form.code.trim())) return { error: "The code must be 2 to 30 letters, digits, - or _." };
    if ((form.center_latitude === "") !== (form.center_longitude === "")) {
      return { error: "Enter both center coordinates, or leave both empty." };
    }
    let parsedBoundary: unknown = undefined;
    if (form.boundary.trim()) {
      try {
        parsedBoundary = JSON.parse(form.boundary);
      } catch {
        return { error: "Boundary must be valid GeoJSON Polygon JSON." };
      }
    }
    return {
      input: {
        name: form.name.trim(),
        code: form.code.trim().toUpperCase(),
        description: form.description.trim() || undefined,
        center_latitude: form.center_latitude === "" ? null : Number(form.center_latitude),
        center_longitude: form.center_longitude === "" ? null : Number(form.center_longitude),
        boundary: parsedBoundary,
        is_active: form.is_active,
      },
    };
  };

  const create = async (event: FormEvent) => {
    event.preventDefault();
    const { input, error: err } = buildPayload(createForm);
    if (err || !input) return setCreateError(err ?? "Invalid input.");
    setCreateError(null);
    setSaving(true);
    try {
      await jurisdictionsService.create(input);
      success("Jurisdiction created.");
      setCreateForm(emptyForm);
      setShowCreate(false);
      reload();
    } catch (e) {
      setCreateError(getApiErrorMessage(e, "Could not create the jurisdiction."));
    } finally {
      setSaving(false);
    }
  };

  const startEdit = (jurisdiction: Jurisdiction) => {
    setEditError(null);
    setEditing(jurisdiction);
    setEditForm({
      name: jurisdiction.name,
      code: jurisdiction.code,
      description: jurisdiction.description ?? "",
      center_latitude: jurisdiction.center ? String(jurisdiction.center.latitude) : "",
      center_longitude: jurisdiction.center ? String(jurisdiction.center.longitude) : "",
      boundary: jurisdiction.boundary ? JSON.stringify(jurisdiction.boundary, null, 2) : "",
      is_active: jurisdiction.is_active,
    });
  };

  const saveEdit = async (event: FormEvent) => {
    event.preventDefault();
    if (!editing) return;
    const { input, error: err } = buildPayload(editForm);
    if (err || !input) return setEditError(err ?? "Invalid input.");
    setEditError(null);
    setSaving(true);
    try {
      await jurisdictionsService.update(editing.id, input);
      success("Jurisdiction updated.");
      setEditing(null);
      reload();
    } catch (e) {
      setEditError(getApiErrorMessage(e, "Could not update the jurisdiction."));
    } finally {
      setSaving(false);
    }
  };

  const remove = async (jurisdiction: Jurisdiction) => {
    if (!window.confirm(`Remove ${jurisdiction.name}? Only works when no tickets or users reference it.`)) return;
    try {
      await jurisdictionsService.remove(jurisdiction.id);
      success("Jurisdiction removed.");
      if (editing?.id === jurisdiction.id) setEditing(null);
      if (selectedWard?.id === jurisdiction.id) setSelectedWard(null);
      reload();
    } catch (e) {
      toastError(getApiErrorMessage(e));
    }
  };

  const addRoadSegment = async (event: FormEvent) => {
    event.preventDefault();
    if (!selectedWard) return;
    if (segForm.name.trim().length < 2) {
      toastError("Enter a road segment name.");
      return;
    }
    setSegSaving(true);
    try {
      await roadSegmentsService.create({
        name: segForm.name.trim(),
        road_code: segForm.road_code.trim() || undefined,
        road_class: segForm.road_class,
        jurisdiction_id: selectedWard.id,
        traffic_exposure: Number(segForm.traffic_exposure),
        near_school_hospital: segForm.near_school_hospital,
      });
      success("Road segment added.");
      setSegForm({ name: "", road_code: "", road_class: "collector", traffic_exposure: "3", near_school_hospital: false });
      segments.reload();
    } catch (e) {
      toastError(getApiErrorMessage(e));
    } finally {
      setSegSaving(false);
    }
  };

  const renderForm = (
    form: FormState,
    setForm: (next: FormState) => void,
    onSubmit: (event: FormEvent) => void,
    submitLabel: string,
    onCancel: () => void,
  ) => (
    <form onSubmit={onSubmit} className="space-y-3" noValidate>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <input className={pillInput} placeholder="Name (e.g. Central Zone) *" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
        <input className={pillInput} placeholder="Code (e.g. CENTRAL) *" value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} required />
        <input className={pillInput} placeholder="Center latitude" value={form.center_latitude} onChange={(e) => setForm({ ...form, center_latitude: e.target.value })} />
        <input className={pillInput} placeholder="Center longitude" value={form.center_longitude} onChange={(e) => setForm({ ...form, center_longitude: e.target.value })} />
      </div>
      <input className={pillInput} placeholder="Description (optional)" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
      <textarea
        rows={3}
        value={form.boundary}
        onChange={(e) => setForm({ ...form, boundary: e.target.value })}
        placeholder='Optional GeoJSON Polygon boundary, e.g. {"type":"Polygon","coordinates":[...]}'
        className="w-full rounded-md border border-light-outline-variant bg-light-surface-container-low px-3 py-2 font-mono text-xs"
      />
      <div className="flex flex-wrap items-center justify-between gap-2">
        <label className="inline-flex items-center gap-2 font-label text-label-sm text-light-on-surface">
          <input type="checkbox" checked={form.is_active} onChange={(e) => setForm({ ...form, is_active: e.target.checked })} className="rounded border-light-outline text-light-primary" />
          Active (available to citizens and authorities)
        </label>
        <div className="flex gap-2">
          <button type="button" onClick={onCancel} className="rounded-full border border-light-outline-variant px-4 py-1.5 font-label text-label-sm">
            Cancel
          </button>
          <button type="submit" disabled={saving} className="rounded-full bg-light-primary px-5 py-1.5 font-label text-label-sm text-light-on-primary">
            {saving ? "Saving…" : submitLabel}
          </button>
        </div>
      </div>
    </form>
  );

  return (
    <div className="flex flex-col gap-gutter-md">
      {/* Dark-Teal Header Strip */}
      <section className="flex flex-col gap-gutter-sm rounded-lg bg-light-primary p-gutter-md text-light-on-primary shadow-sm md:flex-row md:items-center md:justify-between">
        <div className="flex flex-col gap-0.5">
          <span className="font-mono text-mono-sm uppercase text-light-on-primary-container">
            GEOGRAPHY · WARDS &amp; ZONES
          </span>
          <h1 className="font-headline text-headline-lg text-light-on-primary">Jurisdictions &amp; roads</h1>
          <p className="font-body text-body-md text-light-on-primary-container">
            Manage municipal zones, geographic boundaries, and associated road segments.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setShowCreate((v) => !v)}
          className="shrink-0 self-start rounded-full bg-warning-container px-4 py-1.5 font-label text-label-sm text-on-warning-container md:self-center"
        >
          {showCreate ? "Close form" : "+ Add jurisdiction"}
        </button>
      </section>

      {showCreate && (
        <section className="rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
          <h2 className="mb-3 font-headline text-title-md text-light-on-surface">New jurisdiction</h2>
          {createError && <Alert tone="error">{createError}</Alert>}
          {renderForm(createForm, setCreateForm, create, "Create jurisdiction", () => setShowCreate(false))}
        </section>
      )}

      {editing && (
        <section className="rounded-lg border border-light-primary bg-light-surface-container-lowest p-gutter-md shadow-sm">
          <h2 className="mb-3 font-headline text-title-md text-light-on-surface">Edit {editing.name}</h2>
          {editError && <Alert tone="error">{editError}</Alert>}
          {renderForm(editForm, setEditForm, saveEdit, "Save changes", () => setEditing(null))}
        </section>
      )}

      {error && <Alert tone="error">{error}</Alert>}

      <div className="grid grid-cols-1 items-start gap-gutter-md xl:grid-cols-12">
        <section className={`overflow-hidden rounded-lg border border-light-outline-variant bg-light-surface-container-lowest shadow-sm ${selectedWard ? "xl:col-span-7" : "xl:col-span-12"}`}>
          {loading ? (
            <div className="p-6"><InlineLoader label="Loading jurisdictions…" /></div>
          ) : !data || data.length === 0 ? (
            <div className="p-6">
              <EmptyState icon={<MapPinIcon className="h-5 w-5" />} title="No jurisdictions yet" description="Create the first ward to begin." />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left">
                <thead>
                  <tr className="border-b border-light-outline-variant bg-light-surface-container-low">
                    <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">Name</th>
                    <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">Code</th>
                    <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">Center</th>
                    <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">Status</th>
                    <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">Created</th>
                    <th className="px-3 py-2.5 text-right font-label text-label-sm uppercase text-light-on-surface-variant">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-light-outline-variant">
                  {data.map((j) => (
                    <tr key={j.id} className={selectedWard?.id === j.id ? "bg-light-surface-container-low" : "hover:bg-light-surface-container-low"}>
                      <td className="px-3 py-2.5">
                        <p className="font-title text-label-lg text-light-on-surface">{j.name}</p>
                        {j.description && <p className="max-w-xs truncate font-label text-[11px] text-light-on-surface-variant">{j.description}</p>}
                      </td>
                      <td className="px-3 py-2.5 font-mono text-mono-sm text-light-primary">{j.code}</td>
                      <td className="whitespace-nowrap px-3 py-2.5 font-mono text-[11px] text-light-on-surface-variant">
                        {j.center ? formatCoords(j.center) : "—"}
                      </td>
                      <td className="px-3 py-2.5">
                        <span className={`rounded-full px-2 py-0.5 font-label text-label-sm ${j.is_active ? "bg-success-container text-on-success-container" : "bg-light-surface-container text-light-on-surface-variant"}`}>
                          {j.is_active ? "Active" : "Inactive"}
                        </span>
                      </td>
                      <td className="whitespace-nowrap px-3 py-2.5 font-mono text-[11px] text-light-on-surface-variant">
                        {formatDate(j.created_at)}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2.5 text-right">
                        <div className="inline-flex gap-1.5">
                          <button type="button" onClick={() => setSelectedWard(j)} className="rounded-full border border-light-outline-variant px-2.5 py-1 font-label text-label-sm hover:bg-light-surface-container">
                            Roads
                          </button>
                          <button type="button" onClick={() => startEdit(j)} className="rounded-full bg-light-secondary-container px-2.5 py-1 font-label text-label-sm text-light-on-secondary-container">
                            Edit
                          </button>
                          <button type="button" onClick={() => remove(j)} className="rounded-full px-2.5 py-1 font-label text-label-sm text-light-error hover:bg-light-error-container">
                            Remove
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {selectedWard && (
          <aside className="flex flex-col gap-3 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm xl:col-span-5">
            <div className="flex items-start justify-between gap-2 border-b border-light-outline-variant pb-2">
              <div>
                <h2 className="font-headline text-title-md text-light-on-surface">Roads · {selectedWard.name}</h2>
                <p className="font-label text-label-sm text-light-on-surface-variant">Associated road segments &amp; traffic class.</p>
              </div>
              <button type="button" onClick={() => setSelectedWard(null)} className="font-label text-label-sm text-light-primary hover:underline">
                Close
              </button>
            </div>

            <form onSubmit={addRoadSegment} className="flex flex-col gap-2 rounded-md bg-light-surface-container-low p-3">
              <div className="grid grid-cols-2 gap-2">
                <input className={pillInput} placeholder="Road name *" value={segForm.name} onChange={(e) => setSegForm({ ...segForm, name: e.target.value })} required />
                <input className={pillInput} placeholder="Code (optional)" value={segForm.road_code} onChange={(e) => setSegForm({ ...segForm, road_code: e.target.value })} />
                <select className={pillInput} value={segForm.road_class} onChange={(e) => setSegForm({ ...segForm, road_class: e.target.value })}>
                  <option value="arterial">Arterial</option>
                  <option value="collector">Collector</option>
                  <option value="local">Local</option>
                </select>
                <input className={pillInput} type="number" min={1} max={5} placeholder="Traffic (1-5)" value={segForm.traffic_exposure} onChange={(e) => setSegForm({ ...segForm, traffic_exposure: e.target.value })} />
              </div>
              <div className="flex items-center justify-between gap-2">
                <label className="inline-flex items-center gap-1.5 font-label text-label-sm text-light-on-surface">
                  <input type="checkbox" checked={segForm.near_school_hospital} onChange={(e) => setSegForm({ ...segForm, near_school_hospital: e.target.checked })} className="rounded border-light-outline text-light-primary" />
                  Near school / hospital
                </label>
                <button type="submit" disabled={segSaving} className="rounded-full bg-light-primary px-3.5 py-1 font-label text-label-sm text-light-on-primary">
                  {segSaving ? "Adding…" : "Add road"}
                </button>
              </div>
            </form>

            {segments.loading ? (
              <InlineLoader />
            ) : !segments.data || segments.data.length === 0 ? (
              <p className="py-3 text-center font-body text-body-md text-light-on-surface-variant">No road segments linked yet.</p>
            ) : (
              <div className="flex max-h-64 flex-col gap-1.5 overflow-y-auto">
                {segments.data.map((seg) => (
                  <div key={seg.id} className="flex items-center justify-between gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-low px-2.5 py-2">
                    <div className="min-w-0">
                      <p className="truncate font-title text-label-lg text-light-on-surface">{seg.name}</p>
                      <p className="font-mono text-[11px] text-light-on-surface-variant">
                        {seg.road_class ?? "—"} · Traffic {seg.traffic_exposure ?? "—"}
                        {seg.near_school_hospital ? " · Critical locality" : ""}
                      </p>
                    </div>
                    {seg.road_code && (
                      <span className="shrink-0 rounded bg-light-surface-container px-2 py-0.5 font-mono text-[11px]">
                        {seg.road_code}
                      </span>
                    )}
                  </div>
                ))}
              </div>
            )}
          </aside>
        )}
      </div>
    </div>
  );
}
