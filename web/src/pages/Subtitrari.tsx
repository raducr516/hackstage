import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Check, Film, Loader2, Monitor, Pause, Play, Plus, RotateCcw, Smartphone, Trash2, Volume2, VolumeX,
} from "lucide-react";
import { PanelFrame } from "@/components/PanelFrame";
import { SafeZones } from "@/components/SafeZones";
import { StatusBadge } from "@/components/StatusBadge";
import { mediaUrl, updateClipStyle, updateClipTexts } from "@/lib/api";
import type { Clip } from "@/lib/contract";
import {
  CLIP_STATUS_LABEL, clipEdit, clipMoment, momentTitle, programClip, STATUS_TONE,
} from "@/lib/derive";
import { num, timecode } from "@/lib/format";
import {
  activeCueAt, cleanCuesForApi, deriveClipSubtitles, normalizeStyleVariant, sameCues,
  styleDisplayName, subtitleWordWindow, type EditableCue, type StyleVariant,
} from "@/lib/subtitles";
import { cn } from "@/lib/utils";
import { useGrefier } from "@/store/state";

type PreviewScale = "screen" | "phone";

const TOP_TEXT_SOFT_LIMIT = 60;
const AI_MARK = "Montat automat cu AI";

let nextManualCueSeq = 1;

