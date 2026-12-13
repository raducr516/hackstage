import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle, Check, Film, Loader2, Monitor, Pause, Play, Plus, RotateCcw, Smartphone, Trash2, Volume2, VolumeX,
} from "lucide-react";
import { PanelFrame } from "@/components/PanelFrame";
import { SafeZones } from "@/components/SafeZones";
import { StatusBadge } from "@/components/StatusBadge";
import { mediaUrl, updateClipStyle, updateClipTexts, type ClipTextsPayload } from "@/lib/api";
import type { Clip } from "@/lib/contract";
import {
  CLIP_STATUS_LABEL, clipEdit, clipMoment, momentTitle, programClip, STATUS_TONE,
} from "@/lib/derive";
import { num, timecode } from "@/lib/format";
import {
  activeCueAt, cueIssues, cuesForApi, deriveClipSubtitles, findFreeSlot, longestChunk, MIN_CUE_S, normalizeCue,
  sameCues, sortCues, speechIntervals, styleDisplayName, styleLabel, styleVariantOf, subtitleWordWindow,
  type EditableCue, type StyleVariant,
} from "@/lib/subtitles";
import { cn } from "@/lib/utils";
import { useGreffier } from "@/store/state";

type PreviewScale = "screen" | "phone";

const TOP_TEXT_SOFT_LIMIT = 60;
const AI_MARK = "Montat automat cu AI";
/** Ținta din fișa B9: corectura apare în clip în cel mult 8 s. */
const TARGET_S = 8;
/** După atâtea secunde fără `clip.updated`, așteptarea se oprește cu eroare. */
const RENDER_TIMEOUT_S = 20;
/** Trepte de micșorare a textelor când nu încap în zona sigură. */
const FIT_STEPS = [1, 0.92, 0.84, 0.76];

let nextManualCueSeq = 1;
let nextOpId = 1;

/** Mărimea unui text, proporțională cu lățimea cadrului 9:16 (la fel la ambele scări), cel puțin 13 px. */
function fontSize(cqw: number): React.CSSProperties {
  return { fontSize: `max(13px, calc(${cqw}cqw * var(--fit, 1)))` };
}

interface FitProblem { variant: StyleVariant; text: string }

