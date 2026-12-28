import { useEffect, useState, type ComponentType, type SVGProps } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  BellIcon,
  ClipboardIcon,
  HomeIcon,
  LogoMark,
  LogoutIcon,
  PlusIcon,
  UserIcon,
} from "../components/Icons";
import { LanguageToggle } from "../components/citizen/LanguageToggle";
import { PageTransition } from "../components/ui/PageTransition";
import { useAuth } from "../hooks/useAuth";
import { useTranslation } from "../i18n/I18nContext";
import { notificationsService } from "../services/notifications.service";

export interface NavItem {
  to: string;
  label: string;
  icon: ComponentType<SVGProps<SVGSVGElement>>;
  end?: boolean;
  badge?: number;
}

export function AuthLayout() {
  return (
    <div className="flex min-h-screen flex-col bg-light-surface text-light-on-surface font-body antialiased">
      <header className="sticky top-0 z-30 border-b border-light-outline-variant bg-light-surface-container-lowest">
        <div className="mx-auto flex h-16 w-full max-w-7xl items-center justify-between px-4 sm:px-6">
          <Link to="/" className="flex items-center gap-2.5">
            <LogoMark className="h-8 w-8" />
            <div className="flex items-center gap-2">
              <span className="font-headline text-lg tracking-tight text-light-on-surface">Sarvya</span>
              <span className="hidden sm:inline-flex font-mono text-mono-sm px-2 py-0.5 rounded bg-light-secondary-container text-light-on-secondary-container">
                CIVIC AI
              </span>
            </div>
          </Link>
          <Link
            to="/"
            className="inline-flex items-center rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-4 py-1.5 text-sm font-semibold text-light-on-surface hover:bg-light-surface-container-low"
          >
            Back to home
          </Link>
        </div>
      </header>
      <main className="flex flex-1 items-start justify-center px-4 py-10 sm:px-6 sm:py-16">
        <PageTransition className="w-full max-w-md">
          <Outlet />
        </PageTransition>
      </main>
      <footer className="border-t border-light-outline-variant bg-light-surface-container-lowest py-5 text-center text-xs text-light-on-surface-variant">
        Sarvya · Road Infrastructure Intelligence Platform
      </footer>
    </div>
  );
}

