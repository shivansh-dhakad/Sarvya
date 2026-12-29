import { useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { LogoMark } from "../../components/Icons";
import { Spinner } from "../../components/ui/Spinner";
import { useAuth } from "../../hooks/useAuth";
import { useToast } from "../../hooks/useToast";
import { getApiErrorMessage } from "../../services/api";
import { DEMO_ACCOUNTS, ROLE_HOME } from "../../utils/constants";

type AuthMode = "signin" | "signup";

const ROLE_TAGS: Record<string, string> = {
  citizen: "PUBLIC",
  authority: "OPERATIONS",
  admin: "GOVERNANCE",
};

interface FieldErrors {
  full_name?: string;
  email?: string;
  password?: string;
  confirm?: string;
}

const fieldClass =
  "w-full rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-4 py-2.5 font-body text-body-md text-light-on-surface placeholder:text-light-outline focus:border-light-primary focus:outline-none focus:ring-2 focus:ring-light-primary/30";

const labelClass = "font-label text-label-lg text-light-on-surface";

export function AuthPage({ initialMode }: { initialMode: AuthMode }) {
  const { user, login, register } = useAuth();
  const { success } = useToast();
  const navigate = useNavigate();

  const [mode, setMode] = useState<AuthMode>(initialMode);

  // Sign in state
  const [signinEmail, setSigninEmail] = useState("");
  const [signinPassword, setSigninPassword] = useState("");
  const [showSigninPassword, setShowSigninPassword] = useState(false);
  const [signinError, setSigninError] = useState<string | null>(null);
  const [signinSubmitting, setSigninSubmitting] = useState(false);
  const [demoBusy, setDemoBusy] = useState<string | null>(null);
  const [demoBanner, setDemoBanner] = useState<string | null>(null);

  // Sign up state
  const [fullName, setFullName] = useState("");
  const [ward, setWard] = useState("");
  const [signupEmail, setSignupEmail] = useState("");
  const [signupPassword, setSignupPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [errors, setErrors] = useState<FieldErrors>({});
  const [signupError, setSignupError] = useState<string | null>(null);
  const [signupSubmitting, setSignupSubmitting] = useState(false);

  if (user) {
    return <Navigate to={ROLE_HOME[user.role]} replace />;
  }

  const switchMode = (next: AuthMode) => {
    if (next === mode) return;
    setMode(next);
    setSigninError(null);
    setSignupError(null);
    navigate(next === "signup" ? "/register" : "/login", { replace: true });
  };

  const handleSignin = async (event: FormEvent) => {
    event.preventDefault();
    setSigninError(null);
    if (!signinEmail.trim() || !signinPassword) {
      setSigninError("Enter your email address and password.");
      return;
    }
    setSigninSubmitting(true);
    try {
      const signedIn = await login(signinEmail.trim(), signinPassword);
      navigate(ROLE_HOME[signedIn.role], { replace: true });
    } catch (err) {
      setSigninError(getApiErrorMessage(err, "Sign in failed."));
    } finally {
      setSigninSubmitting(false);
    }
  };

  const handleDemoUse = async (demoEmail: string, demoPassword: string) => {
    setSigninError(null);
    setMode("signin");
    if (window.location.pathname !== "/login") navigate("/login", { replace: true });
    setSigninEmail(demoEmail);
    setSigninPassword(demoPassword);
    setDemoBanner(`Loaded ${demoEmail} for demo sign-in.`);
    setDemoBusy(demoEmail);
    setSigninSubmitting(true);
    try {
      const signedIn = await login(demoEmail, demoPassword);
      navigate(ROLE_HOME[signedIn.role], { replace: true });
    } catch (err) {
      setSigninError(
        getApiErrorMessage(err, "Demo sign in failed. Run `flask --app app seed-demo` on the backend first."),
      );
    } finally {
      setSigninSubmitting(false);
      setDemoBusy(null);
    }
  };

  const validateSignup = (): boolean => {
    const next: FieldErrors = {};
    if (fullName.trim().length < 2) next.full_name = "Enter your full name.";
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(signupEmail.trim())) next.email = "Enter a valid email address.";
    if (signupPassword.length < 8) next.password = "Use at least 8 characters.";
    else if (!/[A-Za-z]/.test(signupPassword) || !/\d/.test(signupPassword))
      next.password = "Include at least one letter and one number.";
    if (confirm !== signupPassword) next.confirm = "Passwords do not match.";
    setErrors(next);
    return Object.keys(next).length === 0;
  };

  const handleSignup = async (event: FormEvent) => {
    event.preventDefault();
    setSignupError(null);
    if (!validateSignup()) return;
    setSignupSubmitting(true);
    try {
      await register({
        email: signupEmail.trim(),
        password: signupPassword,
        full_name: fullName.trim(),
      });
      success("Account created. Welcome to Sarvya.");
      navigate("/citizen", { replace: true });
    } catch (err) {
      setSignupError(getApiErrorMessage(err, "Could not create the account."));
    } finally {
      setSignupSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col bg-light-surface text-light-on-surface font-body antialiased">
      {/* Top bar */}
      <header className="sticky top-0 z-30 w-full bg-light-surface-container-lowest border-b border-light-outline-variant">
        <div className="max-w-7xl mx-auto px-gutter-lg py-gutter-sm flex items-center justify-between gap-gutter-md">
          <Link
            to="/"
            className="flex items-center gap-gutter-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary rounded-md"
          >
            <LogoMark className="h-9 w-9" />
            <div className="flex items-center gap-gutter-sm">
              <span data-design-text-token="title-md" className="font-headline text-title-md text-light-on-surface">
                Sarvya
              </span>
              <span
                data-design-text-token="mono-sm"
                className="hidden sm:inline-flex font-mono text-mono-sm px-2 py-0.5 rounded bg-light-secondary-container text-light-on-secondary-container"
              >
                CIVIC AI
              </span>
            </div>
          </Link>

          <Link
            to="/"
            className="inline-flex items-center justify-center gap-2 px-4 py-2 rounded-full bg-light-surface-container-lowest text-light-on-surface border border-light-outline-variant font-body text-label-lg shadow-sm transition-colors duration-state-change ease-state-change hover:bg-light-surface-container-low focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary"
          >
            <span className="material-symbols-outlined text-body-md" aria-hidden="true">
              arrow_back
            </span>
            <span data-design-text-token="label-lg">Back to home</span>
          </Link>
        </div>
      </header>

      {/* Main asymmetric split */}
      <main className="flex-1 w-full max-w-6xl mx-auto px-gutter-md sm:px-gutter-lg py-gutter-md lg:py-gutter-lg flex items-center">
        <div className="w-full grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-stretch">
          {/* Left dark brand panel (second on mobile) */}
          <section className="order-2 lg:order-1 lg:col-span-5 rounded-lg bg-light-primary text-light-on-primary p-gutter-lg sm:p-gutter-xl shadow-md flex flex-col justify-between gap-gutter-lg">
            <div className="flex flex-col gap-gutter-sm">
              <div className="inline-flex items-center gap-gutter-sm self-start px-3 py-1 rounded-full bg-light-primary-container text-light-on-primary-container">
                <span className="material-symbols-outlined text-body-md text-light-on-tertiary-container" aria-hidden="true">
                  radar
                </span>
                <span data-design-text-token="label-sm" className="font-label text-label-sm uppercase">
                  ROAD INFRASTRUCTURE INTELLIGENCE
                </span>
              </div>

              <h1 data-design-text-token="headline-lg" className="font-headline text-headline-lg text-light-on-primary text-balance">
                Access your Sarvya{" "}
                <span className="inline-block px-2 py-0.5 rounded bg-warning-container text-on-warning-container">
                  workspace.
                </span>
              </h1>

              <p data-design-text-token="body-md" className="font-body text-body-md text-light-on-primary-container text-pretty">
                Role-specific access keeps citizen reporting, authority case review, and system administration separate.
              </p>
            </div>

            {/* Demo accounts */}
            <div className="flex flex-col gap-gutter-sm">
              <div className="flex items-center justify-between gap-gutter-sm">
                <span data-design-text-token="label-sm" className="font-label text-label-sm uppercase text-light-on-tertiary-container">
                  DEMO ACCOUNTS
                </span>
                <span data-design-text-token="mono-sm" className="font-mono text-mono-sm text-light-on-primary-container">
                            Demo accounts
                </span>
              </div>

              <div className="flex flex-col gap-gutter-sm">
                {DEMO_ACCOUNTS.map((account) => (
                  <div
                    key={account.email}
                    className="rounded-md bg-light-primary-container border border-light-on-primary-container p-gutter-sm sm:p-gutter-md flex items-center justify-between gap-gutter-sm"
                  >
                    <div className="flex flex-col gap-gutter-xs min-w-0">
                      <div className="flex items-center gap-gutter-sm">
                        <span data-design-text-token="title-md" className="font-title text-title-md text-light-on-primary">
                          {account.label}
                        </span>
                        <span
                          data-design-text-token="mono-sm"
                          className="font-mono text-mono-sm px-2 py-0.5 rounded border border-light-on-primary-container text-light-on-primary-container"
                        >
                          {ROLE_TAGS[account.role] ?? account.role.toUpperCase()}
                        </span>
                      </div>
                      <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-primary-container">
                        {account.description}
                      </span>
                      <span
                        data-design-text-token="mono-sm"
                        className="font-mono text-mono-sm text-light-on-tertiary-container tabular-nums truncate"
                      >
                        {account.email} · {account.password}
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleDemoUse(account.email, account.password)}
                      disabled={signinSubmitting}
                      className="shrink-0 px-3.5 py-1.5 rounded-full bg-light-on-primary text-light-primary font-label text-label-sm transition-colors duration-state-change ease-state-change hover:bg-warning-container hover:text-on-warning-container focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-on-primary disabled:opacity-60 disabled:cursor-not-allowed"
                    >
                      {demoBusy === account.email && signinSubmitting ? <Spinner className="h-4 w-4" /> : "Use"}
                    </button>
                  </div>
                ))}
              </div>

              <p data-design-text-token="label-sm" className="font-label text-label-sm text-light-on-primary-container">
                Authority and administrator accounts are created by a platform administrator. They cannot be self-registered.
              </p>
            </div>
          </section>

          {/* Right form card (first on mobile) */}
          <section className="order-1 lg:order-2 lg:col-span-7 flex flex-col justify-center">
            <div className="relative sm:p-gutter-xs">
              <div
                className="hidden sm:block absolute inset-0 translate-x-2 translate-y-2 rounded-lg bg-light-secondary-container"
                aria-hidden="true"
              />
              <div className="relative rounded-lg bg-light-surface-container-lowest border border-light-outline-variant p-gutter-lg sm:p-gutter-xl shadow-md flex flex-col gap-gutter-md">
                {/* Mode switcher */}
                <div className="flex items-center justify-between gap-gutter-sm pb-gutter-md border-b border-light-outline-variant">
                  <div
                    className="inline-flex items-center gap-gutter-xs p-1 rounded-full bg-light-surface-container-low border border-light-outline-variant max-w-full"
                    role="tablist"
                    aria-label="Authentication mode"
                  >
                    <button
                      type="button"
                      role="tab"
                      aria-selected={mode === "signin"}
                      onClick={() => switchMode("signin")}
                      className={`px-3 sm:px-4 py-1.5 rounded-full font-body text-label-sm sm:text-label-lg transition-colors duration-state-change ease-state-change ${
                        mode === "signin"
                          ? "bg-light-primary text-light-on-primary"
                          : "text-light-on-surface-variant hover:text-light-on-surface"
                      }`}
                    >
                      Sign in
                    </button>
                    <button
                      type="button"
                      role="tab"
                      aria-selected={mode === "signup"}
                      onClick={() => switchMode("signup")}
                      className={`px-3 sm:px-4 py-1.5 rounded-full font-body text-label-sm sm:text-label-lg transition-colors duration-state-change ease-state-change ${
                        mode === "signup"
                          ? "bg-light-primary text-light-on-primary"
                          : "text-light-on-surface-variant hover:text-light-on-surface"
                      }`}
                    >
                      Create citizen account
                    </button>
                  </div>
                  <span data-design-text-token="mono-sm" className="hidden md:inline font-mono text-mono-sm text-light-on-surface-variant shrink-0">
                    Session protected
                  </span>
                </div>

                {mode === "signin" ? (
                  <div className="flex flex-col gap-gutter-md">
                    <div className="flex flex-col gap-gutter-xs">
                      <h2 data-design-text-token="headline-lg" className="font-headline text-headline-lg text-light-on-surface">
                        Sign in to Sarvya
                      </h2>
                      <p data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                        Use the email address and password for your account, or select a demo role.
                      </p>
                    </div>

                    {signinError && (
                      <div
                        role="alert"
                        className="rounded-md bg-light-error-container text-light-on-error-container px-4 py-2.5 flex items-center gap-gutter-sm text-body-md"
                      >
                        <span className="material-symbols-outlined text-body-md shrink-0" aria-hidden="true">
                          error
                        </span>
                        <span data-design-text-token="body-md" className="font-body text-body-md">
                          {signinError}
                        </span>
                      </div>
                    )}

                    <form onSubmit={handleSignin} className="flex flex-col gap-gutter-md" noValidate>
                      <div className="flex flex-col gap-gutter-xs">
                        <label htmlFor="signin-email" data-design-text-token="label-lg" className={labelClass}>
                          Email address <span className="text-light-error">*</span>
                        </label>
                        <input
                          id="signin-email"
                          type="email"
                          required
                          autoComplete="email"
                          placeholder="citizen@pavexa.demo"
                          value={signinEmail}
                          onChange={(event) => setSigninEmail(event.target.value)}
                          className={fieldClass}
                        />
                      </div>

                      <div className="flex flex-col gap-gutter-xs">
                        <label htmlFor="signin-password" data-design-text-token="label-lg" className={labelClass}>
                          Password <span className="text-light-error">*</span>
                        </label>
                        <div className="relative flex items-center">
                          <input
                            id="signin-password"
                            type={showSigninPassword ? "text" : "password"}
                            required
                            autoComplete="current-password"
                            placeholder="Enter your password"
                            value={signinPassword}
                            onChange={(event) => setSigninPassword(event.target.value)}
                            className={`${fieldClass} pr-12`}
                          />
                          <button
                            type="button"
                            aria-label={showSigninPassword ? "Hide password" : "Show password"}
                            onClick={() => setShowSigninPassword((prev) => !prev)}
                            className="absolute right-3 text-light-on-surface-variant hover:text-light-on-surface p-1 rounded-full"
                          >
                            <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                              {showSigninPassword ? "visibility_off" : "visibility"}
                            </span>
                          </button>
                        </div>
                      </div>

                      {demoBanner && (
                        <div className="rounded-md bg-success-container text-on-success-container px-4 py-2.5 flex items-center gap-gutter-sm">
                          <span className="material-symbols-outlined text-body-md" aria-hidden="true">
                            check_circle
                          </span>
                          <span data-design-text-token="body-md" className="font-body text-body-md">
                            {demoBanner}
                          </span>
                        </div>
                      )}

                      <button
                        type="submit"
                        disabled={signinSubmitting}
                        className="w-full inline-flex items-center justify-center gap-2 px-5 py-3 rounded-full bg-light-primary text-light-on-primary font-body text-label-lg transition-colors duration-state-change ease-state-change hover:bg-light-primary-container focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary focus-visible:ring-offset-2 disabled:opacity-60 disabled:cursor-not-allowed"
                      >
                        {signinSubmitting && <Spinner className="h-4 w-4" />}
                        <span data-design-text-token="label-lg">Sign in</span>
                        <span className="material-symbols-outlined text-body-md" aria-hidden="true">
                          arrow_forward
                        </span>
                      </button>
                    </form>

                    <div className="flex flex-wrap items-center justify-between gap-gutter-sm pt-gutter-md border-t border-light-outline-variant">
                      <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                        New citizen?{" "}
                        <button
                          type="button"
                          onClick={() => switchMode("signup")}
                          className="font-label text-label-lg text-light-primary underline hover:text-light-primary-container"
                        >
                          Create an account
                        </button>
                      </span>
                      <span data-design-text-token="mono-sm" className="font-mono text-mono-sm text-light-on-surface-variant">
                        Citizens self-register
                      </span>
                    </div>
                  </div>
                ) : (
                  <div className="flex flex-col gap-gutter-lg">
                    <div className="flex flex-col gap-gutter-xs">
                      <h2 data-design-text-token="headline-lg" className="font-headline text-headline-lg text-light-on-surface">
                        Create citizen account
                      </h2>
                      <p data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                        Register to submit geotagged road-damage photos and track linked repair cases.
                      </p>
                    </div>

                    {signupError && (
                      <div
                        role="alert"
                        className="rounded-md bg-light-error-container text-light-on-error-container px-4 py-2.5 flex items-center gap-gutter-sm"
                      >
                        <span className="material-symbols-outlined text-body-md shrink-0" aria-hidden="true">
                          error
                        </span>
                        <span data-design-text-token="body-md" className="font-body text-body-md">
                          {signupError}
                        </span>
                      </div>
                    )}

                    <form onSubmit={handleSignup} className="flex flex-col gap-gutter-md" noValidate>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
                        <div className="flex flex-col gap-gutter-xs">
                          <label htmlFor="signup-name" data-design-text-token="label-lg" className={labelClass}>
                            Full name <span className="text-light-error">*</span>
                          </label>
                          <input
                            id="signup-name"
                            type="text"
                            required
                            autoComplete="name"
                            placeholder="Aarav Mehta"
                            value={fullName}
                            onChange={(event) => setFullName(event.target.value)}
                            aria-invalid={errors.full_name ? true : undefined}
                            className={`${fieldClass} ${errors.full_name ? "border-light-error" : ""}`}
                          />
                          {errors.full_name && <p className="text-xs font-medium text-light-error">{errors.full_name}</p>}
                        </div>

                        <div className="flex flex-col gap-gutter-xs">
                          <label htmlFor="signup-ward" data-design-text-token="label-lg" className={labelClass}>
                            Locality / Ward
                          </label>
                          <input
                            id="signup-ward"
                            type="text"
                            placeholder="Ward 14 · Indiranagar"
                            value={ward}
                            onChange={(event) => setWard(event.target.value)}
                            className={fieldClass}
                          />
                        </div>
                      </div>

                      <div className="flex flex-col gap-gutter-xs">
                        <label htmlFor="signup-email" data-design-text-token="label-lg" className={labelClass}>
                          Email address <span className="text-light-error">*</span>
                        </label>
                        <input
                          id="signup-email"
                          type="email"
                          required
                          autoComplete="email"
                          placeholder="aarav.mehta@sarvya.civic"
                          value={signupEmail}
                          onChange={(event) => setSignupEmail(event.target.value)}
                          aria-invalid={errors.email ? true : undefined}
                          className={`${fieldClass} ${errors.email ? "border-light-error" : ""}`}
                        />
                        {errors.email && <p className="text-xs font-medium text-light-error">{errors.email}</p>}
                      </div>

                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
                        <div className="flex flex-col gap-gutter-xs">
                          <label htmlFor="signup-password" data-design-text-token="label-lg" className={labelClass}>
                            Password <span className="text-light-error">*</span>
                          </label>
                          <input
                            id="signup-password"
                            type="password"
                            required
                            autoComplete="new-password"
                            placeholder="Create a password"
                            value={signupPassword}
                            onChange={(event) => setSignupPassword(event.target.value)}
                            aria-invalid={errors.password ? true : undefined}
                            className={`${fieldClass} ${errors.password ? "border-light-error" : ""}`}
                          />
                          {errors.password ? (
                            <p className="text-xs font-medium text-light-error">{errors.password}</p>
                          ) : (
                            <p className="text-xs text-light-on-surface-variant">At least 8 characters with one letter and one number.</p>
                          )}
                        </div>

                        <div className="flex flex-col gap-gutter-xs">
                          <label htmlFor="signup-confirm" data-design-text-token="label-lg" className={labelClass}>
                            Confirm password <span className="text-light-error">*</span>
                          </label>
                          <input
                            id="signup-confirm"
                            type="password"
                            required
                            autoComplete="new-password"
                            placeholder="Repeat password"
                            value={confirm}
                            onChange={(event) => setConfirm(event.target.value)}
                            aria-invalid={errors.confirm ? true : undefined}
                            className={`${fieldClass} ${errors.confirm ? "border-light-error" : ""}`}
                          />
                          {errors.confirm && <p className="text-xs font-medium text-light-error">{errors.confirm}</p>}
                        </div>
                      </div>

                      <button
                        type="submit"
                        disabled={signupSubmitting}
                        className="w-full inline-flex items-center justify-center gap-2 px-5 py-3 rounded-full bg-light-primary text-light-on-primary font-body text-label-lg transition-colors duration-state-change ease-state-change hover:bg-light-primary-container focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary focus-visible:ring-offset-2 disabled:opacity-60 disabled:cursor-not-allowed"
                      >
                        {signupSubmitting && <Spinner className="h-4 w-4" />}
                        <span data-design-text-token="label-lg">Create citizen account</span>
                        <span className="material-symbols-outlined text-body-md" aria-hidden="true">
                          person_add
                        </span>
                      </button>
                    </form>

                    <div className="flex flex-wrap items-center justify-between gap-gutter-sm pt-gutter-md border-t border-light-outline-variant">
                      <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                        Already registered?{" "}
                        <button
                          type="button"
                          onClick={() => switchMode("signin")}
                          className="font-label text-label-lg text-light-primary underline hover:text-light-primary-container"
                        >
                          Sign in
                        </button>
                      </span>
                      <span data-design-text-token="mono-sm" className="font-mono text-mono-sm text-light-on-surface-variant">
                        Citizen role only
                      </span>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </section>
        </div>
      </main>

      {/* Footer */}
      <footer className="w-full border-t border-light-outline-variant bg-light-surface-container-lowest">
        <div className="max-w-7xl mx-auto px-gutter-lg py-gutter-md flex flex-wrap items-center justify-between gap-gutter-md">
          <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
            Sarvya · Road Infrastructure Intelligence Platform
          </span>
          <span data-design-text-token="mono-sm" className="font-mono text-mono-sm text-light-on-surface-variant">
            AI-assisted · Human-reviewed
          </span>
        </div>
      </footer>
    </div>
  );
}
