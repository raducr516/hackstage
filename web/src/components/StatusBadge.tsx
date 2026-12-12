import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

export type Tone = "ok" | "warn" | "bad" | "accent" | "neutral";

const TONE: Record<Tone, string> = {
  ok: "bg-ok/15 text-ok ring-ok/35",
  warn: "bg-warn/15 text-warn ring-warn/35",
  bad: "bg-bad/15 text-bad ring-bad/35",
  accent: "bg-accent/15 text-accent ring-accent/35",
  neutral: "bg-white/5 text-ink-soft ring-white/20",
};

/** Singura insignă de stare din interfață: aceeași formă și opacitate pentru toate stările. */
export function StatusBadge({ tone, children, className, testId, title }: {
  tone: Tone; children: ReactNode; className?: string; testId?: string; title?: string;
}) {
  return (
    <span data-tone={tone} data-testid={testId} title={title}
      className={cn("tabular inline-flex shrink-0 items-center whitespace-nowrap rounded-sm px-2 py-1 text-[13px] font-bold leading-none ring-1 ring-inset", TONE[tone], className)}>
      {children}
    </span>
  );
}
