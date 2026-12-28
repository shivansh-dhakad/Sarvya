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
      className={`inline-flex items-center rounded-full border border-light-outline-variant bg-light-surface-container-low p-0.5 ${className}`}
      role="group"
      aria-label={dict.nav.language}
    >
      <button
        type="button"
        onClick={() => change("en")}
        aria-pressed={language === "en"}
        className={`min-h-[28px] rounded-full px-2 py-0.5 font-label text-label-sm transition-colors ${
          language === "en"
            ? "bg-light-surface-container-lowest text-light-on-surface shadow-sm"
            : "text-light-on-surface-variant hover:text-light-on-surface"
        }`}
      >
        EN
      </button>
      <button
        type="button"
        onClick={() => change("hi")}
        aria-pressed={language === "hi"}
        className={`min-h-[28px] rounded-full px-2 py-0.5 font-label text-label-sm transition-colors ${
          language === "hi"
            ? "bg-light-surface-container-lowest text-light-on-surface shadow-sm"
            : "text-light-on-surface-variant hover:text-light-on-surface"
        }`}
      >
        हि
      </button>
    </div>
  );
}
