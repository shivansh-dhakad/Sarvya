import { useState, type FormEvent } from "react";
import { PlusIcon, SearchIcon, UsersIcon } from "../../components/Icons";
import { RoleBadge } from "../../components/DomainBadges";
import { Alert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { Input, Select } from "../../components/ui/Input";
import { EmptyState, PageHeader, Pagination } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { TBody, TD, TH, THead, TR, Table } from "../../components/ui/Table";
import { useApi } from "../../hooks/useApi";
import { useAuth } from "../../hooks/useAuth";
import { useDebouncedValue } from "../../hooks/useDebouncedValue";
import { useToast } from "../../hooks/useToast";
import { getApiErrorMessage } from "../../services/api";
import { usersService, type CreateStaffInput } from "../../services/admin.service";
import { jurisdictionsService } from "../../services/jurisdictions.service";
import { ADMIN_PERMISSIONS, ROLE_LABELS } from "../../utils/constants";
import { formatDateTime } from "../../utils/format";
import type { User, UserRole } from "../../types";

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

export function UsersPage() {
  const { user: currentUser } = useAuth();
  const { success, error: toastError } = useToast();

  const jurisdictions = useApi(() => jurisdictionsService.list(true), []);
  const [roleFilter, setRoleFilter] = useState("");
  const [searchInput, setSearchInput] = useState("");
  const search = useDebouncedValue(searchInput.trim());
  const [page, setPage] = useState(1);

  const list = useApi(
    () => usersService.list({ page, per_page: 10, role: roleFilter || undefined, search: search || undefined }),
    [page, roleFilter, search],
  );

  const [showCreate, setShowCreate] = useState(false);
  const [createForm, setCreateForm] = useState<UserFormState>(emptyCreateForm);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  const [editing, setEditing] = useState<User | null>(null);
  const [editForm, setEditForm] = useState<UserFormState>(emptyCreateForm);
  const [saving, setSaving] = useState(false);
  const [editError, setEditError] = useState<string | null>(null);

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
      restrictPermissions: target.role === "admin" && Array.isArray(target.permissions) && target.permissions.length !== permissionKeys.length,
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
    if (editForm.role === "authority") {
      if (!editForm.jurisdiction_id) return setEditError("An authority account needs a jurisdiction.");
      payload.jurisdiction_id = editForm.jurisdiction_id;
    }
    if (editForm.role === "admin") {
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

  const togglePermission = (list: string[], key: string, checked: boolean) =>
    checked ? Array.from(new Set([...list, key])) : list.filter((item) => item !== key);

  const renderPermissionPicker = (form: UserFormState, setForm: (next: UserFormState) => void) => (
    <div className="space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-3">
      <label className="flex items-start gap-2 text-sm font-medium text-slate-800">
        <input
          type="checkbox"
          className="mt-0.5 h-4 w-4 rounded border-slate-300 text-brand-700 focus:ring-brand-500"
          checked={!form.restrictPermissions}
          onChange={(event) => setForm({ ...form, restrictPermissions: !event.target.checked })}
        />
        <span>
          Full administrator access
          <span className="block text-xs font-normal text-slate-500">Includes every permission and future permissions.</span>
        </span>
      </label>
      {form.restrictPermissions && (
        <div className="grid gap-2 border-t border-slate-200 pt-2 sm:grid-cols-2">
          {ADMIN_PERMISSIONS.map((permission) => (
            <label key={permission.key} className="flex items-start gap-2 text-sm text-slate-700">
              <input
                type="checkbox"
                className="mt-0.5 h-4 w-4 rounded border-slate-300 text-brand-700 focus:ring-brand-500"
                checked={form.permissions.includes(permission.key)}
                onChange={(event) => setForm({ ...form, permissions: togglePermission(form.permissions, permission.key, event.target.checked) })}
              />
              <span>
                {permission.label}
                <span className="block text-xs text-slate-500">{permission.description}</span>
              </span>
            </label>
          ))}
        </div>
      )}
    </div>
  );

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Administration"
        title="Users"
        description="Create authority and administrator accounts, assign jurisdictions and control administrator permissions."
        actions={
          <Button variant={showCreate ? "secondary" : "primary"} onClick={() => setShowCreate((value) => !value)}>
            <PlusIcon className="h-4 w-4" />
            {showCreate ? "Close form" : "Add staff account"}
          </Button>
        }
      />

      {showCreate && (
        <Card>
          <CardHeader title="New staff account" description="Public registration creates citizens only. Staff accounts are created here." />
          <CardBody>
            <form onSubmit={createUser} className="space-y-4" noValidate>
              {createError && <Alert tone="error">{createError}</Alert>}
              <div className="grid gap-4 sm:grid-cols-2">
                <Input label="Full name" value={createForm.full_name} onChange={(event) => setCreateForm({ ...createForm, full_name: event.target.value })} required />
                <Input label="Email address" type="email" value={createForm.email} onChange={(event) => setCreateForm({ ...createForm, email: event.target.value })} required />
                <Input
                  label="Temporary password"
                  type="password"
                  autoComplete="new-password"
                  hint="At least 8 characters with one letter and one number."
                  value={createForm.password}
                  onChange={(event) => setCreateForm({ ...createForm, password: event.target.value })}
                  required
                />
                <Input label="Phone" value={createForm.phone} onChange={(event) => setCreateForm({ ...createForm, phone: event.target.value })} />
                <Select
                  label="Role"
                  value={createForm.role}
                  onChange={(event) => setCreateForm({ ...createForm, role: event.target.value as "authority" | "admin" })}
                >
                  <option value="authority">Authority</option>
                  <option value="admin">Administrator</option>
                </Select>
                {createForm.role === "authority" && (
                  <Select
                    label="Jurisdiction"
                    value={createForm.jurisdiction_id}
                    onChange={(event) => setCreateForm({ ...createForm, jurisdiction_id: event.target.value })}
                    required
                  >
                    <option value="">Select a jurisdiction</option>
                    {jurisdictionOptions.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.name} ({item.code})
                      </option>
                    ))}
                  </Select>
                )}
              </div>
              {createForm.role === "admin" && renderPermissionPicker(createForm, setCreateForm)}
              <div className="flex flex-wrap gap-2">
                <Button type="submit" loading={creating}>
                  Create account
                </Button>
                <Button type="button" variant="secondary" onClick={() => setShowCreate(false)}>
                  Cancel
                </Button>
              </div>
            </form>
          </CardBody>
        </Card>
      )}

      {editing && (
        <Card>
          <CardHeader title={`Edit ${editing.full_name}`} description={editing.email} />
          <CardBody>
            <form onSubmit={saveEdit} className="space-y-4" noValidate>
              {editError && <Alert tone="error">{editError}</Alert>}
              <div className="grid gap-4 sm:grid-cols-2">
                <Input label="Full name" value={editForm.full_name} onChange={(event) => setEditForm({ ...editForm, full_name: event.target.value })} required />
                <Input label="Phone" value={editForm.phone} onChange={(event) => setEditForm({ ...editForm, phone: event.target.value })} />
                {editing.role !== "citizen" && (
                  <Select
                    label="Role"
                    value={editForm.role}
                    onChange={(event) => setEditForm({ ...editForm, role: event.target.value as "authority" | "admin" })}
                  >
                    <option value="authority">Authority</option>
                    <option value="admin">Administrator</option>
                  </Select>
                )}
                {editForm.role === "authority" && editing.role !== "citizen" && (
                  <Select
                    label="Jurisdiction"
                    value={editForm.jurisdiction_id}
                    onChange={(event) => setEditForm({ ...editForm, jurisdiction_id: event.target.value })}
                    required
                  >
                    <option value="">Select a jurisdiction</option>
                    {jurisdictionOptions.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.name} ({item.code})
                      </option>
                    ))}
                  </Select>
                )}
              </div>
              {editForm.role === "admin" && editing.role !== "citizen" && renderPermissionPicker(editForm, setEditForm)}
              <label className="flex items-center gap-2 text-sm text-slate-700">
                <input
                  type="checkbox"
                  className="h-4 w-4 rounded border-slate-300 text-brand-700 focus:ring-brand-500"
                  checked={editForm.is_active}
                  disabled={currentUser?.id === editing.id}
                  onChange={(event) => setEditForm({ ...editForm, is_active: event.target.checked })}
                />
                Account is active
                {currentUser?.id === editing.id && <span className="text-xs text-slate-500">(you cannot deactivate your own account)</span>}
              </label>
              <div className="flex flex-wrap gap-2">
                <Button type="submit" loading={saving}>
                  Save changes
                </Button>
                <Button type="button" variant="secondary" onClick={() => setEditing(null)}>
                  Cancel
                </Button>
              </div>
            </form>
          </CardBody>
        </Card>
      )}

      <Card>
        <CardBody className="grid gap-3 md:grid-cols-[1fr_200px]">
          <div className="relative">
            <SearchIcon className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="search"
              value={searchInput}
              onChange={(event) => {
                setSearchInput(event.target.value);
                setPage(1);
              }}
              placeholder="Search name or email"
              aria-label="Search users"
              className="block h-10 w-full rounded-lg border border-slate-300 bg-white pl-9 pr-3 text-sm text-slate-900 placeholder:text-slate-400 shadow-sm focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/25"
            />
          </div>
          <select
            aria-label="Filter users by role"
            value={roleFilter}
            onChange={(event) => {
              setRoleFilter(event.target.value);
              setPage(1);
            }}
            className="block h-10 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm text-slate-900 shadow-sm focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/25"
          >
            <option value="">All roles</option>
            {(Object.keys(ROLE_LABELS) as UserRole[]).map((role) => (
              <option key={role} value={role}>
                {ROLE_LABELS[role]}
              </option>
            ))}
          </select>
        </CardBody>
      </Card>

      {list.error && (
        <Alert tone="error">
          {list.error}{" "}
          <button type="button" onClick={list.reload} className="font-semibold underline">
            Try again
          </button>
        </Alert>
      )}

      {list.loading ? (
        <InlineLoader label="Loading users…" />
      ) : !list.data || list.data.items.length === 0 ? (
        <EmptyState icon={<UsersIcon className="h-5 w-5" />} title="No users found" description="Try another search or role filter." />
      ) : (
        <>
          <Table>
            <THead>
              <TR>
                <TH>User</TH>
                <TH>Role</TH>
                <TH>Jurisdiction</TH>
                <TH>Status</TH>
                <TH>Last sign-in</TH>
                <TH className="text-right">Actions</TH>
              </TR>
            </THead>
            <TBody>
              {list.data.items.map((item) => (
                <TR key={item.id}>
                  <TD>
                    <p className="font-medium text-slate-900">{item.full_name}</p>
                    <p className="text-xs text-slate-500">{item.email}</p>
                  </TD>
                  <TD>
                    <RoleBadge role={item.role} />
                  </TD>
                  <TD className="text-sm">{item.jurisdiction ? item.jurisdiction.name : "—"}</TD>
                  <TD>
                    <Badge tone={item.is_active ? "success" : "neutral"}>{item.is_active ? "Active" : "Inactive"}</Badge>
                  </TD>
                  <TD className="whitespace-nowrap text-xs text-slate-500">{formatDateTime(item.last_login_at)}</TD>
                  <TD>
                    <div className="flex justify-end gap-2">
                      <Button size="sm" variant="secondary" onClick={() => startEdit(item)}>
                        Edit
                      </Button>
                      {item.id !== currentUser?.id && item.is_active && (
                        <Button size="sm" variant="ghost" onClick={() => deactivate(item)}>
                          Deactivate
                        </Button>
                      )}
                    </div>
                  </TD>
                </TR>
              ))}
            </TBody>
          </Table>
          <Pagination page={list.data.pagination.page} pages={list.data.pagination.pages} total={list.data.pagination.total} onChange={setPage} />
        </>
      )}
    </div>
  );
}
