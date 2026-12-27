import type { ReactNode } from "react";
import { CheckCircleIcon, InfoIcon, WarningIcon, XCircleIcon } from "../Icons";

type AlertTone = "error" | "success" | "warning" | "info";

const toneStyles: Record<AlertTone, string> = {
  error: "border-red-200 bg-red-50 text-red-800",
  success: "border-emerald-200 bg-emerald-50 text-emerald-800",
  warning: "border-amber-200 bg-amber-50 text-amber-800",
  info: "border-sky-200 bg-sky-50 text-sky-800",
};

function ToneIcon({ tone }: { tone: AlertTone }) {
  const className = "mt-0.5 h-4 w-4 shrink-0";
  if (tone === "error") return <XCircleIcon className={className} />;
  if (tone === "success") return <CheckCircleIcon className={className} />;
  if (tone === "warning") return <WarningIcon className={className} />;
  return <InfoIcon className={className} />;
}

export function Alert({
  tone = "info",
  children,
  className = "",
}: {
  tone?: AlertTone;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div role="alert" className={`flex items-start gap-2.5 rounded-lg border px-4 py-3 text-sm ${toneStyles[tone]} ${className}`}>
      <ToneIcon tone={tone} />
      <div className="min-w-0">{children}</div>
    </div>
  );
}
