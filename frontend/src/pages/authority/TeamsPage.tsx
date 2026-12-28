import { useEffect, useMemo, useState, type FormEvent } from "react";
import { UsersIcon } from "../../components/Icons";
import { Alert } from "../../components/ui/Alert";
import { EmptyState } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { useAuth } from "../../hooks/useAuth";
import { useToast } from "../../hooks/useToast";
import { getApiErrorMessage } from "../../services/api";
import { teamsService, usersService } from "../../services/admin.service";
import { formatDate } from "../../utils/format";
import type { RepairTeam, UserSummary } from "../../types";

interface TeamFormState {
  name: string;
  leadUserId: string;
  contactName: string;
  contactPhone: string;
  contactEmail: string;
  specializations: string;
  isActive: boolean;
}

const EMPTY_FORM: TeamFormState = {
  name: "",
  leadUserId: "",
  contactName: "",
  contactPhone: "",
  contactEmail: "",
  specializations: "",
  isActive: true,
};

function toForm(team: RepairTeam): TeamFormState {
  return {
    name: team.name,
    leadUserId: team.lead_user_id ?? "",
    contactName: team.contact_name ?? "",
    contactPhone: team.contact_phone ?? "",
    contactEmail: team.contact_email ?? "",
    specializations: (team.specializations ?? []).join(", "),
    isActive: team.is_active,
  };
}

