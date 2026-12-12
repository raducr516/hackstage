import { useMemo } from "react";
import { AlertTriangle, CheckCircle2, Plus, Radio, ShieldAlert } from "lucide-react";
import { useGreffier } from "@/store/state";
import { RIGHTS_LABEL, type CaptureState, type SyncState } from "@/lib/contract";
import { ANGLE_LABEL } from "@/lib/derive";
import { computeSourceHealth, signedMs, signedSeconds } from "@/lib/sourceHealth";
import { duration, num } from "@/lib/format";
import { StatusBadge, type Tone } from "@/components/StatusBadge";

const SYNC_INFO: Record<SyncState, { label: string; tone: Tone }> = {
  locked: { label: "prinsă", tone: "ok" },
  searching: { label: "caută", tone: "warn" },
  lost: { label: "pierdută", tone: "bad" },
};

const CAPTURE_LABEL: Record<CaptureState, { label: string; tone: Tone }> = {
  idle: { label: "nepornită", tone: "neutral" },
  starting: { label: "pornește", tone: "warn" },
  running: { label: "activă", tone: "ok" },
  ended: { label: "încheiată", tone: "neutral" },
  failed: { label: "căzută", tone: "bad" },
  refused: { label: "refuzată", tone: "bad" },
};

const INPUT_LABEL = {
  file: "fișier",
  device: "cameră conectată",
  stream_url: "flux de rețea",
} as const;

