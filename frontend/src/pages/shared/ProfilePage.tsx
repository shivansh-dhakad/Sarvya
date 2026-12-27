import { useState, type FormEvent } from "react";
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
import { ADMIN_PERMISSIONS } from "../../utils/constants";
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
