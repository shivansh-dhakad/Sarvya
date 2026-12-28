import { useState, type FormEvent } from "react";
import { UsersIcon } from "../../components/Icons";
import { RoleBadge } from "../../components/DomainBadges";
import { Alert } from "../../components/ui/Alert";
import { EmptyState, Pagination } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { useAuth } from "../../hooks/useAuth";
import { useDebouncedValue } from "../../hooks/useDebouncedValue";
import { useToast } from "../../hooks/useToast";
import { getApiErrorMessage } from "../../services/api";
import { auditService, teamsService, usersService, type CreateStaffInput } from "../../services/admin.service";
import { jurisdictionsService } from "../../services/jurisdictions.service";
import { ADMIN_PERMISSIONS, ROLE_LABELS } from "../../utils/constants";
import { formatDateTime } from "../../utils/format";
import type { RepairTeam, User, UserRole } from "../../types";

interface UserFormState {
  full_name: string;
  email: string;
  password: string;
  phone: string;
  role: "authority" | "admin";
  jurisdiction_id: string;
  restrictPermissions: boolean;
  permissions: string[];
  is_active: boolean;
}

const emptyCreateForm: UserFormState = {
  full_name: "",
  email: "",
  password: "",
  phone: "",
  role: "authority",
  jurisdiction_id: "",
  restrictPermissions: false,
  permissions: [],
  is_active: true,
};

const pillInput =
  "w-full rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3.5 py-1.5 font-body text-body-md text-light-on-surface placeholder:text-light-outline focus:border-light-primary focus:outline-none focus:ring-2 focus:ring-light-primary/20";

