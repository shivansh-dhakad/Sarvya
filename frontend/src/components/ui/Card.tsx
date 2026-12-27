import type { ReactNode } from "react";

export function Card({
  children,
  className = "",
  as: Tag = "div",
}: {
  children: ReactNode;
  className?: string;
  as?: "div" | "section" | "article";
}) {
  return <Tag className={`rounded-lg border border-light-outline-variant bg-light-surface-container-lowest shadow-sm ${className}`}>{children}</Tag>;
}

export function CardHeader({
  title,
  description,
  action,
  className = "",
}: {
  title: ReactNode;
  description?: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div className={`flex flex-wrap items-start justify-between gap-3 border-b border-light-outline-variant/60 px-5 py-4 ${className}`}>
      <div className="min-w-0">
        <h2 className="font-headline text-base font-normal text-light-on-surface">{title}</h2>
        {description && <p className="mt-0.5 text-sm text-light-on-surface-variant">{description}</p>}
      </div>
      {action && <div className="flex shrink-0 items-center gap-2">{action}</div>}
    </div>
  );
}

export function CardBody({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`px-5 py-4 ${className}`}>{children}</div>;
}