function StylePreviewCard({
  variant,
  activeStyle,
  clip,
  videoSrc,
  posterSrc,
  topText,
  nameBand,
  cue,
  playheadS,
  guides,
  scale,
  muted,
  videoRef,
  onVideoError,
  videoBroken,
  onChooseStyle,
  styleBusy,
}: {
  variant: StyleVariant;
  activeStyle: StyleVariant;
  clip: Clip | null;
  videoSrc: string | null;
  posterSrc: string | null;
  topText: string;
  nameBand: string;
  cue: EditableCue | null;
  playheadS: number;
  guides: boolean;
  scale: PreviewScale;
  muted: boolean;
  videoRef: React.RefObject<HTMLVideoElement | null>;
  onVideoError: () => void;
  videoBroken: boolean;
  onChooseStyle: (v: StyleVariant) => void;
  styleBusy: boolean;
}) {
  const isLabel = variant === "label";
  const isActive = activeStyle === variant;
  const isOrganizerPreview = clip?.rights === "organizer_preview";
  const hasVideo = !!videoSrc && !videoBroken;

  const wordWindow = useMemo(
    () => (cue && cue.text.trim() ? subtitleWordWindow(cue, playheadS) : null),
    [cue, playheadS],
  );

  // Dimensiune cadru 9:16: „Scară ecran” ocupă toată înălțimea panoului;
  // „Scară telefon” fixează proporția reală de telefon ca mărimile și culorile să fie judecate ca pe telefon.
  const frameSizeClass =
    scale === "phone"
      ? "h-[min(460px,100%)] 2xl:h-[min(560px,100%)]"
      : "h-full max-h-full";

  return (
    <div
      data-testid={`preview-card-${variant}`}
      className="flex h-full min-h-0 flex-1 flex-col items-center gap-2"
    >
      <div className="flex w-full max-w-[360px] shrink-0 items-center justify-between gap-2 px-1">
        <div className="flex min-w-0 items-baseline gap-2">
          <span className="text-[15px] font-bold text-ink">{styleDisplayName(variant)}</span>
          <span className="truncate text-[13px] text-ink-muted">
            {isLabel ? "editorial, curat" : "dinamic, mobil"}
          </span>
        </div>
        {isActive && (
          <StatusBadge testId={`active-style-badge-${variant}`} tone="accent">
            Stil activ
          </StatusBadge>
        )}
      </div>

      <div className="flex min-h-0 w-full flex-1 items-center justify-center">
        <div
          data-testid={`preview-frame-${variant}`}
          data-scale={scale}
          className={cn(
            "relative aspect-[9/16] max-w-full overflow-hidden rounded-sm bg-black ring-1 ring-white/25 shadow-[0_0_0_1px_#000,0_8px_24px_rgb(0_0_0/0.6)]",
            frameSizeClass,
          )}
        >
          {hasVideo && videoSrc ? (
            <video
              ref={videoRef}
              key={`${clip?.id ?? ""}:${videoSrc}:${variant}`}
              data-testid={`preview-video-${variant}`}
              src={videoSrc}
              poster={posterSrc ?? undefined}
              playsInline
              muted={variant === "ugc" || muted}
              onError={onVideoError}
              controlsList={isOrganizerPreview ? "nodownload noplaybackrate" : undefined}
              disablePictureInPicture={isOrganizerPreview}
              onContextMenu={isOrganizerPreview ? (e) => e.preventDefault() : undefined}
              className="absolute inset-0 size-full object-cover"
            />
          ) : (
            <div
              aria-hidden="true"
              className="absolute inset-0 bg-[radial-gradient(ellipse_at_50%_30%,#2a2438_0%,#15151a_52%,#09090b_100%)]"
            />
          )}

          {/* Zona sigură superioară (14,5%..43%, stânga/dreapta 11,6%) — strict în interiorul SafeZones union */}
          <div
            data-testid={`preview-top-zone-${variant}`}
            className="pointer-events-none absolute left-[11.8%] right-[11.8%] top-[14.8%] bottom-[57%] flex flex-col items-center justify-start gap-1.5"
          >
            {isOrganizerPreview && (
              <div className="flex w-full justify-end">
                <span
                  data-testid={`preview-watermark-${variant}`}
                  className="rounded-xs bg-black/70 px-1.5 py-0.5 text-[13px] font-semibold leading-none text-warn ring-1 ring-warn/40"
                >
                  folosit doar la HACKSTAGE
                </span>
              </div>
            )}

            {topText.trim() && (
              <p
                data-testid={`preview-top-text-${variant}`}
                className={cn(
                  "max-w-full break-words text-center leading-snug",
                  isLabel
                    ? "text-[15px] font-bold tracking-tight text-white [text-shadow:0_2px_6px_rgb(0_0_0/0.9)] 2xl:text-[17px]"
                    : "rounded-md border border-accent/80 bg-black/85 px-2.5 py-1 text-[14px] font-extrabold uppercase tracking-tight text-white shadow-md 2xl:text-[16px]",
                )}
              >
                {topText.trim()}
              </p>
            )}

            {nameBand.trim() && (
              <p
                data-testid={`preview-name-band-${variant}`}
                className={cn(
                  "max-w-full break-words text-center leading-tight",
                  isLabel
                    ? "border-l-2 border-accent bg-black/55 px-2 py-0.5 text-[13px] font-semibold text-ink"
                    : "rounded-xs bg-accent/95 px-2 py-0.5 text-[13px] font-extrabold uppercase tracking-wide text-accent-ink",
                )}
              >
                {nameBand.trim()}
              </p>
            )}
          </div>

          {/* Zona sigură mediană-jos (44,5%..64,5%, stânga 11,8%, dreapta 28,6% ferit de coloana TikTok 27,8%) */}
          <div
            data-testid={`preview-bottom-zone-${variant}`}
            className="pointer-events-none absolute left-[11.8%] right-[28.6%] top-[44.5%] bottom-[35.8%] flex flex-col items-start justify-end gap-1.5"
          >
            {wordWindow && wordWindow.words.length > 0 && (
              <div
                data-testid={`preview-subtitle-${variant}`}
                className={cn(
                  "max-w-full break-words leading-snug",
                  isLabel
                    ? "rounded-xs bg-black/60 px-2 py-1 text-[14px] font-semibold text-white [text-shadow:0_1px_3px_rgb(0_0_0/0.85)]"
                    : "rounded-md bg-black/85 px-2 py-1 text-[14px] font-extrabold uppercase tracking-tight text-white ring-1 ring-white/15",
                )}
              >
                {wordWindow.words.map((word, i) => {
                  const active = i === wordWindow.activeIndex;
                  return (
                    <span key={`${i}-${word}`}>
                      <span
                        data-active-word={active ? "true" : undefined}
                        className={cn(
                          "inline-block",
                          active && isLabel && "underline decoration-accent decoration-2 underline-offset-4",
                          active && !isLabel && "rounded-xs bg-accent px-1 text-accent-ink",
                        )}
                      >
                        {word}
                      </span>
                      {i < wordWindow.words.length - 1 ? " " : ""}
                    </span>
                  );
                })}
              </div>
            )}

            <span
              data-testid={`preview-ai-mark-${variant}`}
              className="rounded-xs bg-black/65 px-1.5 py-0.5 text-[13px] font-medium leading-tight text-ink-soft"
            >
              {AI_MARK}
            </span>
          </div>

          {guides && <SafeZones testId={`safe-zones-${variant}`} />}
        </div>
      </div>

      <div className="flex w-full max-w-[360px] shrink-0 justify-center">
        {isActive ? (
          <button
            type="button"
            disabled
            data-testid={`choose-style-${variant}`}
            className="flex w-full items-center justify-center gap-1.5 rounded bg-accent/15 px-3 py-1.5 text-sm font-bold text-accent ring-1 ring-inset ring-accent/50"
          >
            <Check className="size-4 shrink-0" /> Stil activ ({styleDisplayName(variant)})
          </button>
        ) : (
          <button
            type="button"
            disabled={!clip || styleBusy}
            data-testid={`choose-style-${variant}`}
            onClick={() => onChooseStyle(variant)}
            className="flex w-full items-center justify-center gap-1.5 rounded bg-panel-2 px-3 py-1.5 text-sm font-semibold text-ink ring-1 ring-rule transition-colors hover:bg-[#34343a] hover:text-accent disabled:cursor-not-allowed disabled:opacity-40"
          >
            {styleBusy ? <Loader2 className="size-4 animate-spin" /> : null}
            Alege {styleDisplayName(variant)}
          </button>
        )}
      </div>
    </div>
  );
}