function parseSpecializations(value: string): string[] {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

const inputPillClass =
  "w-full rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3.5 py-1.5 font-body text-body-md text-light-on-surface placeholder:text-light-outline focus:border-light-primary focus:outline-none focus:ring-2 focus:ring-light-primary/20";

export function TeamsPage() {
  const { user } = useAuth();
  const { success, error: toastError } = useToast();
  const [showInactive, setShowInactive] = useState(false);
  const [leads, setLeads] = useState<UserSummary[]>([]);
  const [createForm, setCreateForm] = useState<TeamFormState>(EMPTY_FORM);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editForm, setEditForm] = useState<TeamFormState>(EMPTY_FORM);
  const [busy, setBusy] = useState<string | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);

  const teams = useApi(() => teamsService.list({ include_inactive: showInactive }), [showInactive, refreshTick]);

  useEffect(() => {
    usersService
      .assignable()
      .then((list) => {
        setLeads(list);
        if (list.length > 0) {
          setCreateForm((prev) => (prev.leadUserId ? prev : { ...prev, leadUserId: list[0].id }));
        }
      })
      .catch(() => setLeads([]));
    const onRealtime = () => setRefreshTick((value) => value + 1);
    window.addEventListener("authority:realtime", onRealtime);
    return () => window.removeEventListener("authority:realtime", onRealtime);
  }, []);

  const items = teams.data ?? [];
  const activeCount = useMemo(() => items.filter((team) => team.is_active).length, [items]);
  const capacityPct = items.length > 0 ? Math.round((activeCount / items.length) * 100) : 0;

  const createTeam = async (event: FormEvent) => {
    event.preventDefault();
    if (createForm.name.trim().length < 2) {
      toastError("Enter a team name.");
      return;
    }
    if (!createForm.leadUserId) {
      toastError("Select a team lead.");
      return;
    }
    if (createForm.contactEmail.trim() && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(createForm.contactEmail.trim())) {
      toastError("Enter a valid contact email or leave it empty.");
      return;
    }
    setBusy("create");
    try {
      await teamsService.create({
        name: createForm.name.trim(),
        lead_user_id: createForm.leadUserId,
        contact_name: createForm.contactName.trim() || undefined,
        contact_phone: createForm.contactPhone.trim() || undefined,
        contact_email: createForm.contactEmail.trim() || undefined,
        specializations: parseSpecializations(createForm.specializations),
      });
      success("Repair team created in your ward.");
      setCreateForm({ ...EMPTY_FORM, leadUserId: leads[0]?.id ?? "" });
      setRefreshTick((value) => value + 1);
    } catch (err) {
      toastError(getApiErrorMessage(err, "Could not create the repair team."));
    } finally {
      setBusy(null);
    }
  };

  const startEdit = (team: RepairTeam) => {
    setEditingId(team.id);
    setEditForm(toForm(team));
  };

  const saveEdit = async (event: FormEvent, team: RepairTeam) => {
    event.preventDefault();
    if (editForm.name.trim().length < 2) {
      toastError("Enter a team name.");
      return;
    }
    if (editForm.contactEmail.trim() && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(editForm.contactEmail.trim())) {
      toastError("Enter a valid contact email or leave it empty.");
      return;
    }
    setBusy(`edit-${team.id}`);
    try {
      await teamsService.update(team.id, {
        name: editForm.name.trim(),
        lead_user_id: editForm.leadUserId || undefined,
        contact_name: editForm.contactName.trim() || null,
        contact_phone: editForm.contactPhone.trim() || null,
        contact_email: editForm.contactEmail.trim() || null,
        specializations: parseSpecializations(editForm.specializations),
        is_active: editForm.isActive,
      });
      success(`${editForm.name.trim()} updated.`);
      setEditingId(null);
      setRefreshTick((value) => value + 1);
    } catch (err) {
      toastError(getApiErrorMessage(err, "Could not update the repair team."));
    } finally {
      setBusy(null);
    }
  };

  const toggleActive = async (team: RepairTeam) => {
    setBusy(`toggle-${team.id}`);
    try {
      await teamsService.update(team.id, { is_active: !team.is_active });
      success(team.is_active ? `${team.name} is now inactive.` : `${team.name} is active again.`);
      setRefreshTick((value) => value + 1);
    } catch (err) {
      toastError(getApiErrorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  const wardLabel = user?.jurisdiction ? user.jurisdiction.name.toUpperCase() : "ALL WARDS";

  return (
    <div className="flex flex-col gap-gutter-md">
      {/* Dark-Teal Header Strip */}
      <section className="flex flex-col gap-gutter-sm rounded-lg bg-light-primary p-gutter-md text-light-on-primary shadow-sm md:flex-row md:items-center md:justify-between">
        <div className="flex flex-col gap-0.5">
          <span className="font-mono text-mono-sm uppercase text-light-on-primary-container">
            MAINTENANCE · {wardLabel}
          </span>
          <h1 className="font-headline text-headline-lg text-light-on-primary">Repair teams</h1>
          <p className="font-body text-body-md text-light-on-primary-container">
            Create ward repair crews and assign them to priority tickets with full audit tracking.
          </p>
        </div>
        <span className="self-start rounded-full bg-light-primary-container px-3 py-1 font-mono text-mono-sm text-light-on-primary md:self-center">
          {items.length} crew{items.length === 1 ? "" : "s"} · {activeCount} active
        </span>
      </section>

      {teams.error && (
        <Alert tone="error">
          {teams.error}{" "}
          <button type="button" onClick={teams.reload} className="font-semibold underline">
            Try again
          </button>
        </Alert>
      )}

      {/* Responsive Split: Team Roster (5 cols) + Create Repair Team Form (7 cols) */}
      <section className="grid grid-cols-1 items-start gap-gutter-md lg:grid-cols-12">
        {/* Left: Team Directory & Assignment Rules (5 cols) */}
        <div className="flex flex-col gap-gutter-md lg:col-span-5">
          <div className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-headline text-title-md text-light-on-surface">Ward roster</h2>
              <span className="font-mono text-mono-sm text-light-primary">{capacityPct}% active</span>
            </div>

            <label className="inline-flex cursor-pointer items-center gap-2 font-label text-label-sm text-light-on-surface-variant">
              <input
                type="checkbox"
                checked={showInactive}
                onChange={(event) => setShowInactive(event.target.checked)}
                className="rounded border-light-outline text-light-primary focus:ring-light-primary"
              />
              Show inactive teams
            </label>

            {teams.loading && !teams.data ? (
              <InlineLoader label="Loading repair teams…" />
            ) : items.length === 0 ? (
              <EmptyState
                icon={<UsersIcon className="h-5 w-5" />}
                title="No repair teams yet"
                description="Use the form on the right to create your first ward repair crew."
              />
            ) : (
              <div className="flex flex-col gap-2">
                {items.map((team) => {
                  const editing = editingId === team.id;
                  return (
                    <div
                      key={team.id}
                      className="flex flex-col gap-2 rounded-md border border-light-outline-variant bg-light-surface-container-low p-2.5"
                    >
                      {editing ? (
                        <form onSubmit={(event) => saveEdit(event, team)} className="flex flex-col gap-2" noValidate>
                          <input
                            type="text"
                            value={editForm.name}
                            onChange={(e) => setEditForm({ ...editForm, name: e.target.value })}
                            placeholder="Team name"
                            className={inputPillClass}
                            required
                          />
                          <select
                            value={editForm.leadUserId}
                            onChange={(e) => setEditForm({ ...editForm, leadUserId: e.target.value })}
                            className={inputPillClass}
                          >
                            <option value="">Select team lead</option>
                            {leads.map((lead) => (
                              <option key={lead.id} value={lead.id}>{lead.full_name}</option>
                            ))}
                          </select>
                          <div className="grid grid-cols-2 gap-2">
                            <input
                              type="text"
                              value={editForm.contactName}
                              onChange={(e) => setEditForm({ ...editForm, contactName: e.target.value })}
                              placeholder="Contact person"
                              className={inputPillClass}
                            />
                            <input
                              type="text"
                              value={editForm.contactPhone}
                              onChange={(e) => setEditForm({ ...editForm, contactPhone: e.target.value })}
                              placeholder="Phone"
                              className={inputPillClass}
                            />
                          </div>
                          <input
                            type="text"
                            value={editForm.specializations}
                            onChange={(e) => setEditForm({ ...editForm, specializations: e.target.value })}
                            placeholder="Work types (comma separated)"
                            className={inputPillClass}
                          />
                          <label className="inline-flex items-center gap-2 font-label text-label-sm text-light-on-surface">
                            <input
                              type="checkbox"
                              checked={editForm.isActive}
                              onChange={(e) => setEditForm({ ...editForm, isActive: e.target.checked })}
                              className="rounded border-light-outline text-light-primary"
                            />
                            Active
                          </label>
                          <div className="flex items-center justify-end gap-2">
                            <button
                              type="button"
                              onClick={() => setEditingId(null)}
                              className="rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1 font-label text-label-sm text-light-on-surface"
                            >
                              Cancel
                            </button>
                            <button
                              type="submit"
                              disabled={busy === `edit-${team.id}`}
                              className="rounded-full bg-light-primary px-3.5 py-1 font-label text-label-sm text-light-on-primary disabled:opacity-60"
                            >
                              {busy === `edit-${team.id}` ? "Saving…" : "Save"}
                            </button>
                          </div>
                        </form>
                      ) : (
                        <>
                          <div className="flex items-start justify-between gap-2">
                            <div className="flex min-w-0 flex-col">
                              <span className="truncate font-title text-label-lg text-light-on-surface">{team.name}</span>
                              <span className="truncate font-label text-label-sm text-light-on-surface-variant">
                                {team.lead_user?.full_name ?? "No lead"}
                                {team.specializations?.length ? ` · ${team.specializations.slice(0, 2).join(", ")}` : ""}
                              </span>
                            </div>
                            <span
                              className={`shrink-0 rounded-full px-2 py-0.5 font-label text-label-sm ${
                                team.is_active
                                  ? "bg-success-container text-on-success-container"
                                  : "bg-light-surface-container text-light-on-surface-variant"
                              }`}
                            >
                              {team.is_active ? "Active" : "Inactive"}
                            </span>
                          </div>
                          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-light-outline-variant/60 pt-1.5">
                            <span className="font-mono text-[11px] text-light-on-surface-variant">
                              {team.contact_phone || `Added ${formatDate(team.created_at)}`}
                            </span>
                            <div className="flex items-center gap-2">
                              <button
                                type="button"
                                onClick={() => startEdit(team)}
                                className="font-label text-label-sm text-light-primary hover:underline"
                              >
                                Edit
                              </button>
                              <button
                                type="button"
                                disabled={busy === `toggle-${team.id}`}
                                onClick={() => toggleActive(team)}
                                className="font-label text-label-sm text-light-on-surface-variant hover:underline"
                              >
                                {team.is_active ? "Deactivate" : "Activate"}
                              </button>
                            </div>
                          </div>
                        </>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          <div className="flex items-start gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-low p-3">
            <span className="material-symbols-outlined shrink-0 text-title-md text-light-primary" aria-hidden="true">
              history
            </span>
            <p className="text-pretty font-label text-label-sm text-light-on-surface-variant">
              Every assignment, expected completion date, and reassignment reason is saved in the ticket audit log. Contacts are visible only to authorised ward users.
            </p>
          </div>
        </div>

        {/* Right: Create Repair Team Form (7 cols) */}
        <div className="flex flex-col gap-gutter-md rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm lg:col-span-7">
          <div className="flex flex-col gap-0.5 border-b border-light-outline-variant pb-2">
            <h2 className="font-headline text-title-md text-light-on-surface">Create a repair team</h2>
            <span className="font-label text-label-sm text-light-on-surface-variant">
              Team lead must be an active authority user in {user?.jurisdiction?.name ?? "your ward"}.
            </span>
          </div>

          {leads.length === 0 && (
            <Alert tone="warning">
              No authority users are available in your ward yet. Ask an administrator to add an authority user before creating a team.
            </Alert>
          )}

          <form onSubmit={createTeam} className="grid grid-cols-1 gap-3 md:grid-cols-2" noValidate>
            <div className="flex flex-col gap-1">
              <label htmlFor="team-name" className="font-label text-label-sm text-light-on-surface">
                Team name *
              </label>
              <input
                id="team-name"
                type="text"
                value={createForm.name}
                onChange={(e) => setCreateForm({ ...createForm, name: e.target.value })}
                placeholder="Ward 12 Road Crew"
                maxLength={150}
                required
                className={inputPillClass}
              />
            </div>
            <div className="flex flex-col gap-1">
              <label htmlFor="team-lead" className="font-label text-label-sm text-light-on-surface">
                Team lead *
              </label>
              <select
                id="team-lead"
                value={createForm.leadUserId}
                onChange={(e) => setCreateForm({ ...createForm, leadUserId: e.target.value })}
                required
                className={inputPillClass}
              >
                <option value="">Select an authority user</option>
                {leads.map((lead) => (
                  <option key={lead.id} value={lead.id}>
                    {lead.full_name} ({lead.email})
                  </option>
                ))}
              </select>
            </div>
            <div className="flex flex-col gap-1">
              <label htmlFor="contact-person" className="font-label text-label-sm text-light-on-surface">
                Contact person
              </label>
              <input
                id="contact-person"
                type="text"
                value={createForm.contactName}
                onChange={(e) => setCreateForm({ ...createForm, contactName: e.target.value })}
                placeholder="Site supervisor name"
                maxLength={120}
                className={inputPillClass}
              />
            </div>
            <div className="flex flex-col gap-1">
              <label htmlFor="contact-phone" className="font-label text-label-sm text-light-on-surface">
                Contact phone
              </label>
              <input
                id="contact-phone"
                type="text"
                value={createForm.contactPhone}
                onChange={(e) => setCreateForm({ ...createForm, contactPhone: e.target.value })}
                placeholder="+91 90000 00000"
                maxLength={30}
                className={inputPillClass}
              />
            </div>
            <div className="flex flex-col gap-1">
              <label htmlFor="contact-email" className="font-label text-label-sm text-light-on-surface">
                Contact email
              </label>
              <input
                id="contact-email"
                type="email"
                value={createForm.contactEmail}
                onChange={(e) => setCreateForm({ ...createForm, contactEmail: e.target.value })}
                placeholder="crew@ward.gov"
                maxLength={255}
                className={inputPillClass}
              />
            </div>
            <div className="flex flex-col gap-1">
              <label htmlFor="work-types" className="font-label text-label-sm text-light-on-surface">
                Work types
              </label>
              <input
                id="work-types"
                type="text"
                value={createForm.specializations}
                onChange={(e) => setCreateForm({ ...createForm, specializations: e.target.value })}
                placeholder="Pothole repair, Crack sealing"
                maxLength={300}
                className={inputPillClass}
              />
            </div>

            <div className="flex items-center justify-end gap-2 pt-2 md:col-span-2">
              <button
                type="button"
                onClick={() => setCreateForm({ ...EMPTY_FORM, leadUserId: leads[0]?.id ?? "" })}
                className="rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-4 py-2 font-label text-label-lg text-light-on-surface hover:bg-light-surface-container-low"
              >
                Clear
              </button>
              <button
                type="submit"
                disabled={busy === "create" || leads.length === 0}
                className="rounded-full bg-light-primary px-5 py-2 font-label text-label-lg text-light-on-primary transition-opacity hover:opacity-90 disabled:opacity-60"
              >
                {busy === "create" ? "Creating…" : "Create team"}
              </button>
            </div>
          </form>
        </div>
      </section>
    </div>
  );
}