export function CitizenLayout() {
  const { user, logout } = useAuth();
  const { dict, setLanguage, language } = useTranslation();
  const navigate = useNavigate();
  const [unreadCount, setUnreadCount] = useState(0);
  const [isOnline, setIsOnline] = useState(typeof navigator === "undefined" ? true : navigator.onLine);

  // Sync user's preferred language from profile when first loaded.
  useEffect(() => {
    const preferred = user?.profile?.preferred_language;
    if ((preferred === "hi" || preferred === "en") && !localStorage.getItem("pavexa.language") && preferred !== language) {
      setLanguage(preferred);
    }
  }, [user, language, setLanguage]);

  // Lightweight unread notification badge polling for the citizen nav.
  useEffect(() => {
    let active = true;
    const fetchCount = () => {
      notificationsService
        .unreadCount()
        .then((count) => {
          if (active) setUnreadCount(count);
        })
        .catch(() => {
          // Ignore transient offline errors.
        });
    };
    fetchCount();
    const timer = window.setInterval(fetchCount, 30000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  useEffect(() => {
    const handleOnline = () => setIsOnline(true);
    const handleOffline = () => setIsOnline(false);
    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);
    return () => {
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
    };
  }, []);

  const handleSignOut = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  const items: (NavItem & { raised?: boolean; badge?: number })[] = [
    { to: "/citizen", label: dict.nav.home, icon: HomeIcon, end: true },
    { to: "/citizen/reports", label: dict.nav.reports, icon: ClipboardIcon },
    { to: "/citizen/report", label: dict.nav.report, icon: PlusIcon, raised: true },
    { to: "/citizen/notifications", label: dict.nav.alerts, icon: BellIcon, badge: unreadCount },
    { to: "/citizen/profile", label: dict.nav.profile, icon: UserIcon },
  ];

  return (
    <div className="flex min-h-screen flex-col bg-light-surface text-light-on-surface font-body">
      <header className="sticky top-0 z-30 border-b border-light-outline-variant bg-light-surface-container-lowest">
        <div className="mx-auto flex h-16 w-full max-w-6xl items-center justify-between gap-3 px-4 sm:px-6">
          <div className="flex items-center gap-6">
            <Link to="/citizen" className="flex items-center gap-2.5">
              <LogoMark className="h-8 w-8" />
              <div className="leading-tight">
                <div className="flex items-center gap-2">
                  <p className="font-headline text-base tracking-tight text-light-on-surface">{dict.brand.name}</p>
                  <span className="hidden sm:inline-flex font-mono text-[10px] px-1.5 py-0.5 rounded bg-light-secondary-container text-light-on-secondary-container">
                    CIVIC AI
                  </span>
                </div>
                <p className="text-[11px] text-light-on-surface-variant">{dict.brand.citizenPortal}</p>
              </div>
            </Link>

            <nav className="hidden items-center gap-1 rounded-full border border-light-outline-variant bg-light-surface-container-low p-1 md:flex" aria-label="Citizen desktop navigation">
              {items.filter((i) => !i.raised).map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    `inline-flex h-8 items-center gap-1.5 rounded-full px-3.5 text-xs font-semibold transition-colors ${
                      isActive ? "bg-light-surface-container-lowest text-light-on-surface shadow-sm" : "text-light-on-surface-variant hover:text-light-on-surface"
                    }`
                  }
                >
                  {item.label}
                  {item.badge && item.badge > 0 ? (
                    <span className="ml-0.5 rounded-full bg-light-primary px-1.5 py-0.5 text-[10px] font-semibold leading-none text-light-on-primary">
                      {item.badge > 99 ? "99+" : item.badge}
                    </span>
                  ) : null}
                </NavLink>
              ))}
            </nav>
          </div>

          <div className="flex items-center gap-2">
            <LanguageToggle />
            <Link
              to="/citizen/report"
              className="hidden h-9 items-center gap-1.5 rounded-full bg-light-primary px-4 text-xs font-semibold text-light-on-primary hover:bg-light-primary-container md:inline-flex"
            >
              <PlusIcon className="h-4 w-4" />
              {dict.nav.report}
            </Link>
            <Link
              to="/citizen/profile"
              aria-label={dict.nav.profile}
              className="flex h-8 w-8 items-center justify-center rounded-full bg-light-secondary-container font-label text-label-sm text-light-on-secondary-container"
            >
              {(user?.full_name ?? "?").slice(0, 1).toUpperCase()}
            </Link>
            <button
              type="button"
              onClick={handleSignOut}
              className="inline-flex h-8 w-8 items-center justify-center rounded-full text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface"
              aria-label={dict.nav.signOut}
            >
              <LogoutIcon className="h-4 w-4" />
            </button>
          </div>
        </div>
      </header>

      {!isOnline && (
        <div
          role="status"
          className="border-b border-amber-200 bg-amber-50 px-4 py-2 text-center text-xs font-medium text-amber-900"
        >
          {dict.common.offlineNotice}
        </div>
      )}

      <main className="mx-auto w-full max-w-5xl flex-1 px-4 pb-28 pt-5 sm:px-6 md:pb-12 md:pt-6">
        <PageTransition>
          <Outlet />
        </PageTransition>
      </main>

      <nav
        className="fixed inset-x-0 bottom-0 z-30 border-t border-light-outline-variant bg-light-surface-container-lowest pb-[env(safe-area-inset-bottom)] md:hidden"
        aria-label="Citizen navigation"
      >
        <div className="mx-auto flex max-w-lg items-end justify-around px-1 pb-1.5 pt-1">
          {items.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `relative flex min-h-[48px] min-w-[58px] flex-col items-center justify-center gap-0.5 rounded-lg px-2 py-1 font-label text-label-sm transition-colors ${
                    item.raised
                      ? "-mt-4"
                      : isActive
                        ? "text-light-primary"
                        : "text-light-on-surface-variant hover:text-light-on-surface"
                  }`
                }
              >
                {({ isActive }) => (
                  <>
                    {item.raised ? (
                      <span className="flex h-11 w-11 items-center justify-center rounded-full bg-light-primary text-light-on-primary shadow-md">
                        <Icon className="h-5 w-5" />
                      </span>
                    ) : (
                      <span className="relative">
                        <Icon className={`h-5 w-5 ${isActive ? "text-light-primary" : ""}`} />
                        {item.badge && item.badge > 0 ? (
                          <span className="absolute -right-2 -top-1.5 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-light-tertiary-container px-1 font-mono text-[10px] font-medium text-light-on-primary">
                            {item.badge > 9 ? "9+" : item.badge}
                          </span>
                        ) : null}
                      </span>
                    )}
                    <span className={item.raised ? "text-light-on-surface" : ""}>{item.label}</span>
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

export function DashboardLayout({
  roleLabel,
  navItems,
  live = false,
}: {
  roleLabel: string;
  navItems: NavItem[];
  live?: boolean;
}) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const isActiveNav = (to: string, end?: boolean) =>
    end ? location.pathname === to : location.pathname === to || location.pathname.startsWith(`${to}/`);

  const handleSignOut = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  return (
    <div className="min-h-screen bg-light-surface text-light-on-surface font-body lg:flex">
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-64 flex-col border-r border-light-outline-variant bg-light-surface-container-lowest lg:flex">
        <div className="flex h-16 items-center gap-2.5 border-b border-light-outline-variant/60 px-5">
          <LogoMark className="h-8 w-8" />
          <div className="leading-tight">
            <div className="flex items-center gap-1.5">
              <p className="font-headline text-base tracking-tight text-light-on-surface">Sarvya</p>
              <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-light-secondary-container text-light-on-secondary-container">
                CIVIC AI
              </span>
            </div>
            <p className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wide text-light-on-surface-variant">
              {roleLabel}
              {live && (
                <span className="inline-flex items-center gap-1 text-[10px] font-semibold normal-case tracking-normal text-brand-600">
                  <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" aria-hidden="true" />
                  Live
                </span>
              )}
            </p>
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
                  `flex items-center gap-3 rounded-full px-3.5 py-2 text-sm transition-colors ${
                    isActive
                      ? "bg-light-primary text-light-on-primary font-semibold shadow-sm"
                      : "font-medium text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface"
                  }`
                }
              >
                <Icon className="h-[18px] w-[18px] shrink-0" />
                <span className="flex-1">{item.label}</span>
                {item.badge && item.badge > 0 ? (
                  <span
                    className={`rounded-full px-1.5 py-0.5 text-[10px] font-semibold leading-none ${
                      isActiveNav(item.to, item.end) ? "bg-white/20 text-white" : "bg-light-secondary-container text-light-on-surface"
                    }`}
                  >
                    {item.badge > 99 ? "99+" : item.badge}
                  </span>
                ) : null}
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
          <nav className="flex flex-wrap gap-1 border-t border-slate-100 px-2 py-1.5" aria-label={`${roleLabel} navigation`}>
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
                  {item.badge && item.badge > 0 ? (
                    <span className="rounded-full bg-light-secondary-container px-1.5 py-0.5 text-[10px] font-semibold leading-none text-light-on-surface">
                      {item.badge > 99 ? "99+" : item.badge}
                    </span>
                  ) : null}
                </NavLink>
              );
            })}
          </nav>
        </header>

        <main className="page-container">
          <PageTransition>
            <Outlet />
          </PageTransition>
        </main>
      </div>
    </div>
  );
}
