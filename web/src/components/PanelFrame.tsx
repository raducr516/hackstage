import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

/** Cadrul unui panou, ca o filă de program de montaj: titlul sus, conținutul dedesubt. */
export function PanelFrame({ title, aside, children, className, testId, dataClipId }: {
  title: ReactNode; aside?: ReactNode; children: ReactNode; className?: string; testId?: string;
  /** clipul arătat în panou (pentru teste) */
  dataClipId?: string;
}) {
  return (
    <section data-testid={testId} data-clip-id={dataClipId} className={cn("flex h-full min-h-0 flex-col bg-panel", className)}>
      <header className="flex h-9 shrink-0 items-center gap-3 border-b border-rule px-3">
        <h2 className="truncate text-[15px] font-bold text-ink">{title}</h2>
        {aside && <div className="ml-auto flex min-w-0 items-center gap-2 text-sm text-ink-muted">{aside}</div>}
      </header>
      <div className="min-h-0 flex-1 overflow-auto">{children}</div>
    </section>
  );
}
