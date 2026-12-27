import { useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { Alert } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import { Card, CardBody } from "../../components/ui/Card";
import { Input } from "../../components/ui/Input";
import { useAuth } from "../../hooks/useAuth";
import { getApiErrorMessage } from "../../services/api";
import { DEMO_ACCOUNTS, ROLE_HOME } from "../../utils/constants";

export function LoginPage() {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [demoBusy, setDemoBusy] = useState<string | null>(null);

  if (user) {
    return <Navigate to={ROLE_HOME[user.role]} replace />;
  }

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    if (!email.trim() || !password) {
      setError("Enter your email address and password.");
      return;
    }
    setSubmitting(true);
    try {
      const signedIn = await login(email.trim(), password);
      const from = (location.state as { from?: string } | null)?.from;
      navigate(from && from !== "/login" ? from : ROLE_HOME[signedIn.role], { replace: true });
    } catch (err) {
      setError(getApiErrorMessage(err, "Sign in failed."));
    } finally {
      setSubmitting(false);
    }
  };

  const handleDemoLogin = async (demoEmail: string, demoPassword: string) => {
    setError(null);
    setEmail(demoEmail);
    setPassword(demoPassword);
    setDemoBusy(demoEmail);
    setSubmitting(true);
    try {
      const signedIn = await login(demoEmail, demoPassword);
      navigate(ROLE_HOME[signedIn.role], { replace: true });
    } catch (err) {
      setError(getApiErrorMessage(err, "Demo sign in failed. Run `flask --app app seed-demo` on the backend first."));
    } finally {
      setSubmitting(false);
      setDemoBusy(null);
    }
  };

  return (
    <div>
      <div className="mb-6">
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Sign in to Sarvya</h1>
        <p className="mt-1 text-sm text-slate-500">Use the email address and password for your account.</p>
      </div>

      <Card>
        <CardBody className="space-y-4">
          {error && <Alert tone="error">{error}</Alert>}
          <form onSubmit={handleSubmit} className="space-y-4" noValidate>
            <Input
              label="Email address"
              type="email"
              autoComplete="email"
              placeholder="you@example.com"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
            />
            <Input
              label="Password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
            />
            <Button type="submit" fullWidth size="lg" loading={submitting}>
              Sign in
            </Button>
          </form>
          <p className="text-sm text-slate-600">
            New citizen?{" "}
            <Link to="/register" className="font-medium text-brand-700 hover:text-brand-800">
              Create an account
            </Link>
          </p>
        </CardBody>
      </Card>

      <div className="mt-4">
        <Card>
          <CardBody className="space-y-3">
            <div>
              <p className="text-sm font-semibold text-slate-900">Demo accounts</p>
              <p className="mt-0.5 text-xs text-slate-500">
                Click an account to sign in. For local demos only.
              </p>
            </div>
            <ul className="space-y-2">
              {DEMO_ACCOUNTS.map((account) => (
                <li key={account.email}>
                  <button
                    type="button"
                    onClick={() => handleDemoLogin(account.email, account.password)}
                    disabled={submitting}
                    className="flex w-full items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white px-3 py-2 text-left transition-colors hover:border-brand-400 hover:bg-brand-50/40 disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    <span className="min-w-0">
                      <span className="block text-sm font-medium text-slate-800">{account.label}</span>
                      <span className="block truncate text-xs text-slate-500">{account.description}</span>
                      <span className="mt-0.5 block truncate font-mono text-[11px] text-slate-400">
                        {account.email} · {account.password}
                      </span>
                    </span>
                    <span className="shrink-0 text-xs font-semibold text-brand-700">
                      {demoBusy === account.email ? "Signing in…" : "Use"}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      </div>

      <p className="mt-4 text-center text-xs leading-relaxed text-slate-500">
        Authority and administrator accounts are created by a platform administrator. They cannot be self-registered.
      </p>
    </div>
  );
}
