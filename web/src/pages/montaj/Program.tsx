import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, Check, Clock, Film, Loader2, Smartphone, X } from "lucide-react";
import { setProgramPlayback, useGrefier } from "@/store/state";
import { PanelFrame } from "@/components/PanelFrame";
import { approveClip, mediaUrl, rejectClip } from "@/lib/api";
import { StatusBadge } from "@/components/StatusBadge";
import {
  ANGLE_LABEL, CLIP_STATUS_LABEL, momentTitle, programTarget,
  programWorkState, RIGHTS_SHORT, STATUS_TONE, type ProgramWorkState,
} from "@/lib/derive";
import { duration, num, wallClock } from "@/lib/format";
import { RIGHTS_LABEL } from "@/lib/contract";
import type { Clip, ClipStatus, ScoreParts } from "@/lib/contract";
import { buildPhoneUrl } from "@/lib/phoneLink";
import { cn } from "@/lib/utils";

const PARTS: { key: keyof ScoreParts; label: string; max: number }[] = [
  { key: "hook", label: "Primele 2 secunde", max: 25 },
  { key: "strength", label: "Forța momentului", max: 25 },
  { key: "clarity", label: "Fără context", max: 20 },
  { key: "reaction", label: "Reacția sălii", max: 15 },
  { key: "quality", label: "Imagine și sunet", max: 15 },
];


/** Zonele rezervate 9:16 exacte (union TikTok + Instagram Reels din profiles/zones/safe-zones.json). */
const ZONE_HATCH: React.CSSProperties = {
  backgroundImage:
    "repeating-linear-gradient(-45deg, rgba(242,210,75,0.08) 0 4px, transparent 4px 10px)",
};

function SafeZones() {
  return (
    <div data-overlay data-testid="safe-zones" className="pointer-events-none absolute inset-0">
      {/* Sus: 14% */}
      <div
        data-zone="top"
        style={{ height: "14%", ...ZONE_HATCH }}
        className="absolute inset-x-0 top-0 bg-accent/[0.04]"
      />
      {/* Jos: 35% */}
      <div
        data-zone="bottom"
        style={{ height: "35%", ...ZONE_HATCH }}
        className="absolute inset-x-0 bottom-0 bg-accent/[0.04]"
      />
      {/* Stânga: 11,1% (între sus și jos) */}
      <div
        data-zone="left"
        style={{ top: "14%", bottom: "35%", width: "11.1%", ...ZONE_HATCH }}
        className="absolute left-0 bg-accent/[0.04]"
      />
      {/* Dreapta sus: 11,1% (de la 14% la 43,75%) */}
      <div
        data-zone="right"
        style={{ top: "14%", height: "29.75%", width: "11.1%", ...ZONE_HATCH }}
        className="absolute right-0 bg-accent/[0.04]"
      />
      {/* Coloana de butoane TikTok din dreapta: 27,8% lățime, de la 43,75% până la marginea de jos (35%) */}
      <div
        data-zone="right-column"
        style={{ top: "43.75%", bottom: "35%", width: "27.8%", ...ZONE_HATCH }}
        className="absolute right-0 bg-accent/[0.06]"
      />
      {/* Un singur contur curat în L pe perimetrul exact al ariei sigure */}
      <svg
        aria-hidden="true"
        viewBox="0 0 100 100"
        preserveAspectRatio="none"
        className="absolute inset-0 size-full"
      >
        <polygon
          points="11.1,14 88.9,14 88.9,43.75 72.2,43.75 72.2,65 11.1,65"
          fill="none"
          stroke="rgba(242,210,75,0.72)"
          strokeWidth="1.25"
          strokeDasharray="4 3"
          vectorEffect="non-scaling-stroke"
        />
      </svg>
    </div>
  );
}

