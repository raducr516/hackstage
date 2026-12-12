import type { ReactNode } from "react";

/** Spațiu de lucru gol (B0); fiecare se umple în blocul lui. */
export function EmptySpace({ title, block, children }: { title: string; block: string; children?: ReactNode }) {
  return (
    <main data-testid={`space-${title}`} className="flex flex-1 items-center justify-center p-6">
      <div className="max-w-md rounded-lg border border-dashed border-rule p-8 text-center">
        <h1 className="text-2xl font-extrabold text-ink">{title}</h1>
        <p className="mt-2 text-ink-muted">Spațiul se construiește în {block}.</p>
        {children}
      </div>
    </main>
  );
}
