import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Check, Film, Loader2, Smartphone, X } from "lucide-react";
import { setProgramPlayback, useGrefier } from "@/store/state";
import { PanelFrame } from "@/components/PanelFrame";
import { approveClip, mediaUrl, rejectClip } from "@/lib/api";
import { StatusBadge } from "@/components/StatusBadge";
import {
  activeEdit, ANGLE_LABEL, CLIP_STATUS_LABEL, clipMoment, momentTitle, programClip,
  programWorkState, RIGHTS_SHORT, STATUS_TONE, type ProgramWorkState,
} from "@/lib/derive";
import { duration, num, wallClock } from "@/lib/format";
import { RIGHTS_LABEL } from "@/lib/contract";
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

function ClipMonitor({ clip, title, guides, seek, cutLabel, work }: {
  clip: Clip | null; title: string; guides: boolean;
  seek: { offsetS: number; nonce: number } | null; cutLabel: string | null;
  work: ProgramWorkState | null;
}) {
  const [broken, setBroken] = useState(false);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const src = mediaUrl(clip?.files.final);
  // material organizator: doar previzualizare, fără descărcare din controalele native
  const preview = clip?.rights === "organizer_preview";
  const fgWork = work?.scope === "foreground" ? work : null;
  useEffect(() => setBroken(false), [clip?.id, src]);
  useEffect(() => {
    const clipId = clip?.id ?? null;
    if (!src || broken) {
      setProgramPlayback(clipId, null, false);
      return;
    }
    const v = videoRef.current;
    if (!v) return;

    type VideoWithVfc = HTMLVideoElement & {
      requestVideoFrameCallback?: (cb: () => void) => number;
      cancelVideoFrameCallback?: (handle: number) => void;
    };
    const vv = v as VideoWithVfc;
    let vfcHandle: number | null = null;

    const report = () => {
      const t = v.readyState >= 1 && Number.isFinite(v.currentTime) ? v.currentTime : null;
      setProgramPlayback(clipId, t, !v.paused && !v.ended);
    };
    const stopVfc = () => {
      if (vfcHandle != null && vv.cancelVideoFrameCallback) {
        vv.cancelVideoFrameCallback(vfcHandle);
        vfcHandle = null;
      }
    };
    const pumpVfc = () => {
      vfcHandle = null;
      report();
      if (!v.paused && !v.ended && vv.requestVideoFrameCallback) {
        vfcHandle = vv.requestVideoFrameCallback(pumpVfc);
      }
    };
    const onPlay = () => {
      report();
      if (vv.requestVideoFrameCallback && vfcHandle == null) {
        vfcHandle = vv.requestVideoFrameCallback(pumpVfc);
      }
    };
    const onPauseOrEnd = () => {
      stopVfc();
      report();
    };

    v.addEventListener("loadedmetadata", report);
    v.addEventListener("timeupdate", report);
    v.addEventListener("seeked", report);
    v.addEventListener("play", onPlay);
    v.addEventListener("pause", onPauseOrEnd);
    v.addEventListener("ended", onPauseOrEnd);
    report();
    if (!v.paused && !v.ended) onPlay();

    return () => {
      stopVfc();
      v.removeEventListener("loadedmetadata", report);
      v.removeEventListener("timeupdate", report);
      v.removeEventListener("seeked", report);
      v.removeEventListener("play", onPlay);
      v.removeEventListener("pause", onPauseOrEnd);
      v.removeEventListener("ended", onPauseOrEnd);
      setProgramPlayback(null, null, false);
    };
  }, [clip?.id, src, broken]);

  useEffect(() => {
    if (!seek) return;
    const v = videoRef.current;
    if (!v) return;
    const jump = () => {
      v.currentTime = seek.offsetS;
      if (clip?.id) setProgramPlayback(clip.id, seek.offsetS, !v.paused && !v.ended);
    };
    if (v.readyState >= 1) jump();
    else { v.addEventListener("loadedmetadata", jump, { once: true }); return () => v.removeEventListener("loadedmetadata", jump); }
  }, [seek, clip?.id]);

  return (
    <div data-testid="program-monitor" data-seek-s={seek ? seek.offsetS.toFixed(2) : undefined} className="relative aspect-[9/16] h-[min(calc(100cqh-24px),calc((100cqw-340px)*16/9))] overflow-hidden rounded-sm bg-black ring-1 ring-white/25 shadow-[0_0_0_1px_#000,0_8px_24px_rgb(0_0_0/0.6)]">
      {src && !broken && !fgWork ? (
        <video ref={videoRef} key={`${clip?.id ?? ""}:${src}`} data-testid="program-video" src={src} poster={mediaUrl(clip?.files.poster) ?? undefined}
          controls playsInline onError={() => setBroken(true)}
          controlsList={preview ? "nodownload noplaybackrate" : undefined} disablePictureInPicture={preview}
          onContextMenu={preview ? (e) => e.preventDefault() : undefined} className="absolute inset-0 size-full object-contain" />
      ) : fgWork ? (
        <div data-testid="program-work-state" title={fgWork.rawDetail ?? fgWork.detail}
          className="absolute inset-0 flex flex-col items-center justify-center gap-2.5 px-6 text-center">
          <Loader2 className="size-7 animate-spin text-accent" />
          <span className="text-base font-bold text-ink">{fgWork.label}</span>
          {fgWork.detail && <span className="text-sm text-ink-soft">{fgWork.detail}</span>}
          {cutLabel && (
            <span data-testid="program-cut-info" className="tabular rounded bg-panel-2 px-2 py-0.5 text-[13px] font-semibold text-ink ring-1 ring-rule">
              {cutLabel}
            </span>
          )}
        </div>
      ) : (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 px-6 text-center text-ink-muted">
          <Film className="size-6" />
          <span className="text-sm">{clip ? "Fișierul clipului nu e pe server" : "Niciun clip încă"}</span>
          {cutLabel && (
            <span data-testid="program-cut-info" className="tabular rounded bg-panel-2 px-2 py-0.5 text-[13px] font-semibold text-ink ring-1 ring-rule">
              {cutLabel}
            </span>
          )}
        </div>
      )}
      {clip && src && !broken && !fgWork && (
        <p data-overlay className="pointer-events-none absolute left-[8%] right-[16%] top-[12%] text-center text-lg font-extrabold leading-tight text-white [text-shadow:0_1px_3px_rgb(0_0_0/0.8)]">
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
  const selectedMomentId = useGrefier((s) => s.selectedMomentId);
  const programSeek = useGrefier((s) => s.programSeek);
  const apply = useGrefier((s) => s.apply);
  const clip = programClip(state, selectedId);
  const work = programWorkState(state, selectedId, selectedMomentId);
  const moment = clipMoment(state, clip) ?? (work?.scope === "foreground" ? work.moment : null);
  const edit = activeEdit(state, selectedId, selectedMomentId);
  const title = momentTitle(moment, clip);
  const seek = programSeek && ((clip && programSeek.clipId === clip.id) || (edit && programSeek.editId === edit.id))
    ? programSeek
    : null;
  const cut = seek && edit && seek.cutIndex != null ? edit.cuts[seek.cutIndex] : null;
  const cutLabel = seek
    ? cut ? `${duration(seek.offsetS)} · ${ANGLE_LABEL[cut.angle] ?? cut.angle}` : `Poziție ${duration(seek.offsetS)}`
    : null;
  const [guides, setGuides] = useState(true);
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const [note, setNote] = useState<string | null>(null);
  const example = state?.clock.mode === "example";
  const canDecide = !!clip && clip.status !== "rendering" && clip.status !== "sent" && !busy;
  const approved = clip?.status === "approved";
  const rejected = clip?.status === "rejected";
  const bgWork = work?.scope === "background" ? work : null;

  useEffect(() => {
    setNote(null);
  }, [clip?.id, state?.clock.started_at]);

  const decide = useCallback(async (kind: "approve" | "reject") => {
    if (!clip || !canDecide || busyRef.current) return;
    setNote(null);
    const status: ClipStatus = kind === "approve" ? "approved" : "rejected";
    if (clip.status === status) return;
    if (example) {
      // modul exemplu nu are comenzi (contract §5): schimbarea rămâne doar în interfață
      apply({ type: "clip.updated", seq: -1, t: state?.clock.now_t ?? 0, data: { ...clip, status } });
      setNote("Mod exemplu: schimbarea rămâne doar pe ecran.");
      return;
    }
    busyRef.current = true;
    setBusy(true);
    try {
      const updated = await (kind === "approve" ? approveClip(clip.id) : rejectClip(clip.id));
      // WebSocket-ul e autoritar: dacă un clip.updated a venit cât a durat cererea,
      // răspunsul HTTP (mai vechi) nu îl mai suprascrie
      const now = useGrefier.getState().state?.clips.find((c) => c.id === clip.id);
      if (now === clip) apply({ type: "clip.updated", seq: -1, t: state?.clock.now_t ?? 0, data: updated });
    } catch (e) {
      setNote((e as Error).message);
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }, [clip, canDecide, example, apply, state?.clock.now_t]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // tasta ținută apăsată nu decide pe rând mai multe clipuri
      if (e.repeat || e.metaKey || e.ctrlKey || e.altKey) return;
      const target = e.target as HTMLElement | null;
      const tag = target?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target?.isContentEditable) return;
      if (e.key === "a" || e.key === "A") void decide("approve");
      if (e.key === "r" || e.key === "R") void decide("reject");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [decide]);

  return (
    <PanelFrame testId="panel-program" dataClipId={clip?.id} title={<>Program{clip && <span className="tabular ml-2 font-semibold text-ink-muted">{wallClock(clip.created_at)} · {num(clip.duration_s, 1)} s</span>}</>}
      aside={
        <div className="flex items-center gap-3">
          {bgWork && (
            <span data-testid="program-bg-work" title={bgWork.rawDetail ?? bgWork.detail}
              className="inline-flex max-w-[240px] items-center gap-1.5 truncate rounded bg-panel-2 px-2 py-0.5 text-[13px] font-semibold text-accent ring-1 ring-inset ring-accent/40">
              <Loader2 className="size-3.5 shrink-0 animate-spin" />
              <span className="truncate">{bgWork.detail ? `${bgWork.label} · ${bgWork.detail}` : bgWork.label}</span>
            </span>
          )}
          <label className="flex shrink-0 cursor-pointer items-center gap-1.5 text-ink-soft">
            <input type="checkbox" checked={guides} onChange={(e) => setGuides(e.target.checked)} className="accent-[var(--color-accent)]" />
            Zone rezervate
          </label>
        </div>
      }>
      {/* containerul dă monitorului înălțimea: 9:16 cât încape, cu cel puțin 300 px pentru coloana de scor */}
      <div className="h-full [container-type:size]">
      <div className="flex h-full min-h-0 gap-4 p-3">
        <div className="flex h-full min-h-0 shrink-0 items-start justify-center">
          <ClipMonitor clip={clip} title={title} guides={guides} seek={seek} cutLabel={cutLabel} work={work} />
        </div>

        <div className="flex min-w-[300px] flex-1 flex-col gap-4 overflow-y-auto">
          <div className="flex flex-col gap-1.5">
            <h3 data-testid="moment-title" className="text-xl font-extrabold leading-tight text-balance text-ink">{title}</h3>
            {clip && (
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <StatusBadge testId="clip-status" tone={STATUS_TONE[clip.status]}>{CLIP_STATUS_LABEL[clip.status]}</StatusBadge>
                <span title={RIGHTS_LABEL[clip.rights]} className={clip.rights === "organizer_preview" ? "text-warn" : "text-ink-muted"}>{RIGHTS_SHORT[clip.rights]}</span>
                <span className="tabular text-ink-muted">{num(clip.duration_s, 1)} s</span>
                <span data-testid="ai-disclosure" className="text-[13px] text-ink-muted">· Montat automat cu AI</span>
              </div>
            )}
          </div>

          {moment && moment.score ? (
            <>
              <div className="flex items-end gap-5">
                <div data-testid="score-total" className="tabular leading-none">
                  <span className={cn("text-6xl font-extrabold tracking-tight", (moment.score_total ?? 0) >= 70 ? "text-accent" : "text-ink")}>
                    {Math.round(moment.score_total ?? 0)}
                  </span>
                  <span className="ml-1 text-lg font-semibold text-ink-muted">/100</span>
                </div>
                <div data-testid="confidence" className="tabular pb-1 leading-tight">
                  <div className={cn("text-2xl font-bold", (moment.confidence ?? 0) >= 0.6 ? "text-ink" : "text-warn")}>{num(moment.confidence ?? 0, 2)}</div>
                  <div className="text-sm text-ink-muted">încredere</div>
                </div>
              </div>

              <ul data-testid="score-parts" className="flex flex-col gap-2.5">
                {PARTS.map((p) => {
                  const v = moment.score?.[p.key] ?? 0;
                  return (
                    <li key={p.key} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1">
                      <span className="truncate text-[15px] text-ink-soft">{p.label}</span>
                      <span className="tabular text-[15px] font-semibold text-ink">{num(v, 0)}<span className="text-ink-muted">/{p.max}</span></span>
                      <div className="col-span-2 h-2 overflow-hidden rounded-full bg-panel-2">
                        <div className="h-full rounded-full bg-accent" style={{ width: `${Math.min(100, (v / p.max) * 100)}%` }} />
                      </div>
                    </li>
                  );
                })}
              </ul>

              <p className="text-base leading-relaxed text-ink-soft">{moment.reason}</p>
            </>
          ) : (
            clip && <p className="text-ink-muted">Clip tăiat la cerere, fără fază: nu are scor.</p>
          )}

          <div className="flex flex-col gap-2 border-t border-rule pt-4">
            <div className="flex gap-2">
              {approved ? (
                <button data-testid="approve" disabled
                  className="flex flex-1 items-center justify-center gap-1.5 rounded bg-ok/15 px-3 py-2 font-bold text-ok ring-1 ring-inset ring-ok/40">
                  <Check className="size-4" /> Aprobat
                </button>
              ) : (
                <button data-testid="approve" disabled={!canDecide} onClick={() => void decide("approve")}
                  className="flex flex-1 items-center justify-center gap-1.5 rounded bg-accent px-3 py-2 font-bold text-accent-ink transition-colors hover:bg-[#ffe066] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-40">
                  <Check className="size-4" /> Aprobă <kbd className="ml-1 rounded-sm bg-black/15 px-1 text-[13px]">A</kbd>
                </button>
              )}
              {rejected ? (
                <button data-testid="reject" disabled
                  className="flex flex-1 items-center justify-center gap-1.5 rounded bg-bad/15 px-3 py-2 font-bold text-bad ring-1 ring-inset ring-bad/40">
                  <X className="size-4" /> Respins
                </button>
              ) : (
                <button data-testid="reject" disabled={!canDecide} onClick={() => void decide("reject")}
                  className="flex flex-1 items-center justify-center gap-1.5 rounded bg-panel-2 px-3 py-2 font-bold text-ink ring-1 ring-rule transition-colors hover:bg-[#34343a] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-40">
                  <X className="size-4" /> Respinge <kbd className="ml-1 rounded-sm bg-white/10 px-1 text-[13px]">R</kbd>
                </button>
              )}
            </div>
            <Link to={clip ? `/telefon?clip=${clip.id}` : "/telefon"}
              className="flex items-center justify-center gap-1.5 rounded px-3 py-2 font-semibold text-ink-soft ring-1 ring-rule transition-colors hover:text-accent focus-visible:outline-2 focus-visible:outline-accent">
              <Smartphone className="size-4" /> Pe telefon
            </Link>
            {note && <p data-testid="program-note" className="text-sm text-ink-muted">{note}</p>}
          </div>
        </div>
      </div>
      </div>
    </PanelFrame>
  );
}
