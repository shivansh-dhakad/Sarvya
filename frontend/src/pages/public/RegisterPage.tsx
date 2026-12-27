import { useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { Alert } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import { Card, CardBody } from "../../components/ui/Card";
import { Input } from "../../components/ui/Input";
import { useAuth } from "../../hooks/useAuth";
import { useToast } from "../../hooks/useToast";
import { getApiErrorMessage } from "../../services/api";
import { ROLE_HOME } from "../../utils/constants";

interface FieldErrors {
  full_name?: string;
  email?: string;
  password?: string;
  confirm?: string;
  phone?: string;
}

export function RegisterPage() {
  const { user, register } = useAuth();
  const { success } = useToast();
  const navigate = useNavigate();

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [errors, setErrors] = useState<FieldErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (user) {
    return <Navigate to={ROLE_HOME[user.role]} replace />;
  }

  const validate = (): boolean => {
    const next: FieldErrors = {};
    if (fullName.trim().length < 2) next.full_name = "Enter your full name.";
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.trim())) next.email = "Enter a valid email address.";
    if (phone.trim() && !/^[0-9+\-\s()]{6,20}$/.test(phone.trim())) next.phone = "Use 6 to 20 digits, spaces, + or -.";
    if (password.length < 8) next.password = "Use at least 8 characters.";
    else if (!/[A-Za-z]/.test(password) || !/\d/.test(password)) next.password = "Include at least one letter and one number.";
    if (confirm !== password) next.confirm = "Passwords do not match.";
    setErrors(next);
    return Object.keys(next).length === 0;
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setFormError(null);
    if (!validate()) return;
    setSubmitting(true);
    try {
      await register({
        email: email.trim(),
        password,
        full_name: fullName.trim(),
        phone: phone.trim() || undefined,
      });
      success("Account created. Welcome to Sarvya.");
      navigate("/citizen", { replace: true });
    } catch (err) {
      setFormError(getApiErrorMessage(err, "Could not create the account."));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div>
      <div className="mb-6">
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Create your citizen account</h1>
        <p className="mt-1 text-sm text-slate-500">Report road damage and follow your complaints.</p>
      </div>

      <Card>
        <CardBody className="space-y-4">
          {formError && <Alert tone="error">{formError}</Alert>}
          <form onSubmit={handleSubmit} className="space-y-4" noValidate>
            <Input
              label="Full name"
              autoComplete="name"
              value={fullName}
              onChange={(event) => setFullName(event.target.value)}
              error={errors.full_name}
              required
            />
            <Input
              label="Email address"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              error={errors.email}
              required
            />
            <Input
              label="Phone number"
              type="tel"
              autoComplete="tel"
              hint="Optional. Used by the authority to contact you about your reports."
              value={phone}
              onChange={(event) => setPhone(event.target.value)}
              error={errors.phone}
            />
            <Input
              label="Password"
              type="password"
              autoComplete="new-password"
              hint="At least 8 characters with one letter and one number."
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              error={errors.password}
              required
            />
            <Input
              label="Confirm password"
              type="password"
              autoComplete="new-password"
              value={confirm}
              onChange={(event) => setConfirm(event.target.value)}
              error={errors.confirm}
              required
            />
            <Button type="submit" fullWidth size="lg" loading={submitting}>
              Create account
            </Button>
          </form>
          <p className="text-sm text-slate-600">
            Already registered?{" "}
            <Link to="/login" className="font-medium text-brand-700 hover:text-brand-800">
              Sign in
            </Link>
          </p>
        </CardBody>
      </Card>

      <p className="mt-4 text-center text-xs leading-relaxed text-slate-500">
        Public registration creates citizen accounts only. Authority and administrator accounts are created by an
        administrator.
      </p>
    </div>
  );
}
