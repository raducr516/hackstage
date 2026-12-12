import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

/**
 * Stare goală lizibilă de la 2 metri pe proiector: pictogramă discretă, mesaj clar și opțional acțiune.
 * Varianta `compact` e pentru panourile din Montaj; varianta implicită e pentru secțiuni mari.
 */
export function EmptyState({
  icon,
  title,
  description,
  action,
  compact = false,
  testId,
  className,
}: {
  icon?: ReactNode;
  title: string;
  description?: string;
  action?: ReactNode;
  compact?: boolean;
  testId?: string;
  className?: string;
}) {
  return (
    <div
      data-testid={testId}
      className={cn(
        "flex flex-col items-center justify-center text-center",
        compact ? "min-h-28 gap-1.5 px-4 py-5" : "min-h-40 gap-2.5 rounded-lg border border-rule bg-panel px-6 py-8",
        className,
      )}
    >
      {icon && (
        <div className={cn("text-ink-muted", compact ? "mb-0.5" : "mb-1")}>
          {icon}
        </div>
      )}
      <p className={cn("font-bold text-ink-soft", compact ? "text-[14px]" : "text-base")}>
        {title}
      </p>
      {description && (
        <p className={cn("max-w-md leading-snug text-ink-muted", compact ? "text-[13px]" : "text-sm")}>
          {description}
        </p>
      )}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}