export function Subtitrari() {
  const state = useGrefier((s) => s.state);
  const selectedClipId = useGrefier((s) => s.selectedClipId);
  const selectClip = useGrefier((s) => s.selectClip);
  const apply = useGrefier((s) => s.apply);

  const clips = useMemo(() => (state ? [...state.clips].reverse() : []), [state]);
  const clip = useMemo(() => programClip(state, selectedClipId), [state, selectedClipId]);
  const edit = useMemo(() => clipEdit(state, clip), [state, clip]);
  const moment = useMemo(() => clipMoment(state, clip), [state, clip]);
  const startedAt = state?.clock.started_at ?? "";
  const isExample = state?.clock.mode === "example";

  const baseSubtitles = useMemo(
    () => deriveClipSubtitles(clip, edit, state?.journal ?? []),
    [clip, edit, state?.journal],
  );
  const clipStyle: StyleVariant = useMemo(
    () => normalizeStyleVariant(clip?.style_id, clip?.profile_id),
    [clip?.style_id, clip?.profile_id],
  );

  const [guides, setGuides] = useState(true);
  const [scale, setScale] = useState<PreviewScale>("screen");

  // Draftul textelor clipului curent
  const [draftTopText, setDraftTopText] = useState("");
  const [draftNameBand, setDraftNameBand] = useState("");
  const [draftPostText, setDraftPostText] = useState("");
  const [draftSubtitles, setDraftSubtitles] = useState<EditableCue[]>([]);
  const draftContextKeyRef = useRef<string>("");

  const [applying, setApplying] = useState(false);
  const [styleBusy, setStyleBusy] = useState(false);
  const [noteState, setNoteState] = useState<{ key: string; text: string; isError: boolean } | null>(null);
  const applyInFlightRef = useRef(false);
  const applyAbortRef = useRef<AbortController | null>(null);
  const styleInFlightRef = useRef(false);
  const styleAbortRef = useRef<AbortController | null>(null);

  // Redare sincronizată între ambele cadre 9:16
  const videoLabelRef = useRef<HTMLVideoElement | null>(null);
  const videoUgcRef = useRef<HTMLVideoElement | null>(null);
  const [videoBroken, setVideoBroken] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [muted, setMuted] = useState(true);
  const [playheadS, setPlayheadS] = useState(0);

  const contextKey = `${startedAt}::${clip?.id ?? ""}`;
  const note = noteState && noteState.key === contextKey ? noteState : null;

  const durationS = Math.max(1, clip?.duration_s ?? 20);
  const videoSrc = mediaUrl(clip?.files.clean ?? clip?.files.final);
  const posterSrc = mediaUrl(clip?.files.poster);
  const hasVideo = !!videoSrc && !videoBroken;

  // Reset draft la schimbarea clipului sau a serii
  useEffect(() => {
    const prevKey = draftContextKeyRef.current;
    const isNewContext = prevKey !== contextKey;
    if (isNewContext) {
      applyAbortRef.current?.abort();
      applyAbortRef.current = null;
      applyInFlightRef.current = false;
      setApplying(false);
      styleAbortRef.current?.abort();
      styleAbortRef.current = null;
      styleInFlightRef.current = false;
      setStyleBusy(false);

      draftContextKeyRef.current = contextKey;
      setDraftTopText(clip?.texts.top_text ?? "");
      setDraftNameBand(clip?.texts.name_band ?? "");
      setDraftPostText(clip?.texts.post_text ?? "");
      setDraftSubtitles(baseSubtitles);
      setPlaying(false);
      setPlayheadS(0);
      setVideoBroken(false);
    }
  }, [contextKey, clip, baseSubtitles]);

  // Curățare abort la demontare
  useEffect(() => {
    return () => {
      applyAbortRef.current?.abort();
      styleAbortRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    setVideoBroken(false);
  }, [videoSrc, clip?.id]);

  const isDirty = useMemo(() => {
    if (!clip) return false;
    return (
      draftTopText !== (clip.texts.top_text ?? "") ||
      draftNameBand !== (clip.texts.name_band ?? "") ||
      draftPostText !== (clip.texts.post_text ?? "") ||
      !sameCues(draftSubtitles, baseSubtitles)
    );
  }, [clip, draftTopText, draftNameBand, draftPostText, draftSubtitles, baseSubtitles]);

  // Ceas de redare: folosește video-ul real când există, altfel ceas rAF pentru previzualizare în mod exemplu
  useEffect(() => {
    if (!playing) return;
    if (hasVideo) {
      const v1 = videoLabelRef.current;
      const v2 = videoUgcRef.current;
      if (v1) void v1.play().catch(() => {});
      if (v2) void v2.play().catch(() => {});
      const onTime = () => {
        if (!v1) return;
        const t = Number.isFinite(v1.currentTime) ? v1.currentTime : 0;
        setPlayheadS(t);
        if (v2 && Math.abs(v2.currentTime - t) > 0.08) {
          v2.currentTime = t;
        }
      };
      const onEnd = () => setPlaying(false);
      v1?.addEventListener("timeupdate", onTime);
      v1?.addEventListener("ended", onEnd);
      return () => {
        v1?.removeEventListener("timeupdate", onTime);
        v1?.removeEventListener("ended", onEnd);
      };
    }

    let rafId = 0;
    let lastTs = performance.now();
    const tick = (now: number) => {
      const dt = (now - lastTs) / 1000;
      lastTs = now;
      setPlayheadS((cur) => {
        const next = cur + dt;
        if (next >= durationS) {
          setPlaying(false);
          return durationS;
        }
        return next;
      });
      rafId = requestAnimationFrame(tick);
    };
    rafId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(rafId);
  }, [playing, hasVideo, durationS]);

  const pauseBoth = useCallback(() => {
    setPlaying(false);
    videoLabelRef.current?.pause();
    videoUgcRef.current?.pause();
  }, []);

  const togglePlay = useCallback(() => {
    if (playing) {
      pauseBoth();
      return;
    }
    if (playheadS >= durationS - 0.05) {
      setPlayheadS(0);
      if (videoLabelRef.current) videoLabelRef.current.currentTime = 0;
      if (videoUgcRef.current) videoUgcRef.current.currentTime = 0;
    }
    setPlaying(true);
  }, [playing, pauseBoth, playheadS, durationS]);

  const seekBoth = useCallback((t: number) => {
    const clamped = Math.max(0, Math.min(durationS, t));
    setPlayheadS(clamped);
    for (const v of [videoLabelRef.current, videoUgcRef.current]) {
      if (!v) continue;
      if (v.readyState >= 1) {
        v.currentTime = clamped;
      } else {
        v.addEventListener("loadedmetadata", () => {
          v.currentTime = clamped;
        }, { once: true });
      }
    }
  }, [durationS]);

  const handleReset = useCallback(() => {
    if (!clip) return;
    setDraftTopText(clip.texts.top_text ?? "");
    setDraftNameBand(clip.texts.name_band ?? "");
    setDraftPostText(clip.texts.post_text ?? "");
    setDraftSubtitles(baseSubtitles);
    setNoteState(null);
  }, [clip, baseSubtitles]);

  const handleAddCue = useCallback(() => {
    const last = draftSubtitles[draftSubtitles.length - 1];
    const start = last
      ? Math.min(Math.max(0, durationS - 1), Math.round((last.end_s + 0.4) * 10) / 10)
      : Math.min(Math.max(0, durationS - 2), Math.round(Math.max(playheadS, 1) * 10) / 10);
    const end = Math.min(durationS, Math.round((start + 3.0) * 10) / 10);
    const cue: EditableCue = {
      id: `manual-${nextManualCueSeq++}`,
      start_s: start,
      end_s: Math.max(start + 0.5, end),
      text: "Replică nouă pe scenă",
      added: true,
    };
    setDraftSubtitles((cur) => [...cur, cue]);
    seekBoth(cue.start_s);
  }, [draftSubtitles, durationS, playheadS, seekBoth]);

  const handleUpdateCueText = useCallback((id: string, text: string) => {
    setDraftSubtitles((cur) => cur.map((c) => (c.id === id ? { ...c, text } : c)));
  }, []);

  const handleUpdateCueTime = useCallback((id: string, field: "start_s" | "end_s", raw: string) => {
    const val = Number(raw.replace(",", "."));
    if (!Number.isFinite(val)) return;
    const clamped = Math.max(0, Math.min(durationS, Math.round(val * 10) / 10));
    setDraftSubtitles((cur) =>
      cur.map((c) => {
        if (c.id !== id) return c;
        if (field === "start_s") {
          return { ...c, start_s: clamped, end_s: Math.max(clamped + 0.2, c.end_s) };
        }
        return { ...c, end_s: Math.max(c.start_s + 0.2, clamped) };
      }),
    );
  }, [durationS]);

  const handleDeleteCue = useCallback((id: string) => {
    setDraftSubtitles((cur) => cur.filter((c) => c.id !== id));
  }, []);

  const handleApplyTexts = useCallback(async () => {
    if (!clip || !isDirty || applyInFlightRef.current) return;
    const reqKey = contextKey;
    const reqClip = clip;
    const reqStartedAt = startedAt;
    const reqNowT = state?.clock.now_t ?? 0;
    const cleanedSubtitles = cleanCuesForApi(draftSubtitles);
    const payload = {
      top_text: draftTopText,
      name_band: draftNameBand,
      post_text: draftPostText,
      style_id: clipStyle,
      subtitles: cleanedSubtitles,
    };

    const updatedLocal: Clip = {
      ...reqClip,
      texts: {
        top_text: draftTopText,
        name_band: draftNameBand,
        post_text: draftPostText,
      },
      subtitles: cleanedSubtitles,
    };

    if (isExample) {
      apply({ type: "clip.updated", seq: -1, t: reqNowT, data: updatedLocal });
      setNoteState({ key: reqKey, text: "Mod exemplu: modificările sunt doar pe ecran.", isError: false });
      return;
    }

    applyInFlightRef.current = true;
    setApplying(true);
    setNoteState(null);
    const ctrl = new AbortController();
    applyAbortRef.current = ctrl;

    try {
      const res = await updateClipTexts(reqClip.id, payload, ctrl.signal);
      const curState = useGrefier.getState().state;
      if (!curState || curState.clock.started_at !== reqStartedAt) return;
      const curClip = curState.clips.find((c) => c.id === reqClip.id);
      if ("fallback" in res) {
        if (curClip === reqClip) {
          apply({ type: "clip.updated", seq: -1, t: curState.clock.now_t ?? reqNowT, data: updatedLocal });
        }
        setNoteState({
          key: reqKey,
          text: "Serverul nu aplică încă textele; previzualizarea e actualizată local.",
          isError: false,
        });
      } else {
        const nextClip = res.clip ? { ...res.clip, subtitles: res.clip.subtitles ?? cleanedSubtitles } : updatedLocal;
        if (curClip === reqClip) {
          apply({ type: "clip.updated", seq: -1, t: curState.clock.now_t ?? reqNowT, data: nextClip });
        }
        setNoteState({ key: reqKey, text: "Textele au fost aplicate pe clip.", isError: false });
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      const curState = useGrefier.getState().state;
      if (curState?.clock.started_at === reqStartedAt) {
        setNoteState({ key: reqKey, text: (err as Error).message, isError: true });
      }
    } finally {
      if (applyAbortRef.current === ctrl) {
        applyAbortRef.current = null;
        applyInFlightRef.current = false;
        setApplying(false);
      }
    }
  }, [
    clip, isDirty, contextKey, startedAt, state?.clock.now_t,
    draftTopText, draftNameBand, draftPostText, draftSubtitles, clipStyle, isExample, apply,
  ]);

  const handleChooseStyle = useCallback(async (nextStyle: StyleVariant) => {
    if (!clip || nextStyle === clipStyle || styleInFlightRef.current) return;
    const reqKey = contextKey;
    const reqClip = clip;
    const reqStartedAt = startedAt;
    const reqNowT = state?.clock.now_t ?? 0;
    const updatedLocal: Clip = { ...reqClip, style_id: nextStyle };

    if (isExample) {
      apply({ type: "clip.updated", seq: -1, t: reqNowT, data: updatedLocal });
      setNoteState({
        key: reqKey,
        text: `Mod exemplu: stilul activ a fost schimbat la ${styleDisplayName(nextStyle)}.`,
        isError: false,
      });
      return;
    }

    styleInFlightRef.current = true;
    setStyleBusy(true);
    setNoteState(null);
    const ctrl = new AbortController();
    styleAbortRef.current = ctrl;

    try {
      const res = await updateClipStyle(reqClip.id, nextStyle, ctrl.signal);
      const curState = useGrefier.getState().state;
      if (!curState || curState.clock.started_at !== reqStartedAt) return;
      const curClip = curState.clips.find((c) => c.id === reqClip.id);
      if ("fallback" in res) {
        if (curClip === reqClip) {
          apply({ type: "clip.updated", seq: -1, t: curState.clock.now_t ?? reqNowT, data: updatedLocal });
        }
        setNoteState({
          key: reqKey,
          text: `Stil schimbat local la ${styleDisplayName(nextStyle)} (serverul nu aplică încă stilul).`,
          isError: false,
        });
      } else {
        const nextClip = res.clip ?? updatedLocal;
        if (curClip === reqClip) {
          apply({ type: "clip.updated", seq: -1, t: curState.clock.now_t ?? reqNowT, data: nextClip });
        }
        setNoteState({
          key: reqKey,
          text: `Stilul clipului a fost schimbat la ${styleDisplayName(nextStyle)}.`,
          isError: false,
        });
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      const curState = useGrefier.getState().state;
      if (curState?.clock.started_at === reqStartedAt) {
        setNoteState({ key: reqKey, text: (err as Error).message, isError: true });
      }
    } finally {
      if (styleAbortRef.current === ctrl) {
        styleAbortRef.current = null;
        styleInFlightRef.current = false;
        setStyleBusy(false);
      }
    }
  }, [clip, clipStyle, contextKey, startedAt, state?.clock.now_t, isExample, apply]);

  // Replica activă la timpul curent (sau prima replică când suntem în pauză la secunda 0, ca să fie vizibilă în previzualizare)
  const activeCue = useMemo(() => {
    const hit = activeCueAt(draftSubtitles, playheadS);
    if (hit) return hit;
    if (!playing && playheadS === 0 && draftSubtitles.length > 0) return draftSubtitles[0];
    return null;
  }, [draftSubtitles, playheadS, playing]);

  const topOverLimit = draftTopText.length > TOP_TEXT_SOFT_LIMIT;
  const hasAiDisclosure = draftPostText.toLowerCase().includes("montat automat cu ai");

  return (
    <main data-testid="page-subtitrari" className="flex min-h-0 flex-1 flex-col overflow-hidden bg-bg">
      {/* Antet compact + selector clip + comutatoare Zone rezervate și Scară */}
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-rule bg-panel px-4 py-2">
        <div className="flex min-w-0 items-center gap-3">
          <h1 className="whitespace-nowrap text-lg font-extrabold tracking-tight text-ink">
            Subtitrări
          </h1>

          {clips.length > 0 ? (
            <div className="flex min-w-0 items-center gap-2">
              <select
                id="subtitrari-clip-select"
                aria-label="Alege clipul"
                data-testid="clip-selector"
                value={clip?.id ?? ""}
                onChange={(e) => selectClip(e.target.value || null)}
                className="max-w-[340px] truncate rounded bg-bg px-2.5 py-1 text-sm font-semibold text-ink ring-1 ring-rule focus:outline-2 focus:outline-accent 2xl:max-w-[440px]"
              >
                {clips.map((c, idx) => {
                  const m = clipMoment(state, c);
                  const label = momentTitle(m, c);
                  const score = m ? ` · ${Math.round(m.score_total)}/100` : "";
                  const st = styleDisplayName(normalizeStyleVariant(c.style_id, c.profile_id));
                  return (
                    <option key={c.id} value={c.id}>
                      #{clips.length - idx} {label} · {num(c.duration_s, 1)} s{score} · {st}
                    </option>
                  );
                })}
              </select>
              {clip && (
                <>
                  <StatusBadge testId="subtitles-clip-status" tone={STATUS_TONE[clip.status]}>
                    {CLIP_STATUS_LABEL[clip.status]}
                  </StatusBadge>
                  <span
                    data-testid="subtitles-clip-style"
                    className="whitespace-nowrap rounded bg-panel-2 px-2 py-0.5 text-sm font-semibold text-ink-soft ring-1 ring-inset ring-rule"
                  >
                    Stil: {styleDisplayName(clipStyle)}
                  </span>
                </>
              )}
            </div>
          ) : (
            <span className="text-sm text-ink-muted">Niciun clip în coadă încă</span>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-4">
          <label className="flex cursor-pointer items-center gap-2 whitespace-nowrap text-sm text-ink-soft">
            <input
              type="checkbox"
              data-testid="toggle-safe-zones"
              checked={guides}
              onChange={(e) => setGuides(e.target.checked)}
              className="accent-[var(--color-accent)]"
            />
            Zone rezervate
          </label>

          <div
            role="group"
            aria-label="Scara previzualizării"
            className="flex items-center rounded bg-bg p-0.5 ring-1 ring-rule"
          >
            <button
              type="button"
              data-testid="scale-screen"
              aria-pressed={scale === "screen"}
              onClick={() => setScale("screen")}
              className={cn(
                "flex items-center gap-1.5 whitespace-nowrap rounded-xs px-2.5 py-1 text-sm font-semibold transition-colors",
                scale === "screen"
                  ? "bg-accent/20 text-accent ring-1 ring-inset ring-accent/60"
                  : "text-ink-soft hover:text-ink",
              )}
            >
              <Monitor className="size-4 shrink-0" /> Scară ecran
            </button>
            <button
              type="button"
              data-testid="scale-phone"
              aria-pressed={scale === "phone"}
              onClick={() => setScale("phone")}
              className={cn(
                "flex items-center gap-1.5 whitespace-nowrap rounded-xs px-2.5 py-1 text-sm font-semibold transition-colors",
                scale === "phone"
                  ? "bg-accent/20 text-accent ring-1 ring-inset ring-accent/60"
                  : "text-ink-soft hover:text-ink",
              )}
            >
              <Smartphone className="size-4 shrink-0" /> Scară telefon
            </button>
          </div>
        </div>
      </div>

      {/* Corpul ecranului: stânga editor texte + subtitrări pe timp, dreapta 2 cadre 9:16 side-by-side */}
      {!clip ? (
        <div className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center text-ink-muted">
          <Film className="size-8" />
          <p className="text-base text-ink-soft">
            Alege un clip din coadă sau așteaptă primul clip gata pentru a edita textele și subtitrările.
          </p>
        </div>
      ) : (
        <div className="grid min-h-0 flex-1 grid-cols-[minmax(400px,42%)_minmax(0,1fr)] gap-px bg-rule 2xl:grid-cols-[minmax(480px,40%)_minmax(0,1fr)]">
          {/* Panoul din stânga: Lista textelor clipului + subtitrări pe timp + Aplică textele */}
          <PanelFrame
            testId="panel-subtitles-editor"
            dataClipId={clip.id}
            title="Textele clipului"
            aside={
              moment ? (
                <span className="tabular whitespace-nowrap text-sm text-ink-soft">
                  Scor {Math.round(moment.score_total)}/100 · {num(clip.duration_s, 1)} s
                </span>
              ) : (
                <span className="tabular whitespace-nowrap text-sm text-ink-soft">
                  {num(clip.duration_s, 1)} s
                </span>
              )
            }
          >
            <div className="flex h-full min-h-0 flex-col">
              <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3 2xl:space-y-4 2xl:p-4">
                {/* 1. Textul de sus */}
                <div className="space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <label htmlFor="input-top-text" className="text-sm font-bold text-ink">
                      Textul de sus
                    </label>
                    <span
                      data-testid="top-text-counter"
                      className={cn(
                        "tabular text-[13px] font-medium",
                        topOverLimit ? "text-warn" : "text-ink-muted",
                      )}
                    >
                      {draftTopText.length} / {TOP_TEXT_SOFT_LIMIT} car.
                    </span>
                  </div>
                  <input
                    id="input-top-text"
                    data-testid="input-top-text"
                    type="text"
                    value={draftTopText}
                    onChange={(e) => setDraftTopText(e.target.value)}
                    placeholder="Titlu scurt pe clip (maxim 3 rânduri)"
                    className="w-full rounded bg-bg px-3 py-2 text-[15px] text-ink ring-1 ring-rule placeholder:text-ink-muted/70 focus:outline-2 focus:outline-accent"
                  />
                  {topOverLimit && (
                    <p data-testid="top-text-warning" className="text-[13px] text-warn">
                      Peste 60 de caractere: verifică să rămână în cel mult 3 rânduri în zona sigură.
                    </p>
                  )}
                </div>

                {/* 2. Banda cu numele */}
                <div className="space-y-1">
                  <label htmlFor="input-name-band" className="block text-sm font-bold text-ink">
                    Banda cu numele
                  </label>
                  <input
                    id="input-name-band"
                    data-testid="input-name-band"
                    type="text"
                    value={draftNameBand}
                    onChange={(e) => setDraftNameBand(e.target.value)}
                    placeholder="ex. Nume artist / trupă pe scenă"
                    className="w-full rounded bg-bg px-3 py-2 text-[15px] text-ink ring-1 ring-rule placeholder:text-ink-muted/70 focus:outline-2 focus:outline-accent"
                  />
                </div>

                {/* 3. Textul de postare */}
                <div className="space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <label htmlFor="input-post-text" className="text-sm font-bold text-ink">
                      Textul de postare
                    </label>
                    <span
                      className={cn(
                        "text-[13px] font-medium",
                        hasAiDisclosure ? "text-ink-muted" : "text-warn",
                      )}
                    >
                      {hasAiDisclosure ? AI_MARK : "Lipsește „Montat automat cu AI”"}
                    </span>
                  </div>
                  <textarea
                    id="input-post-text"
                    data-testid="input-post-text"
                    rows={2}
                    value={draftPostText}
                    onChange={(e) => setDraftPostText(e.target.value)}
                    placeholder="Descrierea postării (păstrează „Montat automat cu AI.”)"
                    className="w-full resize-none rounded bg-bg px-3 py-2 text-[14px] leading-snug text-ink ring-1 ring-rule placeholder:text-ink-muted/70 focus:outline-2 focus:outline-accent"
                  />
                </div>

                {/* 4. Lista subtitrărilor pe timp */}
                <div className="space-y-2 border-t border-rule pt-3">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-baseline gap-2">
                      <h3 className="text-sm font-bold text-ink">Subtitrări pe timp</h3>
                      <span className="tabular text-[13px] text-ink-muted">
                        {draftSubtitles.length} {draftSubtitles.length === 1 ? "replică" : "replici"}
                      </span>
                    </div>
                    <button
                      type="button"
                      data-testid="add-cue"
                      onClick={handleAddCue}
                      className="flex items-center gap-1 rounded bg-panel-2 px-2.5 py-1 text-sm font-semibold text-ink ring-1 ring-rule transition-colors hover:bg-[#34343a] hover:text-accent"
                    >
                      <Plus className="size-4 shrink-0" /> Adaugă replică
                    </button>
                  </div>

                  {draftSubtitles.length === 0 ? (
                    <div
                      data-testid="subtitles-empty"
                      className="flex flex-col items-start gap-2 rounded bg-bg/70 p-3 ring-1 ring-rule/70"
                    >
                      <p className="text-sm text-ink-soft">
                        Fără porțiuni vorbite în acest clip.
                      </p>
                      <p className="text-[13px] text-ink-muted">
                        Poți adăuga o replică manual pentru testare sau corectare.
                      </p>
                    </div>
                  ) : (
                    <ul data-testid="subtitles-list" className="space-y-2">
                      {draftSubtitles.map((cue) => {
                        const isActive = activeCue?.id === cue.id;
                        return (
                          <li
                            key={cue.id}
                            data-testid="subtitle-row"
                            data-cue-id={cue.id}
                            data-active={isActive ? "true" : "false"}
                            className={cn(
                              "rounded p-2 ring-1 transition-colors",
                              isActive
                                ? "bg-accent/[0.08] ring-accent/70"
                                : "bg-bg/80 ring-rule/80",
                            )}
                          >
                            <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
                              <button
                                type="button"
                                data-testid="cue-jump"
                                onClick={() => seekBoth(cue.start_s)}
                                title="Sari la această replică în previzualizare"
                                className={cn(
                                  "tabular rounded px-2 py-0.5 text-[13px] font-semibold transition-colors",
                                  isActive
                                    ? "bg-accent/20 text-accent"
                                    : "bg-panel-2 text-ink-soft hover:text-accent",
                                )}
                              >
                                {timecode(cue.start_s)} – {timecode(cue.end_s)}
                              </button>

                              <div className="flex items-center gap-1.5">
                                <input
                                  type="number"
                                  aria-label="Început replică (secunde)"
                                  data-testid="cue-start"
                                  min={0}
                                  max={durationS}
                                  step={0.1}
                                  value={cue.start_s}
                                  onChange={(e) => handleUpdateCueTime(cue.id, "start_s", e.target.value)}
                                  className="tabular w-16 rounded bg-panel px-1.5 py-0.5 text-[13px] text-ink ring-1 ring-rule focus:outline-2 focus:outline-accent"
                                />
                                <span className="text-[13px] text-ink-muted">–</span>
                                <input
                                  type="number"
                                  aria-label="Sfârșit replică (secunde)"
                                  data-testid="cue-end"
                                  min={0}
                                  max={durationS}
                                  step={0.1}
                                  value={cue.end_s}
                                  onChange={(e) => handleUpdateCueTime(cue.id, "end_s", e.target.value)}
                                  className="tabular w-16 rounded bg-panel px-1.5 py-0.5 text-[13px] text-ink ring-1 ring-rule focus:outline-2 focus:outline-accent"
                                />
                                {cue.added && (
                                  <button
                                    type="button"
                                    data-testid="cue-delete"
                                    aria-label="Șterge replica"
                                    onClick={() => handleDeleteCue(cue.id)}
                                    className="rounded p-1 text-ink-muted transition-colors hover:bg-bad/15 hover:text-bad"
                                  >
                                    <Trash2 className="size-4" />
                                  </button>
                                )}
                              </div>
                            </div>

                            <input
                              type="text"
                              data-testid="cue-text"
                              aria-label="Textul replicii"
                              value={cue.text}
                              onFocus={() => seekBoth(cue.start_s)}
                              onChange={(e) => handleUpdateCueText(cue.id, e.target.value)}
                              className="w-full rounded bg-panel px-2.5 py-1.5 text-[14px] text-ink ring-1 ring-rule/80 focus:outline-2 focus:outline-accent"
                            />
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </div>
              </div>

              {/* Bara de acțiuni jos: singurul buton galben plin (Aplică textele) + Resetează */}
              <div className="shrink-0 space-y-2 border-t border-rule bg-panel p-3 2xl:p-4">
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    data-testid="subtitles-apply"
                    disabled={!isDirty || applying}
                    onClick={() => void handleApplyTexts()}
                    className="flex flex-1 items-center justify-center gap-1.5 rounded bg-accent px-3 py-2 text-[15px] font-bold text-accent-ink transition-colors hover:bg-[#ffe066] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    {applying ? (
                      <>
                        <Loader2 className="size-4 animate-spin shrink-0" /> Se aplică textele…
                      </>
                    ) : (
                      <>
                        <Check className="size-4 shrink-0" /> Aplică textele
                      </>
                    )}
                  </button>

                  <button
                    type="button"
                    data-testid="subtitles-reset"
                    disabled={!isDirty || applying}
                    onClick={handleReset}
                    className="flex items-center justify-center gap-1.5 rounded bg-panel-2 px-3 py-2 text-sm font-semibold text-ink ring-1 ring-rule transition-colors hover:bg-[#34343a] disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <RotateCcw className="size-4 shrink-0" /> Resetează
                  </button>
                </div>

                {note && (
                  <p
                    data-testid="subtitles-note"
                    className={cn(
                      "text-sm leading-snug",
                      note.isError ? "text-bad" : "text-ink-soft",
                    )}
                  >
                    {note.text}
                  </p>
                )}
              </div>
            </div>
          </PanelFrame>

          {/* Panoul din dreapta: Cele două stiluri alături (Label vs UGC) pe același clip */}
          <PanelFrame
            testId="panel-subtitles-preview"
            title="Comparare stiluri · 9:16"
            aside={
              <span className="whitespace-nowrap text-sm text-ink-muted">
                {scale === "phone" ? "Scară telefon" : "Scară ecran"} · sincronizat
              </span>
            }
          >
            <div className="flex h-full min-h-0 flex-col gap-3 p-3 2xl:p-4">
              <div className="flex min-h-0 flex-1 items-stretch justify-center gap-4 2xl:gap-8">
                <StylePreviewCard
                  variant="label"
                  activeStyle={clipStyle}
                  clip={clip}
                  videoSrc={videoSrc}
                  posterSrc={posterSrc}
                  topText={draftTopText}
                  nameBand={draftNameBand}
                  cue={activeCue}
                  playheadS={playheadS}
                  guides={guides}
                  scale={scale}
                  muted={muted}
                  videoRef={videoLabelRef}
                  onVideoError={() => setVideoBroken(true)}
                  videoBroken={videoBroken}
                  onChooseStyle={(v) => void handleChooseStyle(v)}
                  styleBusy={styleBusy}
                />

                <StylePreviewCard
                  variant="ugc"
                  activeStyle={clipStyle}
                  clip={clip}
                  videoSrc={videoSrc}
                  posterSrc={posterSrc}
                  topText={draftTopText}
                  nameBand={draftNameBand}
                  cue={activeCue}
                  playheadS={playheadS}
                  guides={guides}
                  scale={scale}
                  muted={muted}
                  videoRef={videoUgcRef}
                  onVideoError={() => setVideoBroken(true)}
                  videoBroken={videoBroken}
                  onChooseStyle={(v) => void handleChooseStyle(v)}
                  styleBusy={styleBusy}
                />
              </div>

              {/* Controale comune sincronizate pentru ambele previzualizări 9:16 */}
              <div
                data-testid="sync-playback-bar"
                className="flex shrink-0 items-center gap-3 rounded bg-bg px-3 py-2 ring-1 ring-rule"
              >
                <button
                  type="button"
                  data-testid="sync-play-toggle"
                  onClick={togglePlay}
                  className="flex items-center gap-1.5 rounded bg-panel-2 px-3 py-1.5 text-sm font-semibold text-ink ring-1 ring-rule transition-colors hover:bg-[#34343a] hover:text-accent"
                >
                  {playing ? <Pause className="size-4 shrink-0" /> : <Play className="size-4 shrink-0" />}
                  {playing ? "Pauză" : "Redă"}
                </button>

                <button
                  type="button"
                  data-testid="sync-mute-toggle"
                  aria-label={muted ? "Pornește sunetul" : "Oprește sunetul"}
                  onClick={() => setMuted((m) => !m)}
                  className="flex items-center justify-center rounded bg-panel-2 p-1.5 text-ink-soft ring-1 ring-rule transition-colors hover:text-ink"
                >
                  {muted ? <VolumeX className="size-4" /> : <Volume2 className="size-4" />}
                </button>

                <input
                  type="range"
                  data-testid="sync-scrubber"
                  aria-label="Poziția în clip"
                  min={0}
                  max={durationS}
                  step={0.1}
                  value={Math.min(durationS, playheadS)}
                  onChange={(e) => seekBoth(Number(e.target.value))}
                  className="h-2 flex-1 cursor-pointer accent-[var(--color-accent)]"
                />

                <span
                  data-testid="sync-timecode"
                  className="tabular whitespace-nowrap text-sm font-semibold text-ink-soft"
                >
                  {timecode(playheadS)} / {timecode(durationS)}
                </span>
              </div>
            </div>
          </PanelFrame>
        </div>
      )}
    </main>
  );
}
