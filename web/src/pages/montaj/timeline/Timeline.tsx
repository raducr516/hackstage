import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Flag, Maximize2, ZoomIn, ZoomOut } from "lucide-react";
import { getProgramPlayback, subscribeProgramPlayback, useGreffier } from "@/store/state";
import { PanelFrame } from "@/components/PanelFrame";
import { createMarker, mediaUrl } from "@/lib/api";
import { activeMoment, ANGLE_LABEL, cutIndexAt, momentTitle, playbackOffsetS, programTarget, shotCountLabel } from "@/lib/derive";
import { duration, num, wallClock } from "@/lib/format";
import { cn } from "@/lib/utils";
import {
  ANGLE_COLOR, buildScene, fitView, layoutRows, tOf, totalRowsHeight, zoomAt,
  type Mode, type Row, type Scene, type View,
} from "./model";
import { clipRulerBars, paint, type Hit } from "./draw";

const THUMB_CACHE_LIMIT = 180;
const ASTA_DEBOUNCE_MS = 400;

/** Cronologia pe canvas (B4): modurile „seara” și „clipul”, zoom/derulare, clic pe fază și pe cadru. */
export function TimelinePanel() {
  // selectăm doar câmpurile necesare cronologiei, fără `clock.now_t`, `cost`, `processes`, `figures`,
  // ca evenimentele fără relevanță vizuală să nu reconstruiască scena sincron
  const hasState = useGreffier((s) => s.state != null);
  const shots = useGreffier((s) => s.state?.shots);
  const moments = useGreffier((s) => s.state?.moments);
  const journal = useGreffier((s) => s.state?.journal);
  const signals = useGreffier((s) => s.state?.signals);
  const beats = useGreffier((s) => s.state?.beats);
  const sources = useGreffier((s) => s.state?.sources);
  const clips = useGreffier((s) => s.state?.clips);
  const edits = useGreffier((s) => s.state?.edits);
  const startedAt = useGreffier((s) => s.state?.clock.started_at ?? "");
  const clockMode = useGreffier((s) => s.state?.clock.mode ?? "example");

  const selectedClipId = useGreffier((s) => s.selectedClipId);
  const selectedMomentId = useGreffier((s) => s.selectedMomentId);
  const localMarkers = useGreffier((s) => s.localMarkers);
  const programSeek = useGreffier((s) => s.programSeek);
  const selectMoment = useGreffier((s) => s.selectMoment);
  const seekProgram = useGreffier((s) => s.seekProgram);
  const addLocalMarker = useGreffier((s) => s.addLocalMarker);
  const [astaNote, setAstaNote] = useState<string | null>(null);
  const [astaBusy, setAstaBusy] = useState(false);
  const astaInFlightRef = useRef(false);
  const astaLastTriggerRef = useRef(0);
  const astaAbortRef = useRef<AbortController | null>(null);

  const markAsta = useCallback(async () => {
    const nowMs = Date.now();
    if (astaInFlightRef.current) return;
    if (nowMs - astaLastTriggerRef.current < ASTA_DEBOUNCE_MS) return;
    const cur = useGreffier.getState().state;
    if (!cur) return;
    astaLastTriggerRef.current = nowMs;
    const t = cur.clock.now_t;
    if (cur.clock.mode === "example") {
      addLocalMarker(t, "Asta!");
      setAstaNote("Mod exemplu: marcaj doar pe ecran");
      return;
    }
    const reqStartedAt = cur.clock.started_at;
    const controller = new AbortController();
    astaAbortRef.current = controller;
    astaInFlightRef.current = true;
    setAstaBusy(true);
    try {
      const res = await createMarker({ t, note: "Asta!" }, controller.signal);
      if (controller.signal.aborted) return;
      if (useGreffier.getState().state?.clock.started_at !== reqStartedAt) return;
      if ("fallback" in res) {
        addLocalMarker(t, "Asta!");
        setAstaNote("Marcaj local (server fără /api/markers)");
      } else {
        setAstaNote("Marcaj trimis");
      }
    } catch (e) {
      if (controller.signal.aborted) return;
      if (useGreffier.getState().state?.clock.started_at !== reqStartedAt) return;
      setAstaNote((e as Error).message);
    } finally {
      if (astaAbortRef.current === controller) {
        astaAbortRef.current = null;
        astaInFlightRef.current = false;
        setAstaBusy(false);
      }
    }
  }, [addLocalMarker]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.repeat || e.metaKey || e.ctrlKey || e.altKey) return;
      const target = e.target as HTMLElement | null;
      const tag = target?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target?.isContentEditable) return;
      if (e.key === "m" || e.key === "M") void markAsta();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [markAsta]);

  useEffect(() => {
    setAstaNote(null);
    return () => {
      astaAbortRef.current?.abort();
      astaAbortRef.current = null;
      astaInFlightRef.current = false;
      astaLastTriggerRef.current = 0;
      setAstaBusy(false);
    };
  }, [startedAt]);

  const target = useMemo(
    () => programTarget(
      clips && edits && moments ? { clips, edits, moments } : null,
      selectedClipId,
      selectedMomentId,
    ),
    [clips, edits, moments, selectedClipId, selectedMomentId],
  );
  const clip = target.clip;
  const edit = target.edit;

  const [mode, setMode] = useState<Mode>("evening");
  // un clip de la repetiție nu are montaj în seara aceasta: cronologia rămâne pe seară
  const effectiveMode: Mode = mode === "clip" && !edit && (!clip || clip.rehearsal) ? "evening" : mode;
  const activeMomentId = useMemo(
    () => activeMoment(moments ? { moments } : null, selectedMomentId)?.id ?? null,
    [moments, selectedMomentId],
  );
  const seekMatches = !!programSeek && (
    (!!clip && programSeek.clipId === clip.id && (!programSeek.editId || (!!edit && clip.edit_id === edit.id && programSeek.editId === edit.id)))
    || (!clip && !!edit && programSeek.editId === edit.id)
  );
  const selectedCutId = edit && seekMatches && programSeek.cutIndex != null
    ? `${edit.id}#${programSeek.cutIndex}` : null;

  // La clic pe un rând din „De ce așa”, comutăm automat Cronologia pe „Clipul” ca evidențierea cadrului să fie vizibilă
  const seekNonce = programSeek?.nonce ?? 0;
  const seekFocusTimeline = !!programSeek?.focusTimeline;
  useEffect(() => {
    if (seekNonce > 0 && seekFocusTimeline && (clip || edit)) {
      setMode("clip");
    }
  }, [seekNonce, seekFocusTimeline, clip, edit]);

  const scene = useMemo<Scene | null>(() => {
    if (!hasState || !shots || !moments || !journal || !signals || !beats || !sources) return null;
    return buildScene({ shots, moments, journal, localMarkers, signals, beats, sources, startedAt }, effectiveMode, clip, edit);
  }, [hasState, shots, moments, journal, localMarkers, signals, beats, sources, startedAt, effectiveMode, clip, edit]);

  const scrollRef = useRef<HTMLDivElement | null>(null);
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [hoverText, setHoverText] = useState<string | null>(null);

  const viewRef = useRef<View>({ t0: 0, pps: 1 });
  const autoFitRef = useRef(true);
  const hitsRef = useRef<Hit[]>([]);
  const hoverIdRef = useRef<string | null>(null);
  const rafRef = useRef<number>(0);
  const dragRef = useRef<{ x: number; t0: number; moved: boolean } | null>(null);
  const thumbsRef = useRef<Map<string, HTMLImageElement | "loading" | "error">>(new Map());
  const sessionRef = useRef<string>(startedAt);
  const drawNowRef = useRef<() => void>(() => {});

  const rows = useMemo<Row[]>(
    () => (scene && size.h > 0 ? layoutRows(size.h, scene.angles) : []),
    [scene, size.h],
  );
  const canvasH = useMemo(
    () => Math.max(size.h, totalRowsHeight(rows)),
    [size.h, rows],
  );

  // resetăm auto-fit când schimbăm modul, clipul/montajul în modul „clipul” sau seara
  const clipKey = effectiveMode === "clip" ? (clip?.id ?? edit?.id ?? "") : "";
  useEffect(() => { autoFitRef.current = true; }, [effectiveMode, clipKey, startedAt]);

  // invalidăm cache-ul miniaturilor la schimbarea serii (started_at)
  useEffect(() => {
    sessionRef.current = startedAt;
    thumbsRef.current.clear();
  }, [startedAt]);

  const bpm = effectiveMode === "clip"
    ? (edit ? (edit.tempo_bpm ?? null) : (scene?.beats?.tempo_bpm ?? null))
    : (scene?.beats?.tempo_bpm ?? null);
  const empty = !scene || (scene.blocks.length === 0 && scene.moments.length === 0 && !scene.potential);

  // observăm dimensiunea zonei vizibile (lățimea viewport-ului canvas și înălțimea containerului de scroll)
  useEffect(() => {
    const vp = viewportRef.current;
    const sc = scrollRef.current;
    if (!vp || !sc) return;
    const update = () => {
      const w = Math.max(0, Math.floor(vp.getBoundingClientRect().width));
      const h = Math.max(0, Math.floor(sc.getBoundingClientRect().height));
      setSize((cur) => (cur.w === w && cur.h === h ? cur : { w, h }));
    };
    update();
    const ro = new ResizeObserver(update);
    ro.observe(vp);
    ro.observe(sc);
    return () => ro.disconnect();
  }, [empty]);

  const drawNow = useCallback(() => {
    rafRef.current = 0;
    const canvas = canvasRef.current;
    if (!canvas || !scene || !hasState || size.w <= 0 || canvasH <= 0) return;

    const nowT = useGreffier.getState().state?.clock.now_t ?? 0;
    const effectiveEnd = effectiveMode === "evening" ? Math.max(scene.end, nowT) : scene.end;
    if (autoFitRef.current) {
      viewRef.current = fitView(scene.start, effectiveEnd, size.w, effectiveMode === "clip" ? 0.08 : 0.02);
    }

    const dpr = window.devicePixelRatio || 1;
    const pw = Math.round(size.w * dpr);
    const ph = Math.round(canvasH * dpr);
    if (canvas.width !== pw || canvas.height !== ph) {
      canvas.width = pw;
      canvas.height = ph;
    }
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const example = clockMode === "example";
    const session = sessionRef.current;
    const thumb = (url: string): CanvasImageSource | null => {
      if (example) return null;
      const full = mediaUrl(url);
      if (!full) return null;
      const cache = thumbsRef.current;
      const cached = cache.get(full);
      if (cached === "loading" || cached === "error") return null;
      if (cached) {
        // LRU: mutăm intrarea accesată la coadă
        cache.delete(full);
        cache.set(full, cached);
        return cached;
      }
      if (cache.size >= THUMB_CACHE_LIMIT) {
        const oldest = cache.keys().next().value;
        if (oldest !== undefined) cache.delete(oldest);
      }
      cache.set(full, "loading");
      const img = new Image();
      img.onload = () => {
        if (sessionRef.current !== session) return;
        const c = thumbsRef.current;
        if (c.size >= THUMB_CACHE_LIMIT && !c.has(full)) {
          const oldest = c.keys().next().value;
          if (oldest !== undefined) c.delete(oldest);
        }
        c.delete(full);
        c.set(full, img);
        if (!rafRef.current) rafRef.current = requestAnimationFrame(() => drawNowRef.current());
      };
      img.onerror = () => {
        if (sessionRef.current !== session) return;
        thumbsRef.current.set(full, "error");
      };
      img.src = full;
      return null;
    };

    const pbOffset = playbackOffsetS(getProgramPlayback(), clip, edit);
    const playhead = effectiveMode === "clip"
      ? (pbOffset != null
        ? scene.start + pbOffset
        : seekMatches && programSeek
          ? scene.start + programSeek.offsetS
          : nowT >= scene.start && nowT <= scene.end
            ? nowT
            : scene.start)
      : nowT;
    const liveCutIdx = effectiveMode === "clip" && edit && pbOffset != null
      ? cutIndexAt(edit, pbOffset)
      : null;
    const highlightedCutId = liveCutIdx != null && edit ? `${edit.id}#${liveCutIdx}` : selectedCutId;

    ctx.save();
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    hitsRef.current = paint(ctx, scene, {
      view: viewRef.current,
      rows,
      width: size.w,
      height: canvasH,
      playhead,
      hoverId: hoverIdRef.current,
      selectedMomentId: activeMomentId,
      selectedCutId: highlightedCutId,
      thumb,
    });
    ctx.restore();
  }, [scene, hasState, clockMode, size.w, canvasH, rows, effectiveMode, clip, edit, programSeek, seekMatches, activeMomentId, selectedCutId]);

  useEffect(() => {
    drawNowRef.current = drawNow;
  }, [drawNow]);

  const scheduleDraw = useCallback(() => {
    if (!rafRef.current) rafRef.current = requestAnimationFrame(() => drawNowRef.current());
  }, []);

  useEffect(() => {
    scheduleDraw();
    return () => { if (rafRef.current) { cancelAnimationFrame(rafRef.current); rafRef.current = 0; } };
  }, [drawNow, scheduleDraw]);

  // redesenăm în rAF când avansează ceasul serii (`clock.now_t`), fără să reconstruim scena
  useEffect(() => {
    let lastNow = useGreffier.getState().state?.clock.now_t;
    return useGreffier.subscribe((s) => {
      const nextNow = s.state?.clock.now_t;
      if (nextNow !== lastNow) {
        lastNow = nextNow;
        scheduleDraw();
      }
    });
  }, [scheduleDraw]);

  // redesenăm în rAF când avansează redarea reală a <video> din Program
  useEffect(() => subscribeProgramPlayback(scheduleDraw), [scheduleDraw]);

  // ascultăm schimbarea DPR (ex. mutare fereastră pe alt monitor / zoom browser)
  useEffect(() => {
    let mq: MediaQueryList | null = null;
    const listen = () => {
      if (mq) mq.removeEventListener("change", onChange);
      mq = window.matchMedia(`(resolution: ${window.devicePixelRatio}dppx)`);
      mq.addEventListener("change", onChange);
    };
    const onChange = () => {
      scheduleDraw();
      listen();
    };
    listen();
    return () => { if (mq) mq.removeEventListener("change", onChange); };
  }, [scheduleDraw]);

  // wheel: zoom în jurul cursorului (rotiță verticală sau pinch) și derulare orizontală (deltaX / Shift+rotiță)
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const rect = canvas.getBoundingClientRect();
      const x = e.clientX - rect.left;
      const v = viewRef.current;
      autoFitRef.current = false;
      if (e.ctrlKey || e.metaKey || (!e.shiftKey && Math.abs(e.deltaY) > Math.abs(e.deltaX))) {
        const factor = Math.pow(1.0025, -e.deltaY);
        viewRef.current = zoomAt(v, x, factor);
      } else {
        const dx = Math.abs(e.deltaX) >= Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
        viewRef.current = { ...v, t0: v.t0 + dx / v.pps };
      }
      scheduleDraw();
    };
    canvas.addEventListener("wheel", onWheel, { passive: false });
    return () => canvas.removeEventListener("wheel", onWheel);
  }, [scheduleDraw, empty]);

  const hitAt = (x: number, y: number): Hit | null => {
    const list = hitsRef.current;
    for (let i = list.length - 1; i >= 0; i--) {
      const h = list[i];
      if (x >= h.x0 && x <= h.x1 && y >= h.y0 && y <= h.y1) return h;
    }
    return null;
  };

  const describeHit = (h: Hit | null): string | null => {
    if (!h || !scene) return null;
    if (h.kind === "phase") {
      const m = scene.moments.find((x) => x.id === h.id);
      return m ? `${momentTitle(m)} · scor ${Math.round(m.score_total)}` : null;
    }
    if (h.kind === "marker") return `Asta! · ${wallClock(scene.startedAt, h.t0)}`;
    if (h.block) {
      const angle = ANGLE_LABEL[h.block.angle] ?? h.block.angle;
      const len = num(h.t1 - h.t0, 1);
      if (h.kind === "cut") {
        const hasTempo = scene.edit ? scene.edit.tempo_bpm != null : true;
        const beatsTxt = hasTempo && h.block.beats ? ` · ${num(h.block.beats, h.block.beats % 1 ? 1 : 0)} bătăi` : "";
        return `Cadru ${duration(h.t0 - scene.start)} · ${angle}${beatsTxt} (${len} s)`;
      }
      return `${wallClock(scene.startedAt, h.t0)} · ${angle} (${len} s)`;
    }
    return null;
  };

  const handleClick = (x: number, y: number) => {
    if (!scene || !edits || !clips || !moments) return;
    const hit = hitAt(x, y);
    if (!hit) return;
    if (hit.kind === "phase") {
      selectMoment(hit.id);
      return;
    }
    if (hit.kind === "marker") {
      const m = moments.find((mx) => hit.t0 >= mx.start_t && hit.t0 <= mx.end_t);
      if (m) selectMoment(m.id);
      return;
    }
    if (hit.kind === "cut" && (scene.clip || scene.edit)) {
      const targetClipId = scene.clip && (!scene.edit || scene.clip.edit_id === scene.edit.id)
        ? scene.clip.id
        : null;
      seekProgram(
        targetClipId,
        Math.max(0, hit.t0 - scene.start),
        hit.block?.cutIndex ?? null,
        { editId: scene.edit?.id ?? null },
      );
      return;
    }
    if (hit.kind === "shot" && hit.block) {
      const t = tOf(viewRef.current, x);
      const sourceId = hit.block.source_id;
      // verificăm sursa și intervalul [start_t, end_t] al cadrului din montaj,
      // ca un clic pe o cameră să nu sară la un cadru al altei camere
      for (const e of edits) {
        const cutIdx = e.cuts.findIndex(
          (c) => c.source_id === sourceId && t >= c.start_t - 1e-3 && t <= c.end_t + 1e-3,
        );
        if (cutIdx < 0) continue;
        const matchClip = clips.find((c) => c.edit_id === e.id && c.status !== "rejected") ?? null;
        const clamped = Math.max(e.clip_start_t, Math.min(e.clip_end_t, t));
        seekProgram(matchClip?.id ?? null, clamped - e.clip_start_t, cutIdx, { editId: e.id });
        return;
      }
      const matchSingle = clips.find(
        (c) => !c.edit_id && c.source_id === sourceId && c.start_t != null && c.end_t != null && t >= c.start_t && t <= c.end_t,
      );
      if (matchSingle && matchSingle.start_t != null) {
        seekProgram(matchSingle.id, t - matchSingle.start_t, null);
      }
    }
  };

  const onPointerDown = (e: React.PointerEvent<HTMLCanvasElement>) => {
    if (e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    dragRef.current = { x: e.clientX, t0: viewRef.current.t0, moved: false };
  };

  const onPointerMove = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;
    const drag = dragRef.current;
    if (drag) {
      const dx = e.clientX - drag.x;
      if (Math.abs(dx) > 4) drag.moved = true;
      if (drag.moved) {
        autoFitRef.current = false;
        viewRef.current = { ...viewRef.current, t0: drag.t0 - dx / viewRef.current.pps };
        scheduleDraw();
      }
      return;
    }
    const hit = hitAt(x, y);
    const nextId = hit?.id ?? null;
    if (nextId !== hoverIdRef.current) {
      hoverIdRef.current = nextId;
      setHoverText(describeHit(hit));
      scheduleDraw();
    }
  };

  const onPointerUp = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const drag = dragRef.current;
    dragRef.current = null;
    if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId);
    if (drag && !drag.moved) {
      const rect = e.currentTarget.getBoundingClientRect();
      handleClick(e.clientX - rect.left, e.clientY - rect.top);
    }
  };

  const onPointerCancel = (e: React.PointerEvent<HTMLCanvasElement>) => {
    dragRef.current = null;
    if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId);
  };

  const onLostPointerCapture = () => {
    dragRef.current = null;
  };

  const onPointerLeave = () => {
    if (hoverIdRef.current) {
      hoverIdRef.current = null;
      setHoverText(null);
      scheduleDraw();
    }
  };

  const zoomCenter = (factor: number) => {
    autoFitRef.current = false;
    viewRef.current = zoomAt(viewRef.current, size.w / 2, factor);
    scheduleDraw();
  };

  const fitAll = () => {
    if (!scene || size.w <= 0) return;
    const nowT = useGreffier.getState().state?.clock.now_t ?? 0;
    const effectiveEnd = effectiveMode === "evening" ? Math.max(scene.end, nowT) : scene.end;
    autoFitRef.current = true;
    viewRef.current = fitView(scene.start, effectiveEnd, size.w, effectiveMode === "clip" ? 0.08 : 0.02);
    scheduleDraw();
  };

  // cârlig de test (doar în dev): citește blocurile desenate și vederea curentă
  useEffect(() => {
    if (!import.meta.env.DEV) return;
    (window as unknown as { __timeline?: unknown }).__timeline = {
      getState: () => {
        const nowT = useGreffier.getState().state?.clock.now_t ?? 0;
        const pbOffset = playbackOffsetS(getProgramPlayback(), clip, edit);
        const playhead = scene
          ? (effectiveMode === "clip"
            ? (pbOffset != null
              ? scene.start + pbOffset
              : seekMatches && programSeek
                ? scene.start + programSeek.offsetS
                : nowT >= scene.start && nowT <= scene.end
                  ? nowT
                  : scene.start)
            : nowT)
          : null;
        const liveCutIdx = effectiveMode === "clip" && edit && pbOffset != null
          ? cutIndexAt(edit, pbOffset)
          : null;
        const highlightedCutId = liveCutIdx != null && edit ? `${edit.id}#${liveCutIdx}` : selectedCutId;
        return {
          mode: effectiveMode,
          view: { ...viewRef.current },
          width: size.w,
          height: canvasH,
          viewportHeight: size.h,
          rows,
          hits: hitsRef.current,
          activeMomentId,
          highlightedCutId,
          rulerBars: scene ? clipRulerBars(scene, viewRef.current, size.w) : [],
          scene: scene ? { ...scene, end: effectiveMode === "evening" ? Math.max(scene.end, nowT) : scene.end } : null,
          playhead,
        };
      },
      setView: (v: View) => { autoFitRef.current = false; viewRef.current = v; drawNow(); },
      setMode: (m: Mode) => setMode(m),
      paintNow: () => drawNow(),
    };
  }, [effectiveMode, size.w, size.h, canvasH, rows, scene, clip, edit, programSeek, seekMatches, activeMomentId, selectedCutId, drawNow]);

  return (
    <PanelFrame testId="panel-timeline"
      title={
        <>
          Cronologie
          {effectiveMode === "clip" && (edit || clip) && (
            <span className="tabular ml-2 text-sm font-semibold text-ink-muted">
              {edit ? `${shotCountLabel(edit)} · ${num(edit.clip_end_t - edit.clip_start_t, 1)} s` : clip ? `${num(clip.duration_s, 1)} s` : ""}
            </span>
          )}
        </>
      }
      aside={
        <div className="flex items-center gap-2">
          {hoverText && <span data-testid="timeline-hover" className="tabular max-w-[260px] truncate text-ink-soft">{hoverText}</span>}
          {astaNote && <span data-testid="asta-note" title={astaNote} className="max-w-[260px] truncate text-[13px] text-warn">{astaNote}</span>}
          <div className="mr-1 border-r border-rule pr-3">
            <button type="button" data-testid="mark-asta" disabled={!hasState || astaBusy} onClick={() => void markAsta()}
              title="Marchează momentul curent pe cronologie (tasta M)"
              className="flex shrink-0 items-center gap-1.5 rounded bg-[#f97316]/22 px-2.5 py-1 text-sm font-bold text-[#fdba74] ring-1 ring-inset ring-[#f97316]/80 transition-colors hover:bg-[#f97316]/32 focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-40">
              <Flag className="size-3.5" /> Asta! <kbd className="rounded-sm bg-[#f97316]/25 px-1 text-[13px] text-ink">M</kbd>
            </button>
          </div>
          <div role="tablist" aria-label="Mod cronologie" className="flex overflow-hidden rounded bg-bg ring-1 ring-rule">
            <button type="button" role="tab" aria-selected={effectiveMode === "evening"} data-testid="timeline-mode-evening"
              onClick={() => setMode("evening")}
              className={cn("px-3 py-1 text-sm font-semibold transition-colors",
                effectiveMode === "evening"
                  ? "bg-accent/20 text-accent ring-1 ring-inset ring-accent/60"
                  : "text-ink-soft hover:text-ink")}>
              Seara
            </button>
            <button type="button" role="tab" aria-selected={effectiveMode === "clip"} data-testid="timeline-mode-clip"
              disabled={!clip && !edit} onClick={() => setMode("clip")}
              className={cn("border-l border-rule px-3 py-1 text-sm font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-40",
                effectiveMode === "clip"
                  ? "bg-accent/20 text-accent ring-1 ring-inset ring-accent/60"
                  : "text-ink-soft hover:text-ink")}>
              Clipul
            </button>
          </div>
          <div className="flex items-center overflow-hidden rounded bg-panel-2 ring-1 ring-rule">
            <button type="button" data-testid="timeline-zoom-out" onClick={() => zoomCenter(1 / 1.4)} title="Depărtează"
              className="px-2 py-1 text-ink-soft hover:bg-[#34343a] hover:text-ink">
              <ZoomOut className="size-3.5" />
            </button>
            <button type="button" data-testid="timeline-fit" onClick={fitAll} title="Încadrează tot"
              className="border-x border-rule px-2 py-1 text-sm font-semibold text-ink-soft hover:bg-[#34343a] hover:text-ink">
              <span className="inline-flex items-center gap-1"><Maximize2 className="size-3" /> Tot</span>
            </button>
            <button type="button" data-testid="timeline-zoom-in" onClick={() => zoomCenter(1.4)} title="Apropie"
              className="px-2 py-1 text-ink-soft hover:bg-[#34343a] hover:text-ink">
              <ZoomIn className="size-3.5" />
            </button>
          </div>
        </div>
      }>
      {empty ? (
        <div className="flex h-full items-center justify-center text-ink-muted">Nimic în cronologie încă.</div>
      ) : (
        <div ref={scrollRef} data-testid="timeline-scroll" className="h-full min-h-0 overflow-x-hidden overflow-y-auto select-none">
          <div className="flex min-h-full items-stretch" style={{ minHeight: canvasH || undefined }}>
            <div data-testid="timeline-tracks" className="w-32 shrink-0 border-r border-rule bg-panel">
              {rows.map((r) => (
                <div key={r.key} style={{ height: r.h }}
                  className="flex items-center gap-2 border-b border-rule/60 px-2.5 text-[14px] font-semibold">
                  {r.kind === "ruler" && (
                    <span className="tabular truncate text-ink-soft">{bpm ? `${num(bpm, 0)} BPM` : "Timp"}</span>
                  )}
                  {r.kind === "phases" && <span className="truncate text-ink-soft">Potențial</span>}
                  {r.kind === "track" && r.angle && (
                    <>
                      <span className="size-2.5 shrink-0 rounded-xs" style={{ background: ANGLE_COLOR[r.angle] }} />
                      <span className="truncate text-ink">{ANGLE_LABEL[r.angle] ?? r.angle}</span>
                    </>
                  )}
                  {r.kind === "sound" && <span className="truncate text-ink-soft">Sunet</span>}
                </div>
              ))}
            </div>
            <div ref={viewportRef} className="relative min-w-0 flex-1 overflow-hidden">
              <canvas ref={canvasRef} data-testid="timeline-canvas"
                style={{ width: size.w || "100%", height: canvasH || "100%" }}
                onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp}
                onPointerCancel={onPointerCancel} onLostPointerCapture={onLostPointerCapture} onPointerLeave={onPointerLeave}
                className="block cursor-grab active:cursor-grabbing" />
            </div>
          </div>
        </div>
      )}
    </PanelFrame>
  );
}
