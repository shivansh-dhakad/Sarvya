import { Link } from "react-router-dom";
import { useAuth } from "../../hooks/useAuth";
import { ROLE_HOME } from "../../utils/constants";

export function ForbiddenPage() {
  const { user } = useAuth();
  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-slate-50 px-4 text-center">
      <p className="text-xs font-semibold uppercase tracking-[0.14em] text-brand-700">Access denied</p>
      <h1 className="mt-2 text-2xl font-semibold tracking-tight text-slate-900">You do not have access to this page</h1>
      <p className="mt-2 max-w-md text-sm text-slate-600">
        This area belongs to a different role. Use the button below to return to your own workspace.
      </p>
      <Link
        to={user ? ROLE_HOME[user.role] : "/login"}
        className="mt-6 inline-flex h-10 items-center rounded-lg bg-brand-700 px-5 text-sm font-medium text-white hover:bg-brand-800"
      >
        {user ? "Go to my workspace" : "Go to sign in"}
      </Link>
    </div>
  );
}

export function NotFoundPage() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-slate-50 px-4 text-center">
      <p className="text-xs font-semibold uppercase tracking-[0.14em] text-brand-700">404</p>
      <h1 className="mt-2 text-2xl font-semibold tracking-tight text-slate-900">Page not found</h1>
      <p className="mt-2 max-w-md text-sm text-slate-600">The page you requested does not exist or was moved.</p>
      <Link
        to="/"
        className="mt-6 inline-flex h-10 items-center rounded-lg bg-brand-700 px-5 text-sm font-medium text-white hover:bg-brand-800"
      >
        Back to home
      </Link>
    </div>
  );
}
