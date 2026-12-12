import type { ReactNode } from "react";
import { Link } from "react-router-dom";

/** Spațiu de lucru în pregătire, cu titlu clar și descriere lizibilă de la 2 metri. */
export function EmptySpace({
  title,
  description,
  children,
}: {
  title: string;
  description: string;
  children?: ReactNode;
}) {
  return (
    <main data-testid={`space-${title}`} className="flex flex-1 items-center justify-center p-8">
      <div className="w-full max-w-xl rounded-lg border border-rule bg-panel p-10 text-center shadow-lg 2xl:max-w-2xl 2xl:p-12">
        <span className="inline-block rounded bg-panel-2 px-3 py-1 text-sm font-semibold text-ink-soft ring-1 ring-inset ring-rule">
          Spațiu în pregătire
        </span>
        <h1 className="mt-4 text-3xl font-extrabold tracking-tight text-ink 2xl:text-4xl">{title}</h1>
        <p className="mt-3 text-lg leading-relaxed text-ink-soft">{description}</p>
        {children}
        <div className="mt-6 flex justify-center">
          <Link
            to="/montaj"
            className="rounded px-4 py-2 text-base font-semibold text-ink-soft ring-1 ring-rule transition-colors hover:text-accent focus-visible:outline-2 focus-visible:outline-accent"
          >
            Înapoi la Montaj
          </Link>
        </div>
      </div>
    </main>
  );
}
