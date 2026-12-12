import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Check, Film, Smartphone, X } from "lucide-react";
import { useGrefier } from "@/store/state";
import { PanelFrame } from "@/components/PanelFrame";
import { approveClip, mediaUrl, rejectClip } from "@/lib/api";
import { CLIP_STATUS_LABEL, clipMoment, momentTitle, programClip, RIGHTS_SHORT, STATUS_CLS } from "@/lib/derive";
import { num } from "@/lib/format";
import type { Clip, ClipStatus, ScoreParts } from "@/lib/contract";
import { cn } from "@/lib/utils";

const PARTS: { key: keyof ScoreParts; label: string; max: number }[] = [
  { key: "hook", label: "Primele 2 secunde", max: 25 },
  { key: "strength", label: "Forța momentului", max: 25 },
  { key: "clarity", label: "Fără context", max: 20 },
  { key: "reaction", label: "Reacția sălii", max: 15 },
  { key: "quality", label: "Imagine și sunet", max: 15 },
];


/** Zonele rezervate 9:16 (aproximative; valorile exacte din ghiduri vin în profiles/ la B3). */
function SafeZones() {
  return (
    <div data-overlay data-testid="safe-zones" className="pointer-events-none absolute inset-0">
      <div className="absolute inset-x-0 top-0 h-[10%] border-b border-dashed border-accent/60 bg-accent/5" />
      <div className="absolute inset-x-0 bottom-0 h-[22%] border-t border-dashed border-accent/60 bg-accent/5" />
      <div className="absolute bottom-[22%] right-0 top-[10%] w-[14%] border-l border-dashed border-accent/60 bg-accent/5" />
    </div>
  );
}

function ClipMonitor({ clip, title, guides }: { clip: Clip | null; title: string; guides: boolean }) {
  const [broken, setBroken] = useState(false);
  const src = mediaUrl(clip?.files.final);
  useEffect(() => setBroken(false), [src]);

  return (
    <div className="relative aspect-[9/16] h-full max-w-full overflow-hidden rounded-sm bg-black ring-1 ring-rule">
      {src && !broken ? (
        <video key={src} data-testid="program-video" src={src} poster={mediaUrl(clip?.files.poster) ?? undefined}
          controls playsInline onError={() => setBroken(true)} className="absolute inset-0 size-full object-contain" />
      ) : (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 px-6 text-center text-ink-muted">
          <Film className="size-6" />
          <span className="text-sm">{clip ? (clip.status === "rendering" ? "Se randează…" : "Fișierul clipului nu e pe server") : "Niciun clip încă"}</span>
        </div>
      )}
      {clip && (
        <p data-overlay className="pointer-events-none absolute inset-x-[8%] top-[12%] text-center text-lg font-extrabold leading-tight text-white [text-shadow:0_1px_3px_rgb(0_0_0/0.8)]">
          {title}
        </p>
      )}
      {guides && <SafeZones />}
    </div>
  );
}

