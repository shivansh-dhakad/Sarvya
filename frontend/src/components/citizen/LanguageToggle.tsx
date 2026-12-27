import { useTranslation, type AppLanguage } from "../../i18n/I18nContext";
import { useAuth } from "../../hooks/useAuth";
import { authService } from "../../services/auth.service";

export function LanguageToggle({ className = "" }: { className?: string }) {
  const { language, setLanguage, dict } = useTranslation();
  const { user, refreshUser } = useAuth();

  const change = (next: AppLanguage) => {
    if (next === language) return;
    setLanguage(next);
    if (user) {
      void authService
        .updateMe({ preferred_language: next })
        .then(() => refreshUser())
        .catch(() => {
          // Local switch still applies immediately even if offline.
        });
    }
  };

  return (
    <div
      className={`inline-flex items-center rounded-lg border border-slate-200 bg-slate-50 p-0.5 text-xs font-semibold ${className}`}
      role="group"
      aria-label={dict.nav.language}
    >
      <button
        type="button"
        onClick={() => change("en")}
        aria-pressed={language === "en"}
        className={`min-h-[32px] rounded-md px-2.5 transition-colors ${
          language === "en" ? "bg-white text-slate-900 shadow-sm" : "text-slate-500 hover:text-slate-800"
        }`}
      >
        EN
      </button>
      <button
        type="button"
        onClick={() => change("hi")}
        aria-pressed={language === "hi"}
        className={`min-h-[32px] rounded-md px-2.5 transition-colors ${
          language === "hi" ? "bg-white text-slate-900 shadow-sm" : "text-slate-500 hover:text-slate-800"
        }`}
      >
        हि
      </button>
    </div>
  );
}