function StylePreviewCard({
  variant,
  activeStyle,
  clip,
  videoSrc,
  posterSrc,
  topText,
  nameBand,
  cue,
  allCues,
  playheadS,
  guides,
  scale,
  muted,
  videoRef,
  onVideoError,
  videoBroken,
  onChooseStyle,
  busy,
  onFit,
}: {
  variant: StyleVariant;
  activeStyle: StyleVariant | null;
  clip: Clip | null;
  videoSrc: string | null;
  posterSrc: string | null;
  topText: string;
  nameBand: string;
  cue: EditableCue | null;
  allCues: EditableCue[];
  playheadS: number;
  guides: boolean;
  scale: PreviewScale;
  muted: boolean;
  videoRef: React.RefObject<HTMLVideoElement | null>;
  onVideoError: () => void;
  videoBroken: boolean;
  onChooseStyle: (v: StyleVariant) => void;
  busy: boolean;
  onFit: (variant: StyleVariant, problems: string[]) => void;
}) {
  const isLabel = variant === "label";
  const isActive = activeStyle === variant;
  const isOrganizerPreview = clip?.rights === "organizer_preview";
  const hasVideo = !!videoSrc && !videoBroken;
  const name = styleDisplayName(variant);

  const wordWindow = useMemo(
    () => (cue && cue.text.trim() ? subtitleWordWindow(cue, playheadS) : null),
    [cue, playheadS],
  );

  // „Scară ecran” ocupă toată înălțimea panoului; „Scară telefon” fixează mărimea unui telefon ținut în mână.
  const frameSizeClass =
    scale === "phone"
      ? "h-[min(460px,100%)] 2xl:h-[min(560px,100%)]"
      : "h-full max-h-full";

  // Geometria reală: textele se micșorează în trepte până încap; ce nu încape se raportează și blochează aplicarea.
  const frameRef = useRef<HTMLDivElement | null>(null);
  const topZoneRef = useRef<HTMLDivElement | null>(null);
  const topStackRef = useRef<HTMLDivElement | null>(null);
  const topTextRef = useRef<HTMLParagraphElement | null>(null);
  const measureZoneRef = useRef<HTMLDivElement | null>(null);
  const measureStackRef = useRef<HTMLDivElement | null>(null);
  const measureBoxRef = useRef<HTMLDivElement | null>(null);
  const [frameW, setFrameW] = useState(0);

  useLayoutEffect(() => {
    const el = frameRef.current;
    if (!el) return;
    const update = () => setFrameW(Math.round(el.clientWidth));
    update();
    const ro = new ResizeObserver(update);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const longest = useMemo(() => longestChunk(allCues), [allCues]);
  const fitKey = [topText.trim(), nameBand.trim(), longest.join(" "), frameW, isOrganizerPreview ? 1 : 0, scale].join("|");
  const [fitState, setFitState] = useState({ key: "", step: 0 });
  const step = fitState.key === fitKey ? fitState.step : 0;

  useLayoutEffect(() => {
    if (!frameW) return;
    const problems: string[] = [];
    const zone = topZoneRef.current;
    const stack = topStackRef.current;
    if (zone && stack && (stack.offsetHeight > zone.clientHeight + 1 || stack.scrollWidth > zone.clientWidth + 1)) {
      problems.push(`Textele de sus nu încap în zona sigură (${name}).`);
    }
    const title = topTextRef.current;
    if (title) {
      const st = getComputedStyle(title);
      const lh = parseFloat(st.lineHeight) || parseFloat(st.fontSize) * 1.375;
      const inner = title.clientHeight - parseFloat(st.paddingTop) - parseFloat(st.paddingBottom);
      if (inner / lh > 3.2) problems.push(`Textul de sus trece de 3 rânduri (${name}).`);
    }
    const mz = measureZoneRef.current;
    const ms = measureStackRef.current;
    if (mz && ms && (ms.offsetHeight > mz.clientHeight + 1 || ms.scrollWidth > mz.clientWidth + 1)) {
      problems.push(`Subtitrarea nu încape în zona sigură (${name}).`);
    }
    const mb = measureBoxRef.current;
    if (mb && mb.scrollWidth > mb.clientWidth + 1) {
      problems.push(`Un cuvânt din subtitrare e prea lung pentru un rând (${name}).`);
    }
    if (problems.length && step < FIT_STEPS.length - 1) {
      setFitState({ key: fitKey, step: step + 1 });
      return;
    }
    if (fitState.key !== fitKey) setFitState({ key: fitKey, step });
    onFit(variant, problems);
  }, [fitKey, step, frameW, fitState.key, name, onFit, variant]);

  const titleStyle = fontSize(isLabel ? 4.6 : 4.3);
  const bandStyle = fontSize(isLabel ? 3.7 : 3.6);
  const subtitleStyle = fontSize(isLabel ? 4.6 : 4.4);
  const smallStyle = fontSize(3.2);
  const subtitleBoxClass = isLabel
    ? "rounded-xs bg-black/60 px-2 py-1 font-semibold text-white [text-shadow:0_1px_3px_rgb(0_0_0/0.85)]"
    : "rounded-md bg-black/85 px-2 py-1 font-extrabold uppercase tracking-tight text-white ring-1 ring-white/15";

  return (
    <div
      data-testid={`preview-card-${variant}`}
      className="flex h-full min-h-0 flex-1 flex-col items-center gap-2"
    >
      <div className="flex w-full max-w-[360px] shrink-0 items-center justify-between gap-2 px-1">
        <div className="flex min-w-0 items-baseline gap-2">
          <span className="text-[15px] font-bold text-ink">{name}</span>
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
          ref={frameRef}
          data-testid={`preview-frame-${variant}`}
          data-scale={scale}
          data-fit-step={step}
          style={{ containerType: "inline-size", ["--fit" as string]: FIT_STEPS[step] } as React.CSSProperties}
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
              preload="auto"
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

          {/* Zona sigură de sus (14,8 %..43 %, stânga/dreapta 11,8 %), în interiorul zonelor rezervate */}
          <div
            ref={topZoneRef}
            data-testid={`preview-top-zone-${variant}`}
            className="pointer-events-none absolute left-[11.8%] right-[11.8%] top-[14.8%] bottom-[57%]"
          >
            <div ref={topStackRef} className="flex w-full flex-col items-center gap-1 [overflow-wrap:anywhere]">
              {isOrganizerPreview && (
                <div className="flex w-full justify-end">
                  <span
                    data-testid={`preview-watermark-${variant}`}
                    style={smallStyle}
                    className="rounded-xs bg-black/70 px-1.5 py-0.5 font-semibold leading-tight text-warn ring-1 ring-warn/40"
                  >
                    folosit doar la HACKSTAGE
                  </span>
                </div>
              )}

              {topText.trim() && (
                <p
                  ref={topTextRef}
                  data-testid={`preview-top-text-${variant}`}
                  style={titleStyle}
                  className={cn(
                    "max-w-full text-center",
                    isLabel
                      ? "leading-snug font-bold tracking-tight text-white [text-shadow:0_2px_6px_rgb(0_0_0/0.9)]"
                      : "rounded-md border border-accent/80 bg-black/85 px-2.5 py-1 leading-tight font-extrabold uppercase tracking-tight text-white shadow-md",
                  )}
                >
                  {topText.trim()}
                </p>
              )}

              {nameBand.trim() && (
                <p
                  data-testid={`preview-name-band-${variant}`}
                  style={bandStyle}
                  className={cn(
                    "max-w-full text-center leading-tight",
                    isLabel
                      ? "border-l-2 border-accent bg-black/55 px-2 py-0.5 font-semibold text-ink"
                      : "rounded-xs bg-accent/95 px-2 py-0.5 font-extrabold uppercase tracking-wide text-accent-ink",
                  )}
                >
                  {nameBand.trim()}
                </p>
              )}
            </div>
          </div>

          {/* Zona sigură de jos (44,5 %..64,2 %, stânga 11,8 %, dreapta 28,6 %, ferită de coloana TikTok) */}
          <div
            data-testid={`preview-bottom-zone-${variant}`}
            className="pointer-events-none absolute left-[11.8%] right-[28.6%] top-[44.5%] bottom-[35.8%] flex flex-col justify-end"
          >
            <div className="flex w-full flex-col items-start gap-1.5 [overflow-wrap:anywhere]">
              {wordWindow && wordWindow.words.length > 0 && (
                <div
                  data-testid={`preview-subtitle-${variant}`}
                  style={subtitleStyle}
                  className={cn("max-w-full leading-snug", subtitleBoxClass)}
                >
                  {wordWindow.words.map((word, i) => {
                    const active = i === wordWindow.activeIndex;
                    return (
                      <span key={`${i}-${word}`}>
                        <span
                          data-active-word={active ? "true" : undefined}
                          className={cn(
                            "inline-block max-w-full",
                            active && isLabel && "underline decoration-accent decoration-2 underline-offset-4",
                            active && !isLabel && "rounded-xs bg-accent px-0.5 text-accent-ink",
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
                style={smallStyle}
                className="rounded-xs bg-black/65 px-1.5 py-0.5 font-medium leading-tight text-ink-soft"
              >
                {AI_MARK}
              </span>
            </div>
          </div>

          {/* Copie invizibilă a zonei de jos, cu cel mai lung grup de cuvinte din toate replicile: măsurătoarea */}
          <div
            ref={measureZoneRef}
            aria-hidden="true"
            className="pointer-events-none invisible absolute left-[11.8%] right-[28.6%] top-[44.5%] bottom-[35.8%]"
          >
            <div ref={measureStackRef} className="flex w-full flex-col items-start gap-1.5 [overflow-wrap:anywhere]">
              {longest.length > 0 && (
                <div ref={measureBoxRef} style={subtitleStyle} className={cn("max-w-full leading-snug", subtitleBoxClass)}>
                  {longest.map((w, i) => (
                    <span key={`${i}-${w}`}>
                      <span className="inline-block whitespace-nowrap">{w}</span>
                      {i < longest.length - 1 ? " " : ""}
                    </span>
                  ))}
                </div>
              )}
              <span style={smallStyle} className="px-1.5 py-0.5 font-medium leading-tight">{AI_MARK}</span>
            </div>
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
            <Check className="size-4 shrink-0" /> Stil activ ({name})
          </button>
        ) : (
          <button
            type="button"
            disabled={!clip || busy}
            data-testid={`choose-style-${variant}`}
            onClick={() => onChooseStyle(variant)}
            className="flex w-full items-center justify-center gap-1.5 rounded bg-panel-2 px-3 py-1.5 text-sm font-semibold text-ink ring-1 ring-rule transition-colors hover:bg-[#34343a] hover:text-accent disabled:cursor-not-allowed disabled:opacity-40"
          >
            Alege {name}
          </button>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Editările nesalvate: câte una pe clip (`started_at::clip.id`), cu versiunea de pornire,
// ca un `clip.updated` să actualizeze câmpurile neatinse și să semnaleze conflictele.
// ---------------------------------------------------------------------------

interface Snap { top_text: string; name_band: string; post_text: string; subtitles: EditableCue[] }
type Field = keyof Snap;
const FIELDS: Field[] = ["top_text", "name_band", "post_text", "subtitles"];
const FIELD_LABEL: Record<Field, string> = {
  top_text: "Textul de sus",
  name_band: "Banda cu numele",
  post_text: "Textul de postare",
  subtitles: "Subtitrările",
};
interface Draft { base: Snap; cur: Snap }

function eqField(f: Field, a: Snap, b: Snap): boolean {
  if (f === "subtitles") {
    const x = sortCues(a.subtitles);
    const y = sortCues(b.subtitles);
    return sameCues(x, y) && x.every((c, i) => c.id === y[i].id);
  }
  return a[f] === b[f];
}

function withField(snap: Snap, f: Field, from: Snap): Snap {
  switch (f) {
    case "subtitles": return { ...snap, subtitles: from.subtitles };
    case "top_text": return { ...snap, top_text: from.top_text };
    case "name_band": return { ...snap, name_band: from.name_band };
    case "post_text": return { ...snap, post_text: from.post_text };
  }
}

function resolveDraft(draft: Draft | undefined, server: Snap): { shown: Snap; dirty: Field[]; conflicts: Field[] } {
  if (!draft) return { shown: server, dirty: [], conflicts: [] };
  let shown = server;
  const dirty: Field[] = [];
  const conflicts: Field[] = [];
  for (const f of FIELDS) {
    if (eqField(f, draft.cur, draft.base)) continue;
    shown = withField(shown, f, draft.cur);
    if (!eqField(f, draft.cur, server)) dirty.push(f);
    if (!eqField(f, server, draft.base) && !eqField(f, server, draft.cur)) conflicts.push(f);
  }
  return { shown, dirty, conflicts };
}

function snapOf(clip: Clip | null): Snap {
  return {
    top_text: clip?.texts.top_text ?? "",
    name_band: clip?.texts.name_band ?? "",
    post_text: clip?.texts.post_text ?? "",
    subtitles: deriveClipSubtitles(clip),
  };
}

interface PendingOp {
  id: number;
  key: string;
  clipId: string;
  kind: "texts" | "style";
  phase: "sending" | "rendering";
  ctrl: AbortController;
  sentAt: number;
  /** clipul din stare la trimitere: succesul cere o versiune nouă a lui */
  sentClip: Clip;
  texts?: ClipTextsPayload;
  style?: StyleVariant;
}

function clipMatchesOp(c: Clip, op: PendingOp): boolean {
  if (c === op.sentClip || c.status === "rendering") return false;
  if (op.kind === "style") return styleVariantOf(c.style_id) === op.style;
  const t = op.texts;
  if (!t) return false;
  if (c.texts.top_text !== t.top_text || c.texts.name_band !== t.name_band || c.texts.post_text !== t.post_text) {
    return false;
  }
  return Array.isArray(c.subtitles) ? sameCues(deriveClipSubtitles(c), t.subtitles) : true;
}

export function Subtitrari() {
  const state = useGreffier((s) => s.state);
  const selectedClipId = useGreffier((s) => s.selectedClipId);
  const selectClip = useGreffier((s) => s.selectClip);
  const lockSelection = useGreffier((s) => s.lockSelection);
  const apply = useGreffier((s) => s.apply);

  const clips = useMemo(() => (state ? [...state.clips].reverse() : []), [state]);
  const clip = useMemo(() => programClip(state, selectedClipId), [state, selectedClipId]);
  const edit = useMemo(() => clipEdit(state, clip), [state, clip]);
  const moment = useMemo(() => clipMoment(state, clip), [state, clip]);
  const startedAt = state?.clock.started_at ?? "";
  const isExample = state?.clock.mode === "example";

  const serverSnap = useMemo(() => snapOf(clip), [clip]);
  const speech = useMemo(() => speechIntervals(clip, edit, state?.journal ?? []), [clip, edit, state?.journal]);
  const clipStyle = styleVariantOf(clip?.style_id);

  const [guides, setGuides] = useState(true);
  const [scale, setScale] = useState<PreviewScale>("screen");

  const contextKey = `${startedAt}::${clip?.id ?? ""}`;
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const draft = drafts[contextKey];
  const { shown, dirty, conflicts } = useMemo(() => resolveDraft(draft, serverSnap), [draft, serverSnap]);
  const isDirty = dirty.length > 0;

  const [op, setOp] = useState<PendingOp | null>(null);
  const opRef = useRef<PendingOp | null>(null);
  const setOpBoth = useCallback((next: PendingOp | null) => {
    opRef.current = next;
    setOp(next);
  }, []);
  const busy = op !== null;

  const [noteState, setNoteState] = useState<{ key: string; text: string; isError: boolean } | null>(null);
  const note = noteState && noteState.key === contextKey ? noteState : null;

  const [fit, setFit] = useState<FitProblem[]>([]);
  const onFit = useCallback((variant: StyleVariant, problems: string[]) => {
    setFit((prev) => {
      const others = prev.filter((p) => p.variant !== variant);
      const mine = prev.filter((p) => p.variant === variant).map((p) => p.text);
      if (mine.length === problems.length && mine.every((t, i) => t === problems[i])) return prev;
      return [...others, ...problems.map((text) => ({ variant, text }))];
    });
  }, []);

  // Redare comună pentru ambele cadre 9:16
  const videoLabelRef = useRef<HTMLVideoElement | null>(null);
  const videoUgcRef = useRef<HTMLVideoElement | null>(null);
  const [videoBroken, setVideoBroken] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [buffering, setBuffering] = useState(false);
  const [muted, setMuted] = useState(true);
  const [playheadS, setPlayheadS] = useState(0);

  const durationS = Math.max(1, clip?.duration_s ?? 20);
  const videoSrc = mediaUrl(clip?.files.clean ?? clip?.files.final);
  // afișul e un cadru din clipul final, cu textele arse în imagine: peste el, textele paginii s-ar vedea de două ori.
  // Când există clipul curat, primul lui cadru ține loc de afiș.
  const posterSrc = clip?.files.clean ? null : mediaUrl(clip?.files.poster);
  const hasVideo = !!videoSrc && !videoBroken;

  const issues = useMemo(() => cueIssues(shown.subtitles, durationS), [shown.subtitles, durationS]);
  const issueIds = useMemo(() => new Set(issues.flatMap((i) => i.ids)), [issues]);

  // Clip nou sau sursă nouă: redarea pornește de la zero
  useEffect(() => {
    setPlaying(false);
    setPlayheadS(0);
    setVideoBroken(false);
  }, [contextKey, videoSrc]);

  // Seară nouă: editările vechi se golesc, cererea în curs se anulează
  useEffect(() => {
    setDrafts((all) => {
      const keep = Object.fromEntries(Object.entries(all).filter(([k]) => k.startsWith(`${startedAt}::`)));
      return Object.keys(keep).length === Object.keys(all).length ? all : keep;
    });
    const cur = opRef.current;
    if (cur && !cur.key.startsWith(`${startedAt}::`)) {
      cur.ctrl.abort();
      setOpBoth(null);
    }
  }, [startedAt, setOpBoth]);

  // Câmpurile identice cu serverul nu mai sunt editări; câmpurile neatinse urmează serverul
  useEffect(() => {
    const d = drafts[contextKey];
    if (!d) return;
    let base = d.base;
    let cur = d.cur;
    let anyEdited = false;
    for (const f of FIELDS) {
      const edited = !eqField(f, d.cur, d.base);
      if ((edited && eqField(f, d.cur, serverSnap)) || (!edited && !eqField(f, d.base, serverSnap))) {
        base = withField(base, f, serverSnap);
        cur = withField(cur, f, serverSnap);
      } else if (edited) {
        anyEdited = true;
      }
    }
    if (!anyEdited) {
      setDrafts((all) => {
        if (!(contextKey in all)) return all;
        const next = { ...all };
        delete next[contextKey];
        return next;
      });
    } else if (base !== d.base || cur !== d.cur) {
      setDrafts((all) => ({ ...all, [contextKey]: { base, cur } }));
    }
  }, [drafts, contextKey, serverSnap]);

  // Cât timp sunt editări nesalvate sau o cerere în curs, un clip nou nu schimbă clipul ales
  useEffect(() => {
    lockSelection(isDirty || busy);
  }, [isDirty, busy, lockSelection]);

  useEffect(() => {
    return () => {
      opRef.current?.ctrl.abort();
      opRef.current = null;
      lockSelection(false);
    };
  }, [lockSelection]);

  // Succesul vine doar din `clip.updated` cu ce am trimis
  useEffect(() => {
    if (!op || !state) return;
    const c = state.clips.find((x) => x.id === op.clipId);
    if (!c || !clipMatchesOp(c, op)) return;
    const secs = (performance.now() - op.sentAt) / 1000;
    op.ctrl.abort();
    setOpBoth(null);
    const late = secs > TARGET_S ? ` (peste ținta de ${TARGET_S} s)` : "";
    setNoteState({
      key: op.key,
      text: op.kind === "style"
        ? `Clipul are acum stilul ${styleDisplayName(op.style ?? "label")}, după ${num(secs, 1)} s${late}.`
        : `Corectura e în clip, după ${num(secs, 1)} s${late}.`,
      isError: false,
    });
  }, [op, state, setOpBoth]);

  useEffect(() => {
    if (!op || op.phase !== "rendering") return;
    const left = Math.max(0, RENDER_TIMEOUT_S * 1000 - (performance.now() - op.sentAt));
    const timer = window.setTimeout(() => {
      if (opRef.current?.id !== op.id) return;
      setOpBoth(null);
      setNoteState({
        key: op.key,
        text: `Clipul nu s-a actualizat în ${RENDER_TIMEOUT_S} s. Randarea poate fi oprită; verifică în Montaj și aplică din nou.`,
        isError: true,
      });
    }, left);
    return () => window.clearTimeout(timer);
  }, [op, setOpBoth]);

  // Ceasul redării: video-ul de la Label conduce, UGC îl urmează; fără video, un ceas rAF
  useEffect(() => {
    if (!playing) return;
    if (hasVideo) {
      const v1 = videoLabelRef.current;
      const v2 = videoUgcRef.current;
      if (!v1 || !v2) {
        setPlaying(false);
        return;
      }
      let cancelled = false;
      const waiting = new Set<HTMLVideoElement>();
      const started = new Set<HTMLVideoElement>();
      setBuffering(true);
      const pendingPlay = new Set<HTMLVideoElement>();
      const start = (v: HTMLVideoElement) => {
        if (pendingPlay.has(v)) return;
        pendingPlay.add(v);
        v.play().then(
          () => { pendingPlay.delete(v); },
          (err: unknown) => {
            pendingPlay.delete(v);
            if (cancelled || (err instanceof DOMException && err.name === "AbortError")) return;
            setPlaying(false);
          },
        );
      };
      // Label conduce. Când Label așteaptă date, UGC stă pe loc; când UGC așteaptă, Label merge mai departe
      // și UGC e adus la timpul lui după ce are date (fără ca UGC să oprească vreodată Label).
      const onWaiting = (e: Event) => {
        const v = e.target as HTMLVideoElement;
        waiting.add(v);
        if (v === v1) v2.pause();
        setBuffering(true);
      };
      const onReady = (e: Event) => {
        const v = e.target as HTMLVideoElement;
        if (e.type === "playing") started.add(v);
        waiting.delete(v);
        if (waiting.size === 0 && started.size === 2) setBuffering(false);
      };
      const onEnded = () => {
        setPlaying(false);
      };
      v2.currentTime = v1.currentTime;
      for (const v of [v1, v2]) {
        v.addEventListener("waiting", onWaiting);
        v.addEventListener("playing", onReady);
        v.addEventListener("canplay", onReady);
        v.addEventListener("ended", onEnded);
      }
      start(v1);
      start(v2);

      let raf = 0;
      let lastShown = -1;
      const tick = () => {
        const t = Number.isFinite(v1.currentTime) ? v1.currentTime : 0;
        if (Math.abs(t - lastShown) >= 0.05) {
          lastShown = t;
          setPlayheadS(t);
        }
        if (!waiting.has(v1)) {
          if (!waiting.has(v2) && !v2.seeking && !v2.ended && Math.abs(v2.currentTime - t) > 0.08) {
            v2.currentTime = t;
          }
          // un element oprit din afară (sau după o așteptare) e repornit, ca să nu meargă unul singur
          for (const v of [v1, v2]) if (v.paused && !v.ended) start(v);
        }
        raf = requestAnimationFrame(tick);
      };
      raf = requestAnimationFrame(tick);

      return () => {
        cancelled = true;
        cancelAnimationFrame(raf);
        for (const v of [v1, v2]) {
          v.removeEventListener("waiting", onWaiting);
          v.removeEventListener("playing", onReady);
          v.removeEventListener("canplay", onReady);
          v.removeEventListener("ended", onEnded);
          v.pause();
        }
        if (Math.abs(v2.currentTime - v1.currentTime) > 0.04) v2.currentTime = v1.currentTime;
        setPlayheadS(v1.currentTime);
        setBuffering(false);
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
  }, [playing, hasVideo, durationS, videoSrc, contextKey]);

  const togglePlay = useCallback(() => {
    if (playing) {
      setPlaying(false);
      return;
    }
    if (playheadS >= durationS - 0.05) {
      setPlayheadS(0);
      if (videoLabelRef.current) videoLabelRef.current.currentTime = 0;
      if (videoUgcRef.current) videoUgcRef.current.currentTime = 0;
    }
    setPlaying(true);
  }, [playing, playheadS, durationS]);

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

  // Editarea unui câmp: cine pornește o editare pornește de la versiunea serverului din acel moment
  const editField = <F extends Field>(f: F, next: (cur: Snap[F]) => Snap[F]) => {
    const key = contextKey;
    const server = serverSnap;
    setDrafts((all) => {
      const prev = all[key] ?? { base: server, cur: server };
      const unedited = eqField(f, prev.cur, prev.base);
      const base = unedited ? withField(prev.base, f, server) : prev.base;
      const from = unedited ? server[f] : prev.cur[f];
      const cur = { ...prev.cur, [f]: next(from) };
      return { ...all, [key]: { base, cur } };
    });
  };

  const handleReset = () => {
    setDrafts((all) => {
      if (!(contextKey in all)) return all;
      const next = { ...all };
      delete next[contextKey];
      return next;
    });
    setNoteState(null);
  };

  const freeSlot = findFreeSlot(shown.subtitles, durationS, playheadS);

  const addCueAt = (slot: { start_s: number; end_s: number }) => {
    const cue: EditableCue = {
      id: `manual-${nextManualCueSeq++}`,
      start_s: slot.start_s,
      end_s: slot.end_s,
      text: "",
      added: true,
    };
    editField("subtitles", (cur) => sortCues([...cur, cue]));
    seekBoth(cue.start_s);
  };

  const handleUpdateCueText = (id: string, text: string) => {
    editField("subtitles", (cur) => cur.map((c) => (c.id === id ? { ...c, text } : c)));
  };

  const handleUpdateCueTime = (id: string, field: "start_s" | "end_s", raw: string) => {
    const val = Number(raw.replace(",", "."));
    if (!Number.isFinite(val)) return;
    editField("subtitles", (cur) =>
      cur.map((c) => {
        if (c.id !== id) return c;
        if (field === "start_s") {
          return normalizeCue({ ...c, start_s: val, end_s: Math.max(c.end_s, val + MIN_CUE_S) }, durationS);
        }
        return normalizeCue({ ...c, end_s: val }, durationS);
      }),
    );
  };

  const handleSortCues = () => {
    const sorted = sortCues(shown.subtitles);
    if (sorted.every((c, i) => c === shown.subtitles[i])) return;
    editField("subtitles", (cur) => sortCues(cur));
  };

  const handleDeleteCue = (id: string) => {
    editField("subtitles", (cur) => cur.filter((c) => c.id !== id));
  };

  /** Schimbă clipul doar în stare, peste versiunea lui cea mai nouă (mod exemplu sau rută lipsă). */
  const applyLocal = (clipId: string, patch: (c: Clip) => Clip) => {
    const st = useGreffier.getState().state;
    const c = st?.clips.find((x) => x.id === clipId);
    if (!st || !c) return;
    apply({ type: "clip.updated", seq: -1, t: st.clock.now_t ?? 0, data: patch(c) });
  };

  const runOp = async (
    base: Omit<PendingOp, "id" | "phase" | "ctrl" | "sentAt">,
    send: (signal: AbortSignal) => Promise<{ kind: "accepted" } | { kind: "local" }>,
    onLocal: () => string,
  ) => {
    const ctrl = new AbortController();
    const myOp: PendingOp = { ...base, id: nextOpId++, phase: "sending", ctrl, sentAt: performance.now() };
    setOpBoth(myOp);
    setNoteState(null);
    try {
      const res = await send(ctrl.signal);
      if (ctrl.signal.aborted || opRef.current?.id !== myOp.id) return;
      if (res.kind === "local") {
        setOpBoth(null);
        const text = onLocal();
        setNoteState({ key: base.key, text, isError: false });
        return;
      }
      setOpBoth({ ...myOp, phase: "rendering" });
      setNoteState({ key: base.key, text: "Trimis. Clipul se randează…", isError: false });
    } catch (err) {
      if (ctrl.signal.aborted || opRef.current?.id !== myOp.id) return;
      if (err instanceof DOMException && err.name === "AbortError") return;
      setOpBoth(null);
      setNoteState({ key: base.key, text: (err as Error).message, isError: true });
    }
  };

  const fitProblems = fit.map((p) => p.text);
  const canApply = !!clip && isDirty && !busy && issues.length === 0 && fitProblems.length === 0;

  const handleApplyTexts = () => {
    if (!clip || !canApply || opRef.current) return;
    const key = contextKey;
    const payload: ClipTextsPayload = {
      top_text: shown.top_text,
      name_band: shown.name_band,
      post_text: shown.post_text,
      subtitles: cuesForApi(shown.subtitles, durationS),
    };
    const patch = (c: Clip): Clip => ({
      ...c,
      texts: { top_text: payload.top_text, name_band: payload.name_band, post_text: payload.post_text },
      subtitles: payload.subtitles,
    });
    if (isExample) {
      applyLocal(clip.id, patch);
      setNoteState({ key, text: "Mod exemplu: modificările sunt vizibile doar aici.", isError: false });
      return;
    }
    void runOp(
      { key, clipId: clip.id, kind: "texts", sentClip: clip, texts: payload },
      (signal) => updateClipTexts(clip.id, payload, signal),
      () => {
        applyLocal(clip.id, patch);
        return "Modificările sunt vizibile doar aici.";
      },
    );
  };

  const handleChooseStyle = (nextStyle: StyleVariant) => {
    if (!clip || nextStyle === clipStyle || opRef.current) return;
    const key = contextKey;
    const patch = (c: Clip): Clip => ({ ...c, style_id: nextStyle });
    if (isExample) {
      applyLocal(clip.id, patch);
      setNoteState({
        key,
        text: `Mod exemplu: stilul ${styleDisplayName(nextStyle)} e vizibil doar aici.`,
        isError: false,
      });
      return;
    }
    void runOp(
      { key, clipId: clip.id, kind: "style", sentClip: clip, style: nextStyle },
      (signal) => updateClipStyle(clip.id, nextStyle, signal),
      () => {
        applyLocal(clip.id, patch);
        return `Stilul ${styleDisplayName(nextStyle)} e ales. Modificarea e vizibilă doar aici.`;
      },
    );
  };

  // Doar replica activă la timpul curent (nicio replică înainte de timpul ei)
  const activeCue = useMemo(() => activeCueAt(shown.subtitles, playheadS), [shown.subtitles, playheadS]);

  const topOverLimit = shown.top_text.length > TOP_TEXT_SOFT_LIMIT;
  const hasAiDisclosure = shown.post_text.toLowerCase().includes("montat automat cu ai");
  const openSpeech = speech.filter(
    (iv) => !shown.subtitles.some((c) => c.start_s < iv.end_s && iv.start_s < c.end_s),
  );
  const syncLabel = !hasVideo
    ? (playing ? "Redare, fără video" : "Fără video")
    : !playing ? "Pauză" : buffering ? "Se încarcă" : "Redare comună";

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
                  const st = styleLabel(styleVariantOf(c.style_id));
                  const edited = drafts[`${startedAt}::${c.id}`] ? " · nesalvat" : "";
                  return (
                    <option key={c.id} value={c.id}>
                      #{clips.length - idx} {label} · {num(c.duration_s, 1)} s{score} · {st}{edited}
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
                    Stil: {styleLabel(clipStyle)}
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

      {!clip ? (
        <div className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center text-ink-muted">
          <Film className="size-8" />
          <p className="text-base text-ink-soft">
            Alege un clip din coadă sau așteaptă primul clip gata pentru a edita textele și subtitrările.
          </p>
        </div>
      ) : (
        <div className="grid min-h-0 flex-1 grid-cols-[minmax(400px,42%)_minmax(0,1fr)] gap-px bg-rule 2xl:grid-cols-[minmax(480px,40%)_minmax(0,1fr)]">
          <PanelFrame
            testId="panel-subtitles-editor"
            dataClipId={clip.id}
            title="Textele clipului"
            aside={
              <span className="tabular whitespace-nowrap text-sm text-ink-soft">
                {moment ? `Scor ${Math.round(moment.score_total)}/100 · ` : ""}{num(clip.duration_s, 1)} s
              </span>
            }
          >
            <div className="flex h-full min-h-0 flex-col">
              <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3 2xl:space-y-4 2xl:p-4">
                {conflicts.length > 0 && (
                  <div
                    data-testid="subtitles-conflict"
                    className="flex items-start gap-2 rounded bg-warn/10 p-2.5 text-sm leading-snug text-warn ring-1 ring-warn/40"
                  >
                    <AlertTriangle className="mt-0.5 size-4 shrink-0" />
                    <p>
                      Clipul s-a schimbat între timp la: {conflicts.map((f) => FIELD_LABEL[f]).join(", ")}.
                      {" "}Am păstrat ce ai scris. Apasă Resetează ca să iei versiunea nouă.
                    </p>
                  </div>
                )}

                {/* 1. Textul de sus */}
                <div className="space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <label htmlFor="input-top-text" className="text-sm font-bold text-ink">
                      Textul de sus
                    </label>
                    <span
                      data-testid="top-text-counter"
                      className={cn("tabular text-[13px] font-medium", topOverLimit ? "text-warn" : "text-ink-muted")}
                    >
                      {shown.top_text.length} / {TOP_TEXT_SOFT_LIMIT} car.
                    </span>
                  </div>
                  <input
                    id="input-top-text"
                    data-testid="input-top-text"
                    type="text"
                    value={shown.top_text}
                    onChange={(e) => {
                      const v = e.target.value;
                      editField("top_text", () => v);
                    }}
                    placeholder="Titlu scurt pe clip (cel mult 3 rânduri)"
                    className="w-full rounded bg-bg px-3 py-2 text-[15px] text-ink ring-1 ring-rule placeholder:text-ink-muted/70 focus:outline-2 focus:outline-accent"
                  />
                  {topOverLimit && (
                    <p data-testid="top-text-warning" className="text-[13px] text-warn">
                      Peste {TOP_TEXT_SOFT_LIMIT} de caractere: pe telefon poate trece de 3 rânduri.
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
                    value={shown.name_band}
                    onChange={(e) => {
                      const v = e.target.value;
                      editField("name_band", () => v);
                    }}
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
                    <span className={cn("text-[13px] font-medium", hasAiDisclosure ? "text-ink-muted" : "text-warn")}>
                      {hasAiDisclosure ? AI_MARK : "Lipsește „Montat automat cu AI”"}
                    </span>
                  </div>
                  <textarea
                    id="input-post-text"
                    data-testid="input-post-text"
                    rows={2}
                    value={shown.post_text}
                    onChange={(e) => {
                      const v = e.target.value;
                      editField("post_text", () => v);
                    }}
                    placeholder="Descrierea postării (păstrează „Montat automat cu AI.”)"
                    className="w-full resize-none rounded bg-bg px-3 py-2 text-[14px] leading-snug text-ink ring-1 ring-rule placeholder:text-ink-muted/70 focus:outline-2 focus:outline-accent"
                  />
                </div>

                {/* 4. Subtitrările pe timp */}
                <div className="space-y-2 border-t border-rule pt-3">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-baseline gap-2">
                      <h3 className="text-sm font-bold text-ink">Subtitrări pe timp</h3>
                      <span className="tabular text-[13px] text-ink-muted">
                        {shown.subtitles.length} {shown.subtitles.length === 1 ? "replică" : "replici"}
                      </span>
                    </div>
                    <button
                      type="button"
                      data-testid="add-cue"
                      disabled={!freeSlot}
                      title={freeSlot ? undefined : "Nu mai e loc liber în clip"}
                      onClick={() => freeSlot && addCueAt(freeSlot)}
                      className="flex items-center gap-1 rounded bg-panel-2 px-2.5 py-1 text-sm font-semibold text-ink ring-1 ring-rule transition-colors hover:bg-[#34343a] hover:text-accent disabled:cursor-not-allowed disabled:opacity-40"
                    >
                      <Plus className="size-4 shrink-0" /> Adaugă o replică
                    </button>
                  </div>

                  {openSpeech.length > 0 && (
                    <div data-testid="speech-intervals" className="flex flex-wrap items-center gap-1.5">
                      <span className="text-[13px] text-ink-muted">Se vorbește la:</span>
                      {openSpeech.map((iv) => (
                        <button
                          key={`${iv.start_s}-${iv.end_s}`}
                          type="button"
                          data-testid="speech-chip"
                          onClick={() => addCueAt(iv)}
                          title="Adaugă o replică goală pe acest interval"
                          className="tabular rounded bg-panel-2 px-2 py-0.5 text-[13px] font-semibold text-ink-soft ring-1 ring-rule hover:text-accent"
                        >
                          {timecode(iv.start_s)} – {timecode(iv.end_s)}
                        </button>
                      ))}
                    </div>
                  )}

                  {shown.subtitles.length === 0 ? (
                    <div
                      data-testid="subtitles-empty"
                      className="flex flex-col items-start gap-2 rounded bg-bg/70 p-3 ring-1 ring-rule/70"
                    >
                      <p className="text-sm text-ink-soft">Nicio replică în acest clip.</p>
                      <p className="text-[13px] text-ink-muted">Adaugă o replică dacă se vorbește în clip.</p>
                    </div>
                  ) : (
                    <ul data-testid="subtitles-list" className="space-y-2">
                      {shown.subtitles.map((cue) => {
                        const isActive = activeCue?.id === cue.id;
                        const hasIssue = issueIds.has(cue.id);
                        return (
                          <li
                            key={cue.id}
                            data-testid="subtitle-row"
                            data-cue-id={cue.id}
                            data-active={isActive ? "true" : "false"}
                            data-issue={hasIssue ? "true" : undefined}
                            className={cn(
                              "rounded p-2 ring-1 transition-colors",
                              hasIssue
                                ? "bg-bad/[0.06] ring-bad/60"
                                : isActive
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
                                  isActive ? "bg-accent/20 text-accent" : "bg-panel-2 text-ink-soft hover:text-accent",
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
                                  onBlur={handleSortCues}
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
                                  onBlur={handleSortCues}
                                  className="tabular w-16 rounded bg-panel px-1.5 py-0.5 text-[13px] text-ink ring-1 ring-rule focus:outline-2 focus:outline-accent"
                                />
                                <button
                                  type="button"
                                  data-testid="cue-delete"
                                  aria-label="Șterge replica"
                                  onClick={() => handleDeleteCue(cue.id)}
                                  className="rounded p-1 text-ink-muted transition-colors hover:bg-bad/15 hover:text-bad"
                                >
                                  <Trash2 className="size-4" />
                                </button>
                              </div>
                            </div>

                            <input
                              type="text"
                              data-testid="cue-text"
                              aria-label="Textul replicii"
                              placeholder="Scrie replica"
                              value={cue.text}
                              onFocus={() => seekBoth(cue.start_s)}
                              onChange={(e) => handleUpdateCueText(cue.id, e.target.value)}
                              className="w-full rounded bg-panel px-2.5 py-1.5 text-[14px] text-ink ring-1 ring-rule/80 placeholder:text-ink-muted/70 focus:outline-2 focus:outline-accent"
                            />
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </div>
              </div>

              {/* Bara de acțiuni: singurul buton galben plin (Aplică textele) + Resetează */}
              <div className="shrink-0 space-y-2 border-t border-rule bg-panel p-3 2xl:p-4">
                {(issues.length > 0 || fitProblems.length > 0) && (
                  <div className="space-y-1">
                    {issues.length > 0 && (
                      <ul data-testid="subtitles-issues" className="space-y-0.5 text-sm leading-snug text-bad">
                        {issues.map((i) => <li key={i.text}>{i.text}</li>)}
                      </ul>
                    )}
                    {fitProblems.length > 0 && (
                      <ul data-testid="preview-fit-warning" className="space-y-0.5 text-sm leading-snug text-warn">
                        {fitProblems.map((t) => <li key={t}>{t}</li>)}
                      </ul>
                    )}
                  </div>
                )}

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    data-testid="subtitles-apply"
                    disabled={!canApply}
                    onClick={handleApplyTexts}
                    className="flex flex-1 items-center justify-center gap-1.5 rounded bg-accent px-3 py-2 text-[15px] font-bold text-accent-ink transition-colors hover:bg-[#ffe066] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    {op?.kind === "texts" ? (
                      <>
                        <Loader2 className="size-4 shrink-0 animate-spin" />
                        {op.phase === "sending" ? "Se trimite…" : "Se randează…"}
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
                    disabled={(!isDirty && conflicts.length === 0) || busy}
                    onClick={handleReset}
                    className="flex items-center justify-center gap-1.5 rounded bg-panel-2 px-3 py-2 text-sm font-semibold text-ink ring-1 ring-rule transition-colors hover:bg-[#34343a] disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <RotateCcw className="size-4 shrink-0" /> Resetează
                  </button>
                </div>

                {note && (
                  <p
                    data-testid="subtitles-note"
                    className={cn("text-sm leading-snug", note.isError ? "text-bad" : "text-ink-soft")}
                  >
                    {note.text}
                  </p>
                )}
              </div>
            </div>
          </PanelFrame>

          {/* Cele două stiluri alături, pe același clip */}
          <PanelFrame
            testId="panel-subtitles-preview"
            title="Comparare stiluri · 9:16"
            aside={
              <span className="whitespace-nowrap text-sm text-ink-muted">
                {scale === "phone" ? "Scară telefon" : "Scară ecran"}
              </span>
            }
          >
            <div className="flex h-full min-h-0 flex-col gap-3 p-3 2xl:p-4">
              <div className="flex min-h-0 flex-1 items-stretch justify-center gap-4 2xl:gap-8">
                {(["label", "ugc"] as const).map((variant) => (
                  <StylePreviewCard
                    key={variant}
                    variant={variant}
                    activeStyle={clipStyle}
                    clip={clip}
                    videoSrc={videoSrc}
                    posterSrc={posterSrc}
                    topText={shown.top_text}
                    nameBand={shown.name_band}
                    cue={activeCue}
                    allCues={shown.subtitles}
                    playheadS={playheadS}
                    guides={guides}
                    scale={scale}
                    muted={muted}
                    videoRef={variant === "label" ? videoLabelRef : videoUgcRef}
                    onVideoError={() => setVideoBroken(true)}
                    videoBroken={videoBroken}
                    onChooseStyle={handleChooseStyle}
                    busy={busy}
                    onFit={onFit}
                  />
                ))}
              </div>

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
                <span
                  data-testid="sync-state"
                  className="whitespace-nowrap text-sm text-ink-muted"
                >
                  {syncLabel}
                </span>
              </div>
            </div>
          </PanelFrame>
        </div>
      )}
    </main>
  );
}