export function UsersPage() {
  const { user: currentUser } = useAuth();
  const { success, error: toastError } = useToast();

  const [tab, setTab] = useState<"users" | "teams">("users");
  const jurisdictions = useApi(() => jurisdictionsService.list(true), []);
  const [roleFilter, setRoleFilter] = useState("");
  const [searchInput, setSearchInput] = useState("");
  const search = useDebouncedValue(searchInput.trim());
  const [page, setPage] = useState(1);

  const list = useApi(
    () => usersService.list({ page, per_page: 10, role: roleFilter || undefined, search: search || undefined }),
    [page, roleFilter, search],
  );
  const teams = useApi(() => teamsService.list({ include_inactive: true }), []);

  const [showCreate, setShowCreate] = useState(false);
  const [createForm, setCreateForm] = useState<UserFormState>(emptyCreateForm);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  const [editing, setEditing] = useState<User | null>(null);
  const [editForm, setEditForm] = useState<UserFormState>(emptyCreateForm);
  const [saving, setSaving] = useState(false);
  const [editError, setEditError] = useState<string | null>(null);

  const [activityUser, setActivityUser] = useState<User | null>(null);
  const activityLogs = useApi(
    () => (activityUser ? auditService.list({ actor_id: activityUser.id, page: 1, per_page: 8 }) : Promise.resolve(null)),
    [activityUser?.id],
  );

  const [teamBusy, setTeamBusy] = useState<string | null>(null);

  const permissionKeys = ADMIN_PERMISSIONS.map((item) => item.key);
  const jurisdictionOptions = jurisdictions.data ?? [];

  const createUser = async (event: FormEvent) => {
    event.preventDefault();
    setCreateError(null);
    if (createForm.full_name.trim().length < 2) return setCreateError("Enter the full name.");
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(createForm.email.trim())) return setCreateError("Enter a valid email address.");
    if (createForm.password.length < 8 || !/[A-Za-z]/.test(createForm.password) || !/\d/.test(createForm.password)) {
      return setCreateError("The password needs at least 8 characters, including one letter and one number.");
    }
    if (createForm.role === "authority" && !createForm.jurisdiction_id) {
      return setCreateError("An authority account needs a jurisdiction.");
    }
    const payload: CreateStaffInput = {
      full_name: createForm.full_name.trim(),
      email: createForm.email.trim(),
      password: createForm.password,
      phone: createForm.phone.trim() || undefined,
      role: createForm.role,
      jurisdiction_id: createForm.role === "authority" ? createForm.jurisdiction_id : null,
      permissions: createForm.role === "admin" ? (createForm.restrictPermissions ? createForm.permissions : null) : undefined,
    };
    setCreating(true);
    try {
      await usersService.create(payload);
      success("Staff account created.");
      setCreateForm(emptyCreateForm);
      setShowCreate(false);
      list.reload();
    } catch (err) {
      setCreateError(getApiErrorMessage(err, "Could not create the account."));
    } finally {
      setCreating(false);
    }
  };

  const startEdit = (target: User) => {
    setEditError(null);
    setEditing(target);
    setEditForm({
      full_name: target.full_name,
      email: target.email,
      password: "",
      phone: target.phone ?? "",
      role: target.role === "admin" ? "admin" : "authority",
      jurisdiction_id: target.jurisdiction_id ?? "",
      restrictPermissions:
        target.role === "admin" &&
        Array.isArray(target.permissions) &&
        target.permissions.length !== permissionKeys.length,
      permissions: target.permissions ?? [],
      is_active: target.is_active,
    });
  };

  const saveEdit = async (event: FormEvent) => {
    event.preventDefault();
    if (!editing) return;
    setEditError(null);
    const payload: Record<string, unknown> = {
      full_name: editForm.full_name.trim(),
      phone: editForm.phone.trim() || null,
      role: editing.role === "citizen" ? "citizen" : editForm.role,
      is_active: editForm.is_active,
    };
    if (editForm.role === "authority" && editing.role !== "citizen") {
      if (!editForm.jurisdiction_id) return setEditError("An authority account needs a jurisdiction.");
      payload.jurisdiction_id = editForm.jurisdiction_id;
    }
    if (editForm.role === "admin" && editing.role !== "citizen") {
      payload.permissions = editForm.restrictPermissions ? editForm.permissions : null;
    }
    setSaving(true);
    try {
      await usersService.update(editing.id, payload);
      success("User updated.");
      setEditing(null);
      list.reload();
    } catch (err) {
      setEditError(getApiErrorMessage(err, "Could not update the user."));
    } finally {
      setSaving(false);
    }
  };

  const deactivate = async (target: User) => {
    if (!window.confirm(`Deactivate ${target.full_name}? The account will no longer be able to sign in.`)) return;
    try {
      await usersService.deactivate(target.id);
      success("User deactivated.");
      if (editing?.id === target.id) setEditing(null);
      list.reload();
    } catch (err) {
      toastError(getApiErrorMessage(err));
    }
  };

  const toggleTeam = async (team: RepairTeam) => {
    setTeamBusy(team.id);
    try {
      await teamsService.update(team.id, { is_active: !team.is_active });
      success(`${team.name} marked ${team.is_active ? "inactive" : "active"}.`);
      teams.reload();
    } catch (err) {
      toastError(getApiErrorMessage(err));
    } finally {
      setTeamBusy(null);
    }
  };

  const togglePermission = (perms: string[], key: string, checked: boolean) =>
    checked ? Array.from(new Set([...perms, key])) : perms.filter((item) => item !== key);

  const renderPermissionPicker = (form: UserFormState, setForm: (next: UserFormState) => void) => (
    <div className="space-y-2 rounded-md border border-light-outline-variant bg-light-surface-container-low p-3">
      <label className="flex items-start gap-2 text-sm font-medium text-light-on-surface">
        <input
          type="checkbox"
          className="mt-0.5 rounded border-light-outline text-light-primary"
          checked={!form.restrictPermissions}
          onChange={(event) => setForm({ ...form, restrictPermissions: !event.target.checked })}
        />
        <span>
          Full administrator access
          <span className="block text-xs font-normal text-light-on-surface-variant">Includes every permission.</span>
        </span>
      </label>
      {form.restrictPermissions && (
        <div className="grid gap-2 border-t border-light-outline-variant pt-2 sm:grid-cols-2">
          {ADMIN_PERMISSIONS.map((permission) => (
            <label key={permission.key} className="flex items-start gap-2 text-sm text-light-on-surface">
              <input
                type="checkbox"
                className="mt-0.5 rounded border-light-outline text-light-primary"
                checked={form.permissions.includes(permission.key)}
                onChange={(event) =>
                  setForm({ ...form, permissions: togglePermission(form.permissions, permission.key, event.target.checked) })
                }
              />
              <span>
                {permission.label}
                <span className="block text-xs text-light-on-surface-variant">{permission.description}</span>
              </span>
            </label>
          ))}
        </div>
      )}
    </div>
  );

  return (
    <div className="flex flex-col gap-gutter-md">
      {/* Dark-Teal Header Strip */}
      <section className="flex flex-col gap-gutter-sm rounded-lg bg-light-primary p-gutter-md text-light-on-primary shadow-sm md:flex-row md:items-center md:justify-between">
        <div className="flex flex-col gap-0.5">
          <span className="font-mono text-mono-sm uppercase text-light-on-primary-container">
            ACCESS CONTROL · RBAC
          </span>
          <h1 className="font-headline text-headline-lg text-light-on-primary">Users &amp; repair teams</h1>
          <p className="font-body text-body-md text-light-on-primary-container">
            Create authority accounts, assign wards, manage roles, inspect user activity, and oversee repair crews.
          </p>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <div className="inline-flex rounded-full bg-light-primary-container p-1">
            <button
              type="button"
              onClick={() => setTab("users")}
              className={`rounded-full px-3 py-1 font-label text-label-sm ${
                tab === "users" ? "bg-light-surface-container-lowest text-light-primary" : "text-light-on-primary"
              }`}
            >
              Accounts
            </button>
            <button
              type="button"
              onClick={() => setTab("teams")}
              className={`rounded-full px-3 py-1 font-label text-label-sm ${
                tab === "teams" ? "bg-light-surface-container-lowest text-light-primary" : "text-light-on-primary"
              }`}
            >
              Repair teams ({teams.data?.length ?? 0})
            </button>
          </div>
          {tab === "users" && (
            <button
              type="button"
              onClick={() => setShowCreate((value) => !value)}
              className="rounded-full bg-warning-container px-4 py-1.5 font-label text-label-sm text-on-warning-container"
            >
              {showCreate ? "Close form" : "+ Add staff account"}
            </button>
          )}
        </div>
      </section>

      {tab === "users" ? (
        <>
          {showCreate && (
            <section className="rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
              <h2 className="mb-3 border-b border-light-outline-variant pb-2 font-headline text-title-md text-light-on-surface">
                New staff account
              </h2>
              <form onSubmit={createUser} className="space-y-3" noValidate>
                {createError && <Alert tone="error">{createError}</Alert>}
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                  <input className={pillInput} placeholder="Full name *" value={createForm.full_name} onChange={(e) => setCreateForm({ ...createForm, full_name: e.target.value })} required />
                  <input className={pillInput} type="email" placeholder="Email address *" value={createForm.email} onChange={(e) => setCreateForm({ ...createForm, email: e.target.value })} required />
                  <input className={pillInput} type="password" placeholder="Temporary password *" value={createForm.password} onChange={(e) => setCreateForm({ ...createForm, password: e.target.value })} required />
                  <input className={pillInput} placeholder="Phone (optional)" value={createForm.phone} onChange={(e) => setCreateForm({ ...createForm, phone: e.target.value })} />
                  <select className={pillInput} value={createForm.role} onChange={(e) => setCreateForm({ ...createForm, role: e.target.value as "authority" | "admin" })}>
                    <option value="authority">Authority</option>
                    <option value="admin">Administrator</option>
                  </select>
                  {createForm.role === "authority" && (
                    <select className={pillInput} value={createForm.jurisdiction_id} onChange={(e) => setCreateForm({ ...createForm, jurisdiction_id: e.target.value })} required>
                      <option value="">Select jurisdiction *</option>
                      {jurisdictionOptions.map((item) => (
                        <option key={item.id} value={item.id}>{item.name} ({item.code})</option>
                      ))}
                    </select>
                  )}
                </div>
                {createForm.role === "admin" && renderPermissionPicker(createForm, setCreateForm)}
                <div className="flex justify-end gap-2">
                  <button type="button" onClick={() => setShowCreate(false)} className="rounded-full border border-light-outline-variant px-4 py-1.5 font-label text-label-sm">
                    Cancel
                  </button>
                  <button type="submit" disabled={creating} className="rounded-full bg-light-primary px-5 py-1.5 font-label text-label-sm text-light-on-primary">
                    {creating ? "Creating…" : "Create account"}
                  </button>
                </div>
              </form>
            </section>
          )}

          {editing && (
            <section className="rounded-lg border border-light-primary bg-light-surface-container-lowest p-gutter-md shadow-sm">
              <div className="mb-3 flex items-center justify-between border-b border-light-outline-variant pb-2">
                <div>
                  <h2 className="font-headline text-title-md text-light-on-surface">Edit {editing.full_name}</h2>
                  <p className="font-mono text-mono-sm text-light-on-surface-variant">{editing.email}</p>
                </div>
                <button type="button" onClick={() => setEditing(null)} className="font-label text-label-sm text-light-primary hover:underline">
                  Close
                </button>
              </div>
              <form onSubmit={saveEdit} className="space-y-3" noValidate>
                {editError && <Alert tone="error">{editError}</Alert>}
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  <input className={pillInput} placeholder="Full name" value={editForm.full_name} onChange={(e) => setEditForm({ ...editForm, full_name: e.target.value })} required />
                  <input className={pillInput} placeholder="Phone" value={editForm.phone} onChange={(e) => setEditForm({ ...editForm, phone: e.target.value })} />
                  {editing.role !== "citizen" && (
                    <select className={pillInput} value={editForm.role} onChange={(e) => setEditForm({ ...editForm, role: e.target.value as "authority" | "admin" })}>
                      <option value="authority">Authority</option>
                      <option value="admin">Administrator</option>
                    </select>
                  )}
                  {editForm.role === "authority" && editing.role !== "citizen" && (
                    <select className={pillInput} value={editForm.jurisdiction_id} onChange={(e) => setEditForm({ ...editForm, jurisdiction_id: e.target.value })}>
                      <option value="">Select jurisdiction</option>
                      {jurisdictionOptions.map((item) => (
                        <option key={item.id} value={item.id}>{item.name} ({item.code})</option>
                      ))}
                    </select>
                  )}
                </div>
                {editForm.role === "admin" && editing.role !== "citizen" && renderPermissionPicker(editForm, setEditForm)}
                <label className="inline-flex items-center gap-2 font-label text-label-sm text-light-on-surface">
                  <input
                    type="checkbox"
                    checked={editForm.is_active}
                    disabled={currentUser?.id === editing.id}
                    onChange={(e) => setEditForm({ ...editForm, is_active: e.target.checked })}
                    className="rounded border-light-outline text-light-primary"
                  />
                  Account is active
                </label>
                <div className="flex justify-end gap-2">
                  <button type="button" onClick={() => setEditing(null)} className="rounded-full border border-light-outline-variant px-4 py-1.5 font-label text-label-sm">
                    Cancel
                  </button>
                  <button type="submit" disabled={saving} className="rounded-full bg-light-primary px-5 py-1.5 font-label text-label-sm text-light-on-primary">
                    {saving ? "Saving…" : "Save changes"}
                  </button>
                </div>
              </form>
            </section>
          )}

          {/* Filter Bar */}
          <section className="grid grid-cols-1 gap-2 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm md:grid-cols-12">
            <div className="relative flex items-center md:col-span-9">
              <span className="material-symbols-outlined pointer-events-none absolute left-3 text-title-md text-light-on-surface-variant" aria-hidden="true">
                search
              </span>
              <input
                type="search"
                value={searchInput}
                onChange={(e) => {
                  setSearchInput(e.target.value);
                  setPage(1);
                }}
                placeholder="Search name or email..."
                className="w-full rounded-full border border-light-outline-variant bg-light-surface-container-low py-1.5 pl-9 pr-3 font-body text-body-md"
              />
            </div>
            <div className="md:col-span-3">
              <select
                value={roleFilter}
                onChange={(e) => {
                  setRoleFilter(e.target.value);
                  setPage(1);
                }}
                className={pillInput}
              >
                <option value="">All roles</option>
                {(Object.keys(ROLE_LABELS) as UserRole[]).map((role) => (
                  <option key={role} value={role}>{ROLE_LABELS[role]}</option>
                ))}
              </select>
            </div>
          </section>

          <div className="grid grid-cols-1 items-start gap-gutter-md xl:grid-cols-12">
            <section className={`overflow-hidden rounded-lg border border-light-outline-variant bg-light-surface-container-lowest shadow-sm ${activityUser ? "xl:col-span-8" : "xl:col-span-12"}`}>
              {list.loading ? (
                <div className="p-6"><InlineLoader label="Loading users…" /></div>
              ) : !list.data || list.data.items.length === 0 ? (
                <div className="p-6">
                  <EmptyState icon={<UsersIcon className="h-5 w-5" />} title="No users found" description="Try another search or role filter." />
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse text-left">
                    <thead>
                      <tr className="border-b border-light-outline-variant bg-light-surface-container-low">
                        <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">User</th>
                        <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">Role</th>
                        <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">Jurisdiction</th>
                        <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">Status</th>
                        <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">Last sign-in</th>
                        <th className="px-3 py-2.5 text-right font-label text-label-sm uppercase text-light-on-surface-variant">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-light-outline-variant">
                      {list.data.items.map((item) => (
                        <tr key={item.id} className="hover:bg-light-surface-container-low">
                          <td className="px-3 py-2.5">
                            <p className="font-title text-label-lg text-light-on-surface">{item.full_name}</p>
                            <p className="font-mono text-[11px] text-light-on-surface-variant">{item.email}</p>
                          </td>
                          <td className="px-3 py-2.5"><RoleBadge role={item.role} /></td>
                          <td className="px-3 py-2.5 font-body text-body-md">{item.jurisdiction?.name ?? "—"}</td>
                          <td className="px-3 py-2.5">
                            <span className={`rounded-full px-2 py-0.5 font-label text-label-sm ${item.is_active ? "bg-success-container text-on-success-container" : "bg-light-surface-container text-light-on-surface-variant"}`}>
                              {item.is_active ? "Active" : "Inactive"}
                            </span>
                          </td>
                          <td className="whitespace-nowrap px-3 py-2.5 font-mono text-[11px] text-light-on-surface-variant">
                            {formatDateTime(item.last_login_at)}
                          </td>
                          <td className="whitespace-nowrap px-3 py-2.5 text-right">
                            <div className="inline-flex gap-1.5">
                              <button type="button" onClick={() => setActivityUser(item)} className="rounded-full border border-light-outline-variant px-2.5 py-1 font-label text-label-sm hover:bg-light-surface-container">
                                Activity
                              </button>
                              <button type="button" onClick={() => startEdit(item)} className="rounded-full bg-light-secondary-container px-2.5 py-1 font-label text-label-sm text-light-on-secondary-container">
                                Edit
                              </button>
                              {item.id !== currentUser?.id && item.is_active && (
                                <button type="button" onClick={() => deactivate(item)} className="rounded-full px-2.5 py-1 font-label text-label-sm text-light-error hover:bg-light-error-container">
                                  Disable
                                </button>
                              )}
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>

            {activityUser && (
              <aside className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm xl:col-span-4">
                <div className="flex items-start justify-between gap-2 border-b border-light-outline-variant pb-2">
                  <div className="min-w-0">
                    <h2 className="truncate font-headline text-title-md text-light-on-surface">{activityUser.full_name}</h2>
                    <p className="font-label text-label-sm text-light-on-surface-variant">Recent audit activity</p>
                  </div>
                  <button type="button" onClick={() => setActivityUser(null)} className="font-label text-label-sm text-light-primary hover:underline">
                    Close
                  </button>
                </div>
                {activityLogs.loading ? (
                  <InlineLoader />
                ) : !activityLogs.data || activityLogs.data.items.length === 0 ? (
                  <p className="py-4 text-center font-body text-body-md text-light-on-surface-variant">No recorded activity.</p>
                ) : (
                  <div className="flex flex-col gap-1.5">
                    {activityLogs.data.items.map((entry) => (
                      <div key={entry.id} className="rounded-md bg-light-surface-container-low p-2">
                        <p className="font-mono text-mono-sm text-light-primary">{entry.action}</p>
                        <p className="font-mono text-[11px] text-light-on-surface-variant">{formatDateTime(entry.created_at)}</p>
                      </div>
                    ))}
                  </div>
                )}
              </aside>
            )}
          </div>

          {list.data && list.data.pagination.pages > 1 && (
            <Pagination page={list.data.pagination.page} pages={list.data.pagination.pages} total={list.data.pagination.total} onChange={setPage} />
          )}
        </>
      ) : (
        <section className="overflow-hidden rounded-lg border border-light-outline-variant bg-light-surface-container-lowest shadow-sm">
          <div className="border-b border-light-outline-variant px-gutter-md py-3">
            <h2 className="font-headline text-title-md text-light-on-surface">Repair teams across all wards</h2>
          </div>
          {teams.loading ? (
            <div className="p-6"><InlineLoader label="Loading repair teams…" /></div>
          ) : !teams.data || teams.data.length === 0 ? (
            <p className="p-6 text-center font-body text-body-md text-light-on-surface-variant">No repair teams created yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left">
                <thead>
                  <tr className="border-b border-light-outline-variant bg-light-surface-container-low">
                    <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">Team</th>
                    <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">Ward</th>
                    <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">Lead</th>
                    <th className="px-3 py-2.5 font-label text-label-sm uppercase text-light-on-surface-variant">Status</th>
                    <th className="px-3 py-2.5 text-right font-label text-label-sm uppercase text-light-on-surface-variant">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-light-outline-variant">
                  {teams.data.map((team) => (
                    <tr key={team.id} className="hover:bg-light-surface-container-low">
                      <td className="px-3 py-2.5 font-title text-label-lg text-light-on-surface">{team.name}</td>
                      <td className="px-3 py-2.5 font-body text-body-md">{team.jurisdiction?.name ?? "—"}</td>
                      <td className="px-3 py-2.5 font-body text-body-md">{team.lead_user?.full_name ?? "—"}</td>
                      <td className="px-3 py-2.5">
                        <span className={`rounded-full px-2 py-0.5 font-label text-label-sm ${team.is_active ? "bg-success-container text-on-success-container" : "bg-light-surface-container text-light-on-surface-variant"}`}>
                          {team.is_active ? "Active" : "Inactive"}
                        </span>
                      </td>
                      <td className="px-3 py-2.5 text-right">
                        <button
                          type="button"
                          disabled={teamBusy === team.id}
                          onClick={() => toggleTeam(team)}
                          className="rounded-full border border-light-outline-variant px-3 py-1 font-label text-label-sm hover:bg-light-surface-container"
                        >
                          {team.is_active ? "Disable" : "Activate"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
