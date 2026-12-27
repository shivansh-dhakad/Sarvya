import type { ReactNode } from "react";
import type { Tone } from "../../types";

const toneClasses: Record<Tone, string> = {
  neutral: "border-light-outline-variant bg-light-surface-container-low text-light-on-surface-variant",
  info: "border-light-outline-variant bg-light-secondary-container text-light-on-secondary-container",
  success: "border-emerald-200 bg-success-container text-on-success-container",
  warning: "border-amber-200 bg-warning-container text-on-warning-container",
  danger: "border-red-200 bg-light-error-container text-light-on-error-container",
  brand: "border-light-primary-container/30 bg-light-secondary-container text-light-primary",
};

export function Badge({
  tone = "neutral",
  children,
  className = "",
}: {
  tone?: Tone;
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-medium ${toneClasses[tone]} ${className}`}
    >
      {children}
    </span>
  );
}
