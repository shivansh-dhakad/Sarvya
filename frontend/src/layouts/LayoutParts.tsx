import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import type { ComponentType, SVGProps } from "react";
import {
  BellIcon,
  ClipboardIcon,
  HomeIcon,
  LogoMark,
  LogoutIcon,
  PlusIcon,
  UserIcon,
} from "../components/Icons";
import { useAuth } from "../hooks/useAuth";

export interface NavItem {
  to: string;
  label: string;
  icon: ComponentType<SVGProps<SVGSVGElement>>;
  end?: boolean;
}

export function AuthLayout() {
  return (
    <div className="flex min-h-screen flex-col bg-slate-50">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex h-16 w-full max-w-6xl items-center justify-between px-4 sm:px-6">
          <Link to="/" className="flex items-center gap-2.5">
            <LogoMark className="h-8 w-8" />
            <span className="text-lg font-semibold tracking-tight text-slate-900">Sarvya</span>
          </Link>
          <Link to="/" className="text-sm font-medium text-slate-600 hover:text-slate-900">
            Back to home
          </Link>
        </div>
      </header>
      <main className="flex flex-1 items-start justify-center px-4 py-10 sm:px-6 sm:py-16">
        <div className="w-full max-w-md">
          <Outlet />
        </div>
      </main>
      <footer className="border-t border-slate-200 bg-white py-5 text-center text-xs text-slate-500">
        Road Infrastructure Intelligence Platform
      </footer>
    </div>
  );
}

export function CitizenLayout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const handleSignOut = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  const items: (NavItem & { raised?: boolean })[] = [
    { to: "/citizen", label: "Home", icon: HomeIcon, end: true },
    { to: "/citizen/reports", label: "My reports", icon: ClipboardIcon },
    { to: "/citizen/report", label: "Report", icon: PlusIcon, raised: true },
    { to: "/citizen/notifications", label: "Alerts", icon: BellIcon },
    { to: "/citizen/profile", label: "Profile", icon: UserIcon },
  ];

  return (
    <div className="flex min-h-screen flex-col bg-slate-50">
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex h-14 w-full max-w-3xl items-center justify-between gap-3 px-4">
          <Link to="/citizen" className="flex items-center gap-2">
            <LogoMark className="h-7 w-7" />
            <div className="leading-tight">
              <p className="text-sm font-semibold tracking-tight text-slate-900">Sarvya</p>
              <p className="text-[11px] text-slate-500">Citizen portal</p>
            </div>
          </Link>
          <div className="flex items-center gap-2">
            <span className="hidden max-w-[160px] truncate text-sm text-slate-600 sm:inline">{user?.full_name}</span>
            <span className="flex h-8 w-8 items-center justify-center rounded-full bg-brand-50 text-xs font-semibold text-brand-800">
              {(user?.full_name ?? "?").slice(0, 1).toUpperCase()}
            </span>
            <button
              type="button"
              onClick={handleSignOut}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg px-2 text-xs font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900"
              aria-label="Sign out"
            >
              <LogoutIcon className="h-4 w-4" />
              <span className="hidden sm:inline">Sign out</span>
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-3xl flex-1 px-4 pb-28 pt-5 sm:px-6">
        <Outlet />
      </main>

      <nav
        className="fixed inset-x-0 bottom-0 z-30 border-t border-slate-200 bg-white/95 pb-[env(safe-area-inset-bottom)] backdrop-blur"
        aria-label="Citizen navigation"
      >
        <div className="mx-auto flex max-w-3xl items-end justify-around px-1.5 pb-1.5 pt-1">
          {items.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `flex min-w-[56px] flex-col items-center gap-0.5 rounded-lg px-2 py-1.5 text-[11px] font-medium transition-colors ${
                    item.raised
                      ? "-mt-6"
                      : isActive
                        ? "text-brand-700"
                        : "text-slate-500 hover:text-slate-800"
                  }`
                }
              >
                {({ isActive }) => (
                  <>
                    {item.raised ? (
                      <span className="flex h-12 w-12 items-center justify-center rounded-full bg-brand-700 text-white shadow-panel">
                        <Icon className="h-6 w-6" />
                      </span>
                    ) : (
                      <Icon className={`h-5 w-5 ${isActive ? "text-brand-700" : ""}`} />
                    )}
                    <span className={item.raised ? "text-brand-800" : ""}>{item.label}</span>
                  </>
                )}
              </NavLink>
            );
          })}
        </div>
      </nav>
    </div>
  );
}

export function DashboardLayout({ roleLabel, navItems }: { roleLabel: string; navItems: NavItem[] }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const handleSignOut = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  return (
    <div className="min-h-screen bg-slate-50 lg:flex">
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-64 flex-col border-r border-slate-200 bg-white lg:flex">
        <div className="flex h-16 items-center gap-2.5 border-b border-slate-100 px-5">
          <LogoMark className="h-8 w-8" />
          <div className="leading-tight">
            <p className="text-base font-semibold tracking-tight text-slate-900">Sarvya</p>
            <p className="text-[11px] font-medium uppercase tracking-wide text-slate-500">{roleLabel}</p>
          </div>
        </div>
        <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4" aria-label={`${roleLabel} navigation`}>
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors ${
                    isActive
                      ? "bg-brand-50 font-semibold text-brand-800"
                      : "font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                  }`
                }
              >
                <Icon className="h-[18px] w-[18px] shrink-0" />
                {item.label}
              </NavLink>
            );
          })}
        </nav>
        <div className="border-t border-slate-100 p-4">
          <div className="mb-3 flex items-center gap-3">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-slate-100 text-xs font-semibold text-slate-700">
              {(user?.full_name ?? "?").slice(0, 1).toUpperCase()}
            </span>
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold text-slate-900">{user?.full_name}</p>
              <p className="truncate text-xs text-slate-500">{user?.email}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleSignOut}
            className="inline-flex h-9 w-full items-center justify-center gap-2 rounded-lg border border-slate-300 bg-white text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <LogoutIcon className="h-4 w-4" />
            Sign out
          </button>
        </div>
      </aside>

      <div className="min-w-0 flex-1 lg:pl-64">
        <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur lg:hidden">
          <div className="flex h-14 items-center justify-between px-4">
            <Link to="/" className="flex items-center gap-2">
              <LogoMark className="h-7 w-7" />
              <span className="text-sm font-semibold text-slate-900">Sarvya</span>
              <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-slate-600">
                {roleLabel}
              </span>
            </Link>
            <button
              type="button"
              onClick={handleSignOut}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg px-2 text-xs font-medium text-slate-600 hover:bg-slate-100"
            >
              <LogoutIcon className="h-4 w-4" />
              Sign out
            </button>
          </div>
          <nav className="flex gap-1 overflow-x-auto border-t border-slate-100 px-2 py-1.5" aria-label={`${roleLabel} navigation`}>
            {navItems.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    `flex shrink-0 items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium ${
                      isActive ? "bg-brand-50 text-brand-800" : "text-slate-600 hover:bg-slate-100"
                    }`
                  }
                >
                  <Icon className="h-4 w-4" />
                  {item.label}
                </NavLink>
              );
            })}
          </nav>
        </header>

        <main className="page-container">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