function ClipMonitor({ clip, title, guides, seek, videoSeek, cutLabel, work }: {
  clip: Clip | null; title: string; guides: boolean;
  seek: { offsetS: number; nonce: number } | null;
  videoSeek: { offsetS: number; nonce: number } | null;
  cutLabel: string | null;
  work: ProgramWorkState | null;
}) {
  const [broken, setBroken] = useState(false);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const src = mediaUrl(clip?.files.final);
  // material organizator: doar previzualizare, fără descărcare din controalele native
  const preview = clip?.rights === "organizer_preview";
  const fgWork = work?.scope === "foreground" ? work : null;
  const videoVisible = !!clip && !!src && !broken && !fgWork;

  useEffect(() => setBroken(false), [clip?.id, src]);
  useEffect(() => {
    const clipId = clip?.id ?? null;
    if (!videoVisible) {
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
  }, [clip?.id, src, videoVisible]);

  useEffect(() => {
    if (!videoSeek || !videoVisible) return;
    const v = videoRef.current;
    if (!v) return;
    const jump = () => {
      v.currentTime = videoSeek.offsetS;
      if (clip?.id) setProgramPlayback(clip.id, videoSeek.offsetS, !v.paused && !v.ended);
    };
    if (v.readyState >= 1) jump();
    else { v.addEventListener("loadedmetadata", jump, { once: true }); return () => v.removeEventListener("loadedmetadata", jump); }
  }, [videoSeek, clip?.id, videoVisible]);

  return (
    <div data-testid="program-monitor" data-seek-s={seek ? seek.offsetS.toFixed(2) : undefined} className="relative aspect-[9/16] h-[min(calc(100cqh-20px),calc((100cqw-292px)*16/9))] overflow-hidden rounded-sm bg-black ring-1 ring-white/25 shadow-[0_0_0_1px_#000,0_8px_24px_rgb(0_0_0/0.6)] 2xl:h-[min(calc(100cqh-24px),calc((100cqw-320px)*16/9))]">
      {videoVisible && src ? (
        <video ref={videoRef} key={`${clip?.id ?? ""}:${src}`} data-testid="program-video" src={src} poster={mediaUrl(clip?.files.poster) ?? undefined}
          controls playsInline onError={() => setBroken(true)}
          controlsList={preview ? "nodownload noplaybackrate" : undefined} disablePictureInPicture={preview}
          onContextMenu={preview ? (e) => e.preventDefault() : undefined} className="absolute inset-0 size-full object-contain" />
      ) : fgWork ? (
        <div data-testid="program-work-state" data-work-phase={fgWork.phase} title={fgWork.rawDetail ?? fgWork.detail}
          className="absolute inset-0 flex flex-col items-center justify-center gap-3 px-6 text-center">
          {fgWork.phase === "failed" ? (
            <AlertTriangle className="size-9 text-bad" />
          ) : fgWork.phase === "waiting" ? (
            <Clock className="size-9 text-ink-soft" />
          ) : (
            <Loader2 className="size-9 animate-spin text-accent" />
          )}
          <span className="text-xl font-extrabold leading-tight text-ink">{fgWork.label}</span>
          {fgWork.detail && <span className="text-[15px] text-ink-soft">{fgWork.detail}</span>}
          {cutLabel && (
            <span data-testid="program-cut-info" className="tabular rounded bg-panel-2 px-2.5 py-0.5 text-sm font-semibold text-ink ring-1 ring-rule">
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
      {videoVisible && (
        <p data-overlay data-testid="program-overlay-title" className="pointer-events-none absolute left-[11.6%] right-[11.6%] top-[14.6%] max-h-[28.5%] overflow-hidden break-words text-center text-lg font-extrabold leading-tight text-white [text-shadow:0_1px_3px_rgb(0_0_0/0.8)]">
          {title}
        </p>
      )}
      {guides && videoVisible && <SafeZones />}
    </div>
  );
}

export function ProgramPanel() {
  const state = useGrefier((s) => s.state);
  const selectedId = useGrefier((s) => s.selectedClipId);
  const selectedMomentId = useGrefier((s) => s.selectedMomentId);
  const programSeek = useGrefier((s) => s.programSeek);
  const apply = useGrefier((s) => s.apply);
  const target = programTarget(state, selectedId, selectedMomentId);
  const clip = target.clip;
  const edit = target.edit;
  const work = programWorkState(state, selectedId, selectedMomentId);
  const moment = target.moment ?? (work?.scope === "foreground" ? work.moment : null);
  const title = momentTitle(moment, clip);
  const seekMatchesClip = !!programSeek && !!clip && programSeek.clipId === clip.id && (
    !programSeek.editId || (!!edit && clip.edit_id === edit.id && programSeek.editId === edit.id)
  );
  const seekMatchesEditOnly = !!programSeek && !clip && !!edit && programSeek.editId === edit.id;
  const seek = seekMatchesClip || seekMatchesEditOnly ? programSeek : null;
  const videoSeek = seekMatchesClip && (!programSeek.editId || (!!clip && !!edit && clip.edit_id === edit.id))
    ? programSeek
    : null;
  const cut = seek && edit && seek.cutIndex != null ? edit.cuts[seek.cutIndex] : null;
  const cutLabel = seek
    ? cut ? `${duration(seek.offsetS)} · ${ANGLE_LABEL[cut.angle] ?? cut.angle}` : `Poziție ${duration(seek.offsetS)}`
    : null;
  const [guides, setGuides] = useState(true);
  const startedAt = state?.clock.started_at ?? "";
  const decisionKey = clip && startedAt ? `${startedAt}::${clip.id}` : null;
  const inFlightRef = useRef<Set<string>>(new Set());
  const [busyKeys, setBusyKeys] = useState<Set<string>>(() => new Set());
  const [noteState, setNoteState] = useState<{ key: string; text: string } | null>(null);
  const busy = !!decisionKey && busyKeys.has(decisionKey);
  const note = noteState && decisionKey && noteState.key === decisionKey ? noteState.text : null;
  const example = state?.clock.mode === "example";
  const canDecide = !!clip && clip.status !== "rendering" && clip.status !== "sent" && !busy;
  const approved = clip?.status === "approved";
  const rejected = clip?.status === "rejected";
  const bgWork = work?.scope === "background" ? work : null;

  const decide = useCallback(async (kind: "approve" | "reject") => {
    if (!clip || !decisionKey || !canDecide || inFlightRef.current.has(decisionKey)) return;
    const reqKey = decisionKey;
    const reqClip = clip;
    const reqStartedAt = startedAt;
    const reqNowT = state?.clock.now_t ?? 0;
    setNoteState((cur) => (cur?.key === reqKey ? null : cur));
    const status: ClipStatus = kind === "approve" ? "approved" : "rejected";
    if (reqClip.status === status) return;
    if (example) {
      // modul exemplu nu are comenzi (contract §5): schimbarea rămâne doar în interfață
      apply({ type: "clip.updated", seq: -1, t: reqNowT, data: { ...reqClip, status } });
      setNoteState({ key: reqKey, text: "Mod exemplu: schimbarea rămâne doar pe ecran." });
      return;
    }
    inFlightRef.current.add(reqKey);
    setBusyKeys((cur) => {
      const next = new Set(cur);
      next.add(reqKey);
      return next;
    });
    try {
      const updated = await (kind === "approve" ? approveClip(reqClip.id) : rejectClip(reqClip.id));
      const curState = useGrefier.getState().state;
      if (!curState || curState.clock.started_at !== reqStartedAt) return;
      // WebSocket-ul e autoritar: dacă un clip.updated a venit cât a durat cererea,
      // răspunsul HTTP (mai vechi) nu îl mai suprascrie
      const now = curState.clips.find((c) => c.id === reqClip.id);
      if (now === reqClip) apply({ type: "clip.updated", seq: -1, t: curState.clock.now_t ?? reqNowT, data: updated });
    } catch (e) {
      const curState = useGrefier.getState().state;
      if (curState?.clock.started_at === reqStartedAt) {
        setNoteState({ key: reqKey, text: (e as Error).message });
      }
    } finally {
      inFlightRef.current.delete(reqKey);
      setBusyKeys((cur) => {
        if (!cur.has(reqKey)) return cur;
        const next = new Set(cur);
        next.delete(reqKey);
        return next;
      });
    }
  }, [clip, decisionKey, canDecide, startedAt, example, apply, state?.clock.now_t]);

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

  const bgText = bgWork
    ? (bgWork.detail ? `${bgWork.label.replace(/…$/, "")}: ${bgWork.detail}` : bgWork.label)
    : "";

  return (
    <PanelFrame testId="panel-program" dataClipId={clip?.id} title={<>Program{clip && <span className="tabular ml-2 font-semibold text-ink-muted">{wallClock(clip.created_at)} · {num(clip.duration_s, 1)} s</span>}</>}
      aside={
        <div className="flex items-center gap-2 2xl:gap-3">
          {bgWork && (
            <span data-testid="program-bg-work" data-work-phase={bgWork.phase} title={bgWork.rawDetail ?? bgWork.detail}
              className={cn(
                "inline-flex max-w-[180px] items-center gap-1.5 truncate rounded bg-panel-2 px-2 py-0.5 text-sm font-semibold ring-1 ring-inset 2xl:max-w-[260px] 2xl:px-2.5",
                bgWork.phase === "failed"
                  ? "text-bad ring-bad/40"
                  : "text-ink-soft ring-white/20",
              )}>
              {bgWork.phase === "failed" ? (
                <AlertTriangle className="size-3.5 shrink-0 text-bad" />
              ) : bgWork.phase === "waiting" ? (
                <Clock className="size-3.5 shrink-0 text-ink-soft" />
              ) : (
                <Loader2 className="size-3.5 shrink-0 animate-spin text-ink-soft" />
              )}
              <span className="truncate">{bgText}</span>
            </span>
          )}
          <label className="flex shrink-0 cursor-pointer items-center gap-1.5 text-ink-soft">
            <input type="checkbox" checked={guides} onChange={(e) => setGuides(e.target.checked)} className="accent-[var(--color-accent)]" />
            Zone rezervate
          </label>
        </div>
      }>
      {/* containerul dă monitorului înălțimea: 9:16 cât încape, cu coloana de scor min 260 px (<2xl) / 280 px (2xl) */}
      <div className="h-full [container-type:size]">
      <div className="flex h-full min-h-0 gap-3 p-2.5 2xl:gap-4 2xl:p-3">
        <div className="flex h-full min-h-0 shrink-0 items-start justify-center">
          <ClipMonitor clip={clip} title={title} guides={guides} seek={seek} videoSeek={videoSeek} cutLabel={cutLabel} work={work} />
        </div>

        <div className="flex min-w-[260px] flex-1 flex-col gap-2.5 overflow-y-auto 2xl:min-w-[280px] 2xl:gap-4">
          <div className="flex flex-col gap-1 2xl:gap-1.5">
            <h3 data-testid="moment-title" className="text-lg font-extrabold leading-tight text-balance text-ink 2xl:text-xl">{title}</h3>
            {clip && (
              <>
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  <StatusBadge testId="clip-status" tone={STATUS_TONE[clip.status]}>{CLIP_STATUS_LABEL[clip.status]}</StatusBadge>
                  <span title={RIGHTS_LABEL[clip.rights]} className={clip.rights === "organizer_preview" ? "text-warn" : "text-ink-muted"}>{RIGHTS_SHORT[clip.rights]}</span>
                  <span className="tabular text-ink-muted">{num(clip.duration_s, 1)} s</span>
                </div>
                <div className="flex">
                  <span data-testid="ai-disclosure" className="rounded px-2 py-0.5 text-sm text-ink-soft ring-1 ring-inset ring-rule/70">
                    Montat automat cu AI
                  </span>
                </div>
              </>
            )}
          </div>

          {moment && moment.score ? (
            <>
              <div className="flex items-end gap-4 2xl:gap-5">
                <div data-testid="score-total" className="tabular leading-none">
                  <span className={cn("text-5xl font-extrabold tracking-tight 2xl:text-6xl", (moment.score_total ?? 0) >= 70 ? "text-accent" : "text-ink")}>
                    {Math.round(moment.score_total ?? 0)}
                  </span>
                  <span className="ml-1 text-lg font-semibold text-ink-muted">/100</span>
                </div>
                <div data-testid="confidence" className="tabular pb-0.5 leading-tight 2xl:pb-1">
                  <div className={cn("text-xl font-bold 2xl:text-2xl", (moment.confidence ?? 0) >= 0.6 ? "text-ink" : "text-warn")}>{num(moment.confidence ?? 0, 2)}</div>
                  <div className="text-sm text-ink-muted">încredere</div>
                </div>
              </div>

              <ul data-testid="score-parts" className="flex flex-col gap-1.5 2xl:gap-2.5">
                {PARTS.map((p) => {
                  const v = moment.score?.[p.key] ?? 0;
                  return (
                    <li key={p.key} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-0.5 2xl:gap-y-1">
                      <span className="truncate text-[14px] text-ink-soft 2xl:text-[15px]">{p.label}</span>
                      <span className="tabular text-[14px] font-semibold text-ink 2xl:text-[15px]">{num(v, 0)}<span className="text-ink-muted">/{p.max}</span></span>
                      <div className="col-span-2 h-2 overflow-hidden rounded-full bg-panel-2">
                        <div className="h-full rounded-full bg-accent/75" style={{ width: `${Math.min(100, (v / p.max) * 100)}%` }} />
                      </div>
                    </li>
                  );
                })}
              </ul>

              <p className="text-[14px] leading-snug text-ink-soft 2xl:text-base 2xl:leading-relaxed">{moment.reason}</p>
            </>
          ) : (
            clip && <p className="text-ink-muted">Clip tăiat la cerere, fără fază: nu are scor.</p>
          )}

          <div className="flex flex-col gap-1.5 border-t border-rule pt-2.5 2xl:gap-2 2xl:pt-4">
            <div className="flex gap-1.5 2xl:gap-2">
              {approved ? (
                <button data-testid="approve" disabled
                  className="flex flex-1 items-center justify-center gap-1 rounded bg-ok/15 px-2 py-1.5 font-bold text-ok ring-1 ring-inset ring-ok/40 2xl:gap-1.5 2xl:px-3 2xl:py-2">
                  <Check className="size-4 shrink-0" /> Aprobat
                </button>
              ) : (
                <button data-testid="approve" disabled={!canDecide} onClick={() => void decide("approve")}
                  className="flex flex-1 items-center justify-center gap-1 rounded bg-accent px-2 py-1.5 font-bold text-accent-ink transition-colors hover:bg-[#ffe066] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-40 2xl:gap-1.5 2xl:px-3 2xl:py-2">
                  <Check className="size-4 shrink-0" /> Aprobă <kbd className="ml-0.5 rounded-sm bg-black/15 px-1 text-[13px] 2xl:ml-1">A</kbd>
                </button>
              )}
              {rejected ? (
                <button data-testid="reject" disabled
                  className="flex flex-1 items-center justify-center gap-1 rounded bg-bad/15 px-2 py-1.5 font-bold text-bad ring-1 ring-inset ring-bad/40 2xl:gap-1.5 2xl:px-3 2xl:py-2">
                  <X className="size-4 shrink-0" /> Respins
                </button>
              ) : (
                <button data-testid="reject" disabled={!canDecide} onClick={() => void decide("reject")}
                  className="flex flex-1 items-center justify-center gap-1 rounded bg-panel-2 px-2 py-1.5 font-bold text-ink ring-1 ring-rule transition-colors hover:bg-[#34343a] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-40 2xl:gap-1.5 2xl:px-3 2xl:py-2">
                  <X className="size-4 shrink-0" /> Respinge <kbd className="ml-0.5 rounded-sm bg-white/10 px-1 text-[13px] 2xl:ml-1">R</kbd>
                </button>
              )}
            </div>
            <Link to={buildPhoneUrl({ clipId: clip?.id })}
              className="flex items-center justify-center gap-1.5 rounded px-3 py-1.5 font-semibold text-ink-soft ring-1 ring-rule transition-colors hover:text-accent focus-visible:outline-2 focus-visible:outline-accent 2xl:py-2">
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