/** Panoul „Starea surselor” (B11): decalaj, încredere, derivă și goluri de captură per sursă. */
export function SourceHealthPanel({ onAddAngle }: { onAddAngle?: () => void }) {
  const state = useGreffier((s) => s.state);

  const items = useMemo(
    () => computeSourceHealth(state?.sources ?? [], state?.segments ?? [], state?.journal ?? []),
    [state?.sources, state?.segments, state?.journal],
  );

  return (
    <section
      data-testid="source-health-panel"
      className="flex flex-col gap-3 rounded-lg border border-rule bg-panel p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Radio className="size-4 text-accent" />
          <h2 className="text-base font-bold text-ink">
            Starea surselor <span className="tabular font-normal text-ink-muted">({items.length})</span>
          </h2>
        </div>

        {onAddAngle && (
          <button
            type="button"
            data-testid="settings-add-angle-btn"
            onClick={onAddAngle}
            className="flex items-center gap-1.5 rounded bg-accent px-3 py-1.5 text-sm font-bold text-accent-ink hover:brightness-105"
          >
            <Plus className="size-4" />
            <span>Adaugă o cameră</span>
          </button>
        )}
      </div>

      {items.length === 0 ? (
        <div className="rounded border border-dashed border-rule bg-bg p-4 text-sm text-ink-muted">
          Nicio sursă activă în această seară.
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
          {items.map((h) => {
            const src = h.source;
            const sync = src.sync_reference ? { label: "referință", tone: "ok" as Tone } : SYNC_INFO[src.sync_state];
            const cap = CAPTURE_LABEL[src.capture_state];
            const driftHigh = h.drift_ms !== null && Math.abs(h.drift_ms) > 40;

            return (
              <article
                key={src.id}
                data-testid="source-health-card"
                data-source-id={src.id}
                className="flex flex-col gap-2.5 rounded-lg border border-rule bg-bg p-3.5"
              >
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="truncate text-base font-bold text-ink">{src.name}</h3>
                  <StatusBadge testId="source-health-capture" tone={cap.tone}>
                    {cap.label}
                  </StatusBadge>
                  <StatusBadge testId="source-health-sync" tone={sync.tone}>
                    {sync.label}
                  </StatusBadge>
                  <span className="ml-auto text-[13px] text-ink-muted">
                    {src.angle !== "unknown" && `${ANGLE_LABEL[src.angle]} · `}{INPUT_LABEL[src.input_kind]}
                  </span>
                </div>

                {/* Cifre cheie: decalaj, încredere, derivă, goluri */}
                <div className="tabular grid grid-cols-2 gap-2 sm:grid-cols-4">
                  <div className="rounded border border-rule/80 bg-panel px-2.5 py-2">
                    <div className="text-[13px] text-ink-muted">Decalaj</div>
                    <div data-testid="source-health-offset" className="mt-0.5 text-sm font-bold text-ink">
                      {src.sync_reference ? "0,00 s (ceas)" : signedSeconds(src.offset_s)}
                    </div>
                  </div>

                  <div className="rounded border border-rule/80 bg-panel px-2.5 py-2">
                    <div className="text-[13px] text-ink-muted">Încredere</div>
                    <div data-testid="source-health-confidence" className="mt-0.5 text-sm font-bold text-ink">
                      {src.sync_reference
                        ? "referință"
                        : src.sync_confidence > 0
                          ? num(src.sync_confidence, 1)
                          : "–"}
                    </div>
                  </div>

                  <div className="rounded border border-rule/80 bg-panel px-2.5 py-2">
                    <div className="text-[13px] text-ink-muted">Derivă</div>
                    <div
                      data-testid="source-health-drift"
                      className={driftHigh ? "mt-0.5 text-sm font-bold text-warn" : "mt-0.5 text-sm font-bold text-ink"}
                    >
                      {h.drift_ms !== null ? signedMs(h.drift_ms) : "nemăsurată"}
                    </div>
                  </div>

                  <div className="rounded border border-rule/80 bg-panel px-2.5 py-2">
                    <div className="text-[13px] text-ink-muted">Goluri captură</div>
                    <div
                      data-testid="source-health-gaps"
                      className={h.gaps.length > 0 ? "mt-0.5 text-sm font-bold text-warn" : "mt-0.5 text-sm font-bold text-ok"}
                    >
                      {h.segment_count === 0
                        ? "fără segmente"
                        : h.gaps.length === 0
                          ? "fără goluri"
                          : `${h.gaps.length} (${num(h.total_gap_s, 1)} s)`}
                    </div>
                  </div>
                </div>

                {/* Lista golurilor dacă există */}
                {h.gaps.length > 0 && (
                  <div
                    data-testid="source-health-gap-list"
                    className="tabular flex flex-wrap items-center gap-1.5 rounded border border-warn/35 bg-warn/10 px-2.5 py-1.5 text-[13px] text-warn"
                  >
                    <AlertTriangle className="size-3.5 shrink-0" />
                    <span>Goluri:</span>
                    {h.gaps.slice(0, 4).map((g, idx) => (
                      <span key={`${g.start_t}-${idx}`} className="rounded bg-bg/60 px-1.5 py-0.5 font-semibold">
                        {duration(g.start_t)}–{duration(g.end_t)} ({num(g.duration_s, 1)} s)
                      </span>
                    ))}
                    {h.gaps.length > 4 && <span>+{h.gaps.length - 4} alte goluri</span>}
                  </div>
                )}

                {/* Metadate utile: drepturi, rezoluție, zone de evitat */}
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-ink-muted">
                  <span className={src.rights === "organizer_preview" ? "font-semibold text-warn" : ""}>
                    Drepturi: {RIGHTS_LABEL[src.rights]}
                  </span>
                  {src.width && src.height && (
                    <span className="tabular">
                      {src.width}×{src.height}{src.fps ? ` · ${num(src.fps, 0)} cadre/s` : ""}
                    </span>
                  )}
                  {!src.has_audio && (
                    <span className="inline-flex items-center gap-1 text-warn">
                      <ShieldAlert className="size-3.5" />
                      fără sunet
                    </span>
                  )}
                  {src.avoid_regions.length > 0 && (
                    <span>
                      Zone evitate: {src.avoid_regions.map((r) => r.label).join(", ")}
                    </span>
                  )}
                  {h.segment_count > 0 && h.gaps.length === 0 && (
                    <span className="ml-auto inline-flex items-center gap-1 text-ok">
                      <CheckCircle2 className="size-3.5" />
                      {h.segment_count} segmente ({num(h.coverage_s, 0)} s)
                    </span>
                  )}
                </div>

                {src.message && (
                  <p className="text-sm text-warn">{src.message}</p>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
