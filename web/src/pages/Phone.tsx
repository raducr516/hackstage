import { useGrefier } from "@/store/state";

/** Pagina de telefon (B8): coada ca flux vertical. Acum doar scheletul. */
export function Phone() {
  const clips = useGrefier((s) => s.state?.clips.length ?? 0);
  return (
    <main data-testid="space-Telefon" className="mx-auto flex h-full max-w-[430px] flex-col items-center justify-center gap-3 p-6 text-center">
      <span className="text-xl font-extrabold text-accent">Grefier</span>
      <h1 className="text-2xl font-extrabold">Telefon</h1>
      <p className="text-ink-muted">{clips} clipuri în coadă. Fluxul vertical vine în B8.</p>
    </main>
  );
}
