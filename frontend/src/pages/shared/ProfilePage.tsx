import { useState, type FormEvent, type ReactNode } from "react";
import { DetailRow, RoleBadge } from "../../components/DomainBadges";
import { Alert } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { Input, Select } from "../../components/ui/Input";
import { PageHeader } from "../../components/ui/Misc";
import { useAuth } from "../../hooks/useAuth";
import { useToast } from "../../hooks/useToast";
import { useTranslation, type AppLanguage } from "../../i18n/I18nContext";
import { getApiErrorMessage } from "../../services/api";
import { authService } from "../../services/auth.service";
import { ADMIN_PERMISSIONS, ROLE_LABELS } from "../../utils/constants";
import { formatDateTime } from "../../utils/format";

export function ProfilePage() {
  const { user, refreshUser } = useAuth();
  const { setLanguage: setAppLanguage } = useTranslation();
  const { success, error: toastError } = useToast();
  const [fullName, setFullName] = useState(user?.full_name ?? "");
  const [phone, setPhone] = useState(user?.phone ?? "");
  const [language, setLanguage] = useState(user?.profile?.preferred_language ?? "en");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!user) return null;

  const save = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    if (fullName.trim().length < 2) {
      setError("Enter your full name.");
      return;
    }
    setSaving(true);
    try {
      await authService.updateMe({
        full_name: fullName.trim(),
        phone: phone.trim(),
        preferred_language: language,
      });
      if (language === "en" || language === "hi") {
        setAppLanguage(language as AppLanguage);
      }
      await refreshUser();
      success("Profile updated.");
    } catch (err) {
      const message = getApiErrorMessage(err, "Could not update the profile.");
      setError(message);
      toastError(message);
    } finally {
      setSaving(false);
    }
  };

  const fieldClass =
    "w-full rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-4 py-2 font-body text-body-md text-light-on-surface placeholder:text-light-outline focus:border-light-primary focus:outline-none focus:ring-2 focus:ring-light-primary";

  if (user.role === "citizen") {
    const rows: { label: string; value: ReactNode }[] = [
      {
        label: "Email address",
        value: <span className="break-all font-mono text-mono-sm text-light-on-surface">{user.email}</span>,
      },
      {
        label: "Role",
        value: (
          <span className="rounded-full bg-light-secondary-container px-2.5 py-0.5 font-label text-label-sm text-light-on-secondary-container">
            {ROLE_LABELS[user.role] ?? user.role}
          </span>
        ),
      },
      {
        label: "Jurisdiction",
        value: <span className="font-body text-body-md text-light-on-surface">{user.jurisdiction?.name ?? "—"}</span>,
      },
      {
        label: "Member since",
        value: (
          <span className="font-body text-body-md tabular-nums text-light-on-surface">
            {formatDateTime(user.created_at)}
          </span>
        ),
      },
      {
        label: "Last sign-in",
        value: (
          <span className="font-body text-body-md tabular-nums text-light-on-surface">
            {formatDateTime(user.last_login_at)}
          </span>
        ),
      },
    ];

    return (
      <div className="mx-auto flex w-full max-w-md flex-col gap-gutter-md">
        <section className="flex flex-col gap-gutter-xs">
          <span className="self-start rounded-full bg-light-secondary-container px-2.5 py-0.5 font-label text-label-sm uppercase text-light-on-secondary-container">
            Account
          </span>
          <h1 className="font-headline text-headline-lg text-light-on-surface">Your profile</h1>
          <p className="font-body text-body-md text-light-on-surface-variant">
            Contact details and workspace information.
          </p>
        </section>

        <section className="flex flex-col gap-gutter-md rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
          <h2 className="font-headline text-title-md text-light-on-surface">Edit details</h2>
          <form onSubmit={save} className="flex flex-col gap-gutter-sm" noValidate>
            {error && <Alert tone="error">{error}</Alert>}
            <div className="flex flex-col gap-gutter-xs">
              <label htmlFor="profile-name" className="font-label text-label-sm text-light-on-surface">
                Full name <span className="text-light-error">*</span>
              </label>
              <input
                id="profile-name"
                type="text"
                value={fullName}
                onChange={(event) => setFullName(event.target.value)}
                required
                className={fieldClass}
              />
            </div>
            <div className="flex flex-col gap-gutter-xs">
              <label htmlFor="profile-phone" className="font-label text-label-sm text-light-on-surface">
                Phone number
              </label>
              <input
                id="profile-phone"
                type="tel"
                value={phone}
                onChange={(event) => setPhone(event.target.value)}
                placeholder="Optional"
                className={fieldClass}
              />
            </div>
            <div className="flex flex-col gap-gutter-xs">
              <label htmlFor="profile-lang" className="font-label text-label-sm text-light-on-surface">
                Preferred language
              </label>
              <select
                id="profile-lang"
                value={language}
                onChange={(event) => setLanguage(event.target.value)}
                className={fieldClass}
              >
                <option value="en">English</option>
                <option value="hi">हिन्दी (Hindi)</option>
              </select>
            </div>
            <button
              type="submit"
              disabled={saving}
              className="mt-1 inline-flex items-center justify-center self-start rounded-full bg-light-primary px-5 py-2.5 font-body text-label-lg text-light-on-primary disabled:opacity-60"
            >
              {saving ? "Saving…" : "Save profile"}
            </button>
          </form>
        </section>

        <section className="flex flex-col gap-gutter-sm rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm">
          <h2 className="font-headline text-title-md text-light-on-surface">Account</h2>
          <div className="flex flex-col divide-y divide-light-outline-variant">
            {rows.map((row) => (
              <div key={row.label} className="flex items-center justify-between gap-gutter-sm py-2.5">
                <span className="shrink-0 font-label text-label-sm uppercase text-light-on-surface-variant">
                  {row.label}
                </span>
                <span className="min-w-0 text-right">{row.value}</span>
              </div>
            ))}
          </div>
        </section>
      </div>
    );
  }

  if (user.role === "authority") {
    const wardBadge = user.jurisdiction
      ? `${user.jurisdiction.name} (${user.jurisdiction.code})`
      : "All wards";

    return (
      <div className="flex flex-col gap-gutter-md">
        {/* Dark-Teal Header Strip */}
        <section className="flex flex-col gap-gutter-sm rounded-lg bg-light-primary p-gutter-md text-light-on-primary shadow-sm md:flex-row md:items-center md:justify-between">
          <div className="flex flex-col gap-0.5">
            <span className="font-mono text-mono-sm uppercase text-light-on-primary-container">
              ACCOUNT · AUTHORITY WORKSPACE
            </span>
            <h1 className="font-headline text-headline-lg text-light-on-primary">Your profile</h1>
            <p className="font-body text-body-md text-light-on-primary-container">
              Contact details, language preference, and {user.jurisdiction?.name ?? "ward"} permissions.
            </p>
          </div>
          <span className="self-start rounded-full bg-light-primary-container px-3 py-1 font-mono text-mono-sm text-light-on-primary md:self-center">
            {wardBadge}
          </span>
        </section>

        {/* 2-Column Split: Edit Details (6 cols) + Account Metadata (6 cols) */}
        <section className="grid grid-cols-1 items-start gap-gutter-md md:grid-cols-12">
          {/* Edit Details */}
          <div className="flex flex-col gap-gutter-md rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm md:col-span-6">
            <h2 className="border-b border-light-outline-variant pb-2 font-headline text-title-md text-light-on-surface">
              Edit details
            </h2>
            <form onSubmit={save} className="flex flex-col gap-3" noValidate>
              {error && <Alert tone="error">{error}</Alert>}
              <div className="flex flex-col gap-1">
                <label htmlFor="auth-full-name" className="font-label text-label-sm text-light-on-surface">
                  Full name *
                </label>
                <input
                  id="auth-full-name"
                  type="text"
                  value={fullName}
                  onChange={(event) => setFullName(event.target.value)}
                  required
                  className={fieldClass}
                />
              </div>
              <div className="flex flex-col gap-1">
                <label htmlFor="auth-phone" className="font-label text-label-sm text-light-on-surface">
                  Phone number
                </label>
                <input
                  id="auth-phone"
                  type="tel"
                  value={phone}
                  onChange={(event) => setPhone(event.target.value)}
                  placeholder="Optional"
                  className={fieldClass}
                />
              </div>
              <div className="flex flex-col gap-1">
                <label htmlFor="auth-language" className="font-label text-label-sm text-light-on-surface">
                  Preferred language
                </label>
                <select
                  id="auth-language"
                  value={language}
                  onChange={(event) => setLanguage(event.target.value)}
                  className={fieldClass}
                >
                  <option value="en">English</option>
                  <option value="hi">हिन्दी (Hindi)</option>
                </select>
              </div>
              <div className="pt-1">
                <button
                  type="submit"
                  disabled={saving}
                  className="rounded-full bg-light-primary px-5 py-2 font-label text-label-lg text-light-on-primary transition-opacity hover:opacity-90 disabled:opacity-60"
                >
                  {saving ? "Saving…" : "Save profile"}
                </button>
              </div>
            </form>
          </div>

          {/* Account Metadata */}
          <div className="flex flex-col gap-gutter-md rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md shadow-sm md:col-span-6">
            <h2 className="border-b border-light-outline-variant pb-2 font-headline text-title-md text-light-on-surface">
              Account &amp; ward access
            </h2>
            <dl className="divide-y divide-light-outline-variant">
              <div className="flex items-center justify-between gap-2 py-2.5">
                <dt className="font-label text-label-sm uppercase text-light-on-surface-variant">Email address</dt>
                <dd className="break-all font-mono text-mono-sm text-light-on-surface">{user.email}</dd>
              </div>
              <div className="flex items-center justify-between gap-2 py-2.5">
                <dt className="font-label text-label-sm uppercase text-light-on-surface-variant">Role</dt>
                <dd>
                  <span className="rounded-full bg-light-secondary-container px-2.5 py-0.5 font-label text-label-sm text-light-on-secondary-container">
                    {ROLE_LABELS[user.role] ?? user.role}
                  </span>
                </dd>
              </div>
              <div className="flex items-center justify-between gap-2 py-2.5">
                <dt className="font-label text-label-sm uppercase text-light-on-surface-variant">Jurisdiction</dt>
                <dd className="font-title text-label-lg text-light-on-surface">{wardBadge}</dd>
              </div>
              <div className="flex items-center justify-between gap-2 py-2.5">
                <dt className="font-label text-label-sm uppercase text-light-on-surface-variant">Member since</dt>
                <dd className="font-mono text-mono-sm tabular-nums text-light-on-surface">
                  {formatDateTime(user.created_at)}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-2 py-2.5">
                <dt className="font-label text-label-sm uppercase text-light-on-surface-variant">Last sign-in</dt>
                <dd className="font-mono text-mono-sm tabular-nums text-light-on-surface">
                  {formatDateTime(user.last_login_at)}
                </dd>
              </div>
            </dl>
          </div>
        </section>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <PageHeader eyebrow="Account" title="Your profile" description="Contact details and workspace information." />

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader title="Edit details" />
          <CardBody>
            <form onSubmit={save} className="space-y-4" noValidate>
              {error && <Alert tone="error">{error}</Alert>}
              <Input label="Full name" value={fullName} onChange={(event) => setFullName(event.target.value)} required />
              <Input label="Phone number" value={phone} onChange={(event) => setPhone(event.target.value)} placeholder="Optional" />
              <Select label="Preferred language" value={language} onChange={(event) => setLanguage(event.target.value)}>
                <option value="en">English</option>
                <option value="hi">Hindi</option>
              </Select>
              <Button type="submit" loading={saving}>
                Save profile
              </Button>
            </form>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Account" />
          <CardBody>
            <dl className="divide-y divide-slate-100">
              <DetailRow label="Email address">{user.email}</DetailRow>
              <DetailRow label="Role">
                <RoleBadge role={user.role} />
              </DetailRow>
              <DetailRow label="Jurisdiction">{user.jurisdiction ? `${user.jurisdiction.name} (${user.jurisdiction.code})` : "—"}</DetailRow>
              <DetailRow label="Member since">{formatDateTime(user.created_at)}</DetailRow>
              <DetailRow label="Last sign-in">{formatDateTime(user.last_login_at)}</DetailRow>
            </dl>
            {user.role === "admin" && (
              <div className="mt-4 border-t border-slate-100 pt-4">
                <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Administrator permissions</p>
                {user.permissions.length === 0 ? (
                  <p className="mt-2 text-sm text-slate-500">No permissions are enabled for this account.</p>
                ) : (
                  <ul className="mt-2 space-y-1.5">
                    {ADMIN_PERMISSIONS.filter((permission) => user.permissions.includes(permission.key)).map((permission) => (
                      <li key={permission.key} className="text-sm text-slate-700">
                        <span className="font-medium">{permission.label}</span>
                        <span className="text-slate-500"> — {permission.description}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