export function ProgramPanel() {
  const state = useGrefier((s) => s.state);
  const selectedId = useGrefier((s) => s.selectedClipId);
  const apply = useGrefier((s) => s.apply);
  const clip = programClip(state, selectedId);
  const moment = clipMoment(state, clip);
  const title = momentTitle(moment, clip);
  const [guides, setGuides] = useState(true);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const example = state?.clock.mode === "example";
  const canDecide = !!clip && clip.status !== "rendering" && clip.status !== "sent" && !busy;

  const decide = useCallback(async (kind: "approve" | "reject") => {
    if (!clip || !canDecide) return;
    setNote(null);
    const status: ClipStatus = kind === "approve" ? "approved" : "rejected";
    if (example) {
      // modul exemplu nu are comenzi (contract §5): schimbarea rămâne doar în interfață
      apply({ type: "clip.updated", seq: -1, t: state?.clock.now_t ?? 0, data: { ...clip, status } });
      setNote("Mod exemplu: schimbarea rămâne doar pe ecran.");
      return;
    }
    setBusy(true);
    try {
      const updated = await (kind === "approve" ? approveClip(clip.id) : rejectClip(clip.id));
      apply({ type: "clip.updated", seq: -1, t: state?.clock.now_t ?? 0, data: updated });
    } catch (e) {
      setNote((e as Error).message);
    } finally {
      setBusy(false);
    }
  }, [clip, canDecide, example, apply, state?.clock.now_t]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA") return;
      if (e.key === "a" || e.key === "A") void decide("approve");
      if (e.key === "r" || e.key === "R") void decide("reject");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [decide]);

  return (
    <PanelFrame testId="panel-program" title={<>Program{clip && <span className="ml-2 font-semibold text-ink-muted">{clip.id}</span>}</>}
      aside={
        <label className="flex cursor-pointer items-center gap-1.5 text-ink-soft">
          <input type="checkbox" checked={guides} onChange={(e) => setGuides(e.target.checked)} className="accent-[var(--color-accent)]" />
          Zone rezervate
        </label>
      }>
      <div className="flex h-full min-h-0 gap-4 p-3">
        <div className="flex h-full min-h-0 shrink-0 items-start justify-center">
          <ClipMonitor clip={clip} title={title} guides={guides} />
        </div>

        <div className="flex min-w-[270px] flex-1 flex-col gap-4 overflow-y-auto">
          <div className="flex flex-col gap-1.5">
            <h3 data-testid="moment-title" className="text-xl font-extrabold leading-tight text-balance text-ink">{title}</h3>
            {clip && (
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span data-testid="clip-status" className={cn("rounded-sm px-1.5 py-0.5 font-bold", STATUS_CLS[clip.status])}>
                  {CLIP_STATUS_LABEL[clip.status]}
                </span>
                <span className={clip.rights === "organizer_preview" ? "text-warn" : "text-ink-muted"}>{RIGHTS_SHORT[clip.rights]}</span>
                <span className="tabular text-ink-muted">{num(clip.duration_s, 1)} s</span>
              </div>
            )}
          </div>

          {moment ? (
            <>
              <div className="flex items-end gap-5">
                <div data-testid="score-total" className="tabular leading-none">
                  <span className={cn("text-6xl font-extrabold tracking-tight", moment.score_total >= 70 ? "text-accent" : "text-ink")}>
                    {Math.round(moment.score_total)}
                  </span>
                  <span className="ml-1 text-lg font-semibold text-ink-muted">/100</span>
                </div>
                <div data-testid="confidence" className="tabular pb-1 leading-tight">
                  <div className={cn("text-2xl font-bold", moment.confidence >= 0.6 ? "text-ink" : "text-warn")}>{num(moment.confidence, 2)}</div>
                  <div className="text-sm text-ink-muted">încredere</div>
                </div>
              </div>

              <ul data-testid="score-parts" className="flex flex-col gap-2">
                {PARTS.map((p) => {
                  const v = moment.score[p.key];
                  return (
                    <li key={p.key} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1">
                      <span className="truncate text-sm text-ink-soft">{p.label}</span>
                      <span className="tabular text-sm font-semibold text-ink">{num(v, 0)}<span className="text-ink-muted">/{p.max}</span></span>
                      <div className="col-span-2 h-1.5 overflow-hidden rounded-full bg-panel-2">
                        <div className="h-full rounded-full bg-accent" style={{ width: `${Math.min(100, (v / p.max) * 100)}%` }} />
                      </div>
                    </li>
                  );
                })}
              </ul>

              <p className="text-[15px] leading-snug text-ink-soft">{moment.reason}</p>
            </>
          ) : (
            clip && <p className="text-ink-muted">Clip tăiat la cerere, fără fază: nu are scor.</p>
          )}

          <div className="mt-auto flex flex-col gap-2 pt-2">
            <div className="flex gap-2">
              <button data-testid="approve" disabled={!canDecide} onClick={() => void decide("approve")}
                className="flex flex-1 items-center justify-center gap-1.5 rounded bg-accent px-3 py-2 font-bold text-accent-ink transition-colors hover:bg-[#ffe066] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-40">
                <Check className="size-4" /> Aprobă <kbd className="ml-1 rounded-sm bg-black/15 px-1 text-xs">A</kbd>
              </button>
              <button data-testid="reject" disabled={!canDecide} onClick={() => void decide("reject")}
                className="flex flex-1 items-center justify-center gap-1.5 rounded bg-panel-2 px-3 py-2 font-bold text-ink ring-1 ring-rule transition-colors hover:bg-[#303030] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-40">
                <X className="size-4" /> Respinge <kbd className="ml-1 rounded-sm bg-white/10 px-1 text-xs">R</kbd>
              </button>
            </div>
            <Link to={clip ? `/telefon?clip=${clip.id}` : "/telefon"}
              className="flex items-center justify-center gap-1.5 rounded px-3 py-2 font-semibold text-ink-soft ring-1 ring-rule transition-colors hover:text-accent focus-visible:outline-2 focus-visible:outline-accent">
              <Smartphone className="size-4" /> Pe telefon
            </Link>
            {note && <p data-testid="program-note" className="text-sm text-ink-muted">{note}</p>}
          </div>
        </div>
      </div>
    </PanelFrame>
  );
}
