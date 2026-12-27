import { useState, type FormEvent } from "react";
import { MapPinIcon, PlusIcon } from "../../components/Icons";
import { Alert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { Input } from "../../components/ui/Input";
import { EmptyState, PageHeader } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { TBody, TD, TH, THead, TR, Table } from "../../components/ui/Table";
import { useApi } from "../../hooks/useApi";
import { useToast } from "../../hooks/useToast";
import { getApiErrorMessage } from "../../services/api";
import { jurisdictionsService, type JurisdictionInput } from "../../services/jurisdictions.service";
import { formatDate, formatCoords } from "../../utils/format";
import type { Jurisdiction } from "../../types";

interface FormState {
  name: string;
  code: string;
  description: string;
  center_latitude: string;
  center_longitude: string;
  is_active: boolean;
}

const emptyForm: FormState = {
  name: "",
  code: "",
  description: "",
  center_latitude: "",
  center_longitude: "",
  is_active: true,
};

function toInput(form: FormState): JurisdictionInput {
  return {
    name: form.name.trim(),
    code: form.code.trim().toUpperCase(),
    description: form.description.trim() || undefined,
    center_latitude: form.center_latitude === "" ? null : Number(form.center_latitude),
    center_longitude: form.center_longitude === "" ? null : Number(form.center_longitude),
    is_active: form.is_active,
  };
}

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

  const validate = (form: FormState): string | null => {
    if (form.name.trim().length < 2) return "Enter a name of at least 2 characters.";
    if (!/^[A-Za-z0-9_-]{2,30}$/.test(form.code.trim())) return "The code must be 2 to 30 letters, digits, - or _.";
    if ((form.center_latitude === "") !== (form.center_longitude === "")) {
      return "Enter both center coordinates, or leave both empty.";
    }
    if (form.center_latitude !== "") {
      const lat = Number(form.center_latitude);
      const lng = Number(form.center_longitude);
      if (Number.isNaN(lat) || lat < -90 || lat > 90) return "Latitude must be between -90 and 90.";
      if (Number.isNaN(lng) || lng < -180 || lng > 180) return "Longitude must be between -180 and 180.";
    }
    return null;
  };

  const create = async (event: FormEvent) => {
    event.preventDefault();
    const problem = validate(createForm);
    if (problem) {
      setCreateError(problem);
      return;
    }
    setCreateError(null);
    setSaving(true);
    try {
      await jurisdictionsService.create(toInput(createForm));
      success("Jurisdiction created.");
      setCreateForm(emptyForm);
      setShowCreate(false);
      reload();
    } catch (err) {
      setCreateError(getApiErrorMessage(err, "Could not create the jurisdiction."));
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
      is_active: jurisdiction.is_active,
    });
  };

  const saveEdit = async (event: FormEvent) => {
    event.preventDefault();
    if (!editing) return;
    const problem = validate(editForm);
    if (problem) {
      setEditError(problem);
      return;
    }
    setEditError(null);
    setSaving(true);
    try {
      await jurisdictionsService.update(editing.id, toInput(editForm));
      success("Jurisdiction updated.");
      setEditing(null);
      reload();
    } catch (err) {
      setEditError(getApiErrorMessage(err, "Could not update the jurisdiction."));
    } finally {
      setSaving(false);
    }
  };

  const remove = async (jurisdiction: Jurisdiction) => {
    if (!window.confirm(`Remove ${jurisdiction.name}? This only works when no tickets or users reference it.`)) return;
    try {
      await jurisdictionsService.remove(jurisdiction.id);
      success("Jurisdiction removed.");
      if (editing?.id === jurisdiction.id) setEditing(null);
      reload();
    } catch (err) {
      toastError(getApiErrorMessage(err));
    }
  };

  const renderForm = (
    form: FormState,
    setForm: (next: FormState) => void,
    onSubmit: (event: FormEvent) => void,
    submitLabel: string,
    onCancel: () => void,
  ) => (
    <form onSubmit={onSubmit} className="space-y-4" noValidate>
      <div className="grid gap-4 sm:grid-cols-2">
        <Input label="Name" value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} placeholder="Example: Central Zone" required />
        <Input label="Code" value={form.code} onChange={(event) => setForm({ ...form, code: event.target.value })} placeholder="Example: CENTRAL" required />
        <Input label="Center latitude" inputMode="decimal" value={form.center_latitude} onChange={(event) => setForm({ ...form, center_latitude: event.target.value })} placeholder="Optional" />
        <Input label="Center longitude" inputMode="decimal" value={form.center_longitude} onChange={(event) => setForm({ ...form, center_longitude: event.target.value })} placeholder="Optional" />
      </div>
      <Input label="Description" value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} maxLength={1000} placeholder="Optional" />
      <label className="flex items-center gap-2 text-sm text-slate-700">
        <input
          type="checkbox"
          className="h-4 w-4 rounded border-slate-300 text-brand-700 focus:ring-brand-500"
          checked={form.is_active}
          onChange={(event) => setForm({ ...form, is_active: event.target.checked })}
        />
        Active (citizens can select this area)
      </label>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" loading={saving}>
          {submitLabel}
        </Button>
        <Button type="button" variant="secondary" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Administration"
        title="Jurisdictions"
        description="Areas that group road segments, authority users, reports and tickets."
        actions={
          <Button variant={showCreate ? "secondary" : "primary"} onClick={() => setShowCreate((value) => !value)}>
            <PlusIcon className="h-4 w-4" />
            {showCreate ? "Close form" : "Add jurisdiction"}
          </Button>
        }
      />

      {showCreate && (
        <Card>
          <CardHeader title="New jurisdiction" />
          <CardBody className="space-y-3">
            {createError && <Alert tone="error">{createError}</Alert>}
            {renderForm(createForm, setCreateForm, create, "Create jurisdiction", () => setShowCreate(false))}
          </CardBody>
        </Card>
      )}

      {editing && (
        <Card>
          <CardHeader title={`Edit ${editing.name}`} />
          <CardBody className="space-y-3">
            {editError && <Alert tone="error">{editError}</Alert>}
            {renderForm(editForm, setEditForm, saveEdit, "Save changes", () => setEditing(null))}
          </CardBody>
        </Card>
      )}

      {error && (
        <Alert tone="error">
          {error}{" "}
          <button type="button" onClick={reload} className="font-semibold underline">
            Try again
          </button>
        </Alert>
      )}

      {loading ? (
        <InlineLoader label="Loading jurisdictions…" />
      ) : !data || data.length === 0 ? (
        <EmptyState
          icon={<MapPinIcon className="h-5 w-5" />}
          title="No jurisdictions yet"
          description="Create the first area so citizens can submit reports and authorities can be assigned."
        />
      ) : (
        <Table>
          <THead>
            <TR>
              <TH>Name</TH>
              <TH>Code</TH>
              <TH>Center</TH>
              <TH>Status</TH>
              <TH>Created</TH>
              <TH className="text-right">Actions</TH>
            </TR>
          </THead>
          <TBody>
            {data.map((jurisdiction) => (
              <TR key={jurisdiction.id}>
                <TD>
                  <p className="font-medium text-slate-900">{jurisdiction.name}</p>
                  {jurisdiction.description && <p className="max-w-xs truncate text-xs text-slate-500">{jurisdiction.description}</p>}
                </TD>
                <TD className="font-mono text-xs">{jurisdiction.code}</TD>
                <TD className="whitespace-nowrap text-xs text-slate-500">{jurisdiction.center ? formatCoords(jurisdiction.center) : "—"}</TD>
                <TD>
                  <Badge tone={jurisdiction.is_active ? "success" : "neutral"}>{jurisdiction.is_active ? "Active" : "Inactive"}</Badge>
                </TD>
                <TD className="whitespace-nowrap text-xs text-slate-500">{formatDate(jurisdiction.created_at)}</TD>
                <TD>
                  <div className="flex justify-end gap-2">
                    <Button size="sm" variant="secondary" onClick={() => startEdit(jurisdiction)}>
                      Edit
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => remove(jurisdiction)}>
                      Remove
                    </Button>
                  </div>
                </TD>
              </TR>
            ))}
          </TBody>
        </Table>
      )}
    </div>
  );
}
