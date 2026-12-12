import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Maximize2, ZoomIn, ZoomOut } from "lucide-react";
import { useGrefier } from "@/store/state";
import { PanelFrame } from "@/components/PanelFrame";
import { mediaUrl } from "@/lib/api";
import { ANGLE_LABEL, clipEdit, momentTitle, programClip } from "@/lib/derive";
import { duration, num, wallClock } from "@/lib/format";
import { cn } from "@/lib/utils";
import {
  ANGLE_COLOR, buildScene, fitView, layoutRows, tOf, zoomAt,
  type Mode, type Row, type Scene, type View,
} from "./model";
import { paint, type Hit } from "./draw";

/** Cronologia pe canvas (B4): modurile „seara” și „clipul”, zoom/derulare, clic pe fază și pe cadru. */
export function TimelinePanel() {
  const state = useGrefier((s) => s.state);
  const selectedClipId = useGrefier((s) => s.selectedClipId);
  const selectedMomentId = useGrefier((s) => s.selectedMomentId);
  const programSeek = useGrefier((s) => s.programSeek);
  const selectMoment = useGrefier((s) => s.selectMoment);
  const seekProgram = useGrefier((s) => s.seekProgram);

  const clip = programClip(state, selectedClipId);
  const edit = clipEdit(state, clip);
  const [mode, setMode] = useState<Mode>("evening");
  const effectiveMode: Mode = mode === "clip" && !clip ? "evening" : mode;
  const activeMomentId = selectedMomentId ?? clip?.moment_id ?? null;
  const selectedCutId = clip && edit && programSeek?.clipId === clip.id && programSeek.cutIndex != null
    ? `${edit.id}#${programSeek.cutIndex}` : null;

  const scene = useMemo<Scene | null>(
    () => (state ? buildScene(state, effectiveMode, clip, edit) : null),
    [state, effectiveMode, clip, edit],
  );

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

  const rows = useMemo<Row[]>(
    () => (scene && size.h > 0 ? layoutRows(size.h, scene.angles) : []),
    [scene, size.h],
  );

  // resetăm auto-fit când schimbăm modul, clipul în modul „clipul” sau seara
  const clipKey = effectiveMode === "clip" ? clip?.id ?? "" : "";
  const startedAt = state?.clock.started_at ?? "";
  useEffect(() => { autoFitRef.current = true; }, [effectiveMode, clipKey, startedAt]);

  const bpm = effectiveMode === "clip" ? (edit?.tempo_bpm ?? scene?.beats?.tempo_bpm) : scene?.beats?.tempo_bpm;
  const empty = !scene || (scene.blocks.length === 0 && scene.moments.length === 0 && !scene.potential);

  // observăm dimensiunea zonei de canvas (reatașăm când `empty` trece în false)
  useEffect(() => {
    const el = viewportRef.current;
    if (!el) return;
    const update = () => {
      const r = el.getBoundingClientRect();
      const w = Math.max(0, Math.floor(r.width));
      const h = Math.max(0, Math.floor(r.height));
      setSize((cur) => (cur.w === w && cur.h === h ? cur : { w, h }));
    };
    update();
    const ro = new ResizeObserver(update);
    ro.observe(el);
    return () => ro.disconnect();
  }, [empty]);

  const drawNow = useCallback(() => {
    rafRef.current = 0;
    const canvas = canvasRef.current;
    if (!canvas || !scene || !state || size.w <= 0 || size.h <= 0) return;

    if (autoFitRef.current) {
      viewRef.current = fitView(scene.start, scene.end, size.w, effectiveMode === "clip" ? 0.08 : 0.02);
    }

    const dpr = window.devicePixelRatio || 1;
    const pw = Math.round(size.w * dpr);
    const ph = Math.round(size.h * dpr);
    if (canvas.width !== pw || canvas.height !== ph) {
      canvas.width = pw;
      canvas.height = ph;
    }
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const example = state.clock.mode === "example";
    const thumb = (url: string): CanvasImageSource | null => {
      if (example) return null;
      const full = mediaUrl(url);
      if (!full) return null;
      const cached = thumbsRef.current.get(full);
      if (cached === "loading" || cached === "error") return null;
      if (cached) return cached;
      thumbsRef.current.set(full, "loading");
      const img = new Image();
      img.onload = () => {
        thumbsRef.current.set(full, img);
        if (!rafRef.current) rafRef.current = requestAnimationFrame(drawNow);
      };
      img.onerror = () => { thumbsRef.current.set(full, "error"); };
      img.src = full;
      return null;
    };

    const playhead = effectiveMode === "clip"
      ? (clip && programSeek?.clipId === clip.id
        ? scene.start + programSeek.offsetS
        : state.clock.now_t >= scene.start && state.clock.now_t <= scene.end
          ? state.clock.now_t
          : scene.start)
      : state.clock.now_t;

    ctx.save();
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    hitsRef.current = paint(ctx, scene, {
      view: viewRef.current,
      rows,
      width: size.w,
      height: size.h,
      playhead,
      hoverId: hoverIdRef.current,
      selectedMomentId: activeMomentId,
      selectedCutId,
      thumb,
    });
    ctx.restore();
  }, [scene, state, size.w, size.h, rows, effectiveMode, clip, programSeek, activeMomentId, selectedCutId]);

  const scheduleDraw = useCallback(() => {
    if (!rafRef.current) rafRef.current = requestAnimationFrame(drawNow);
  }, [drawNow]);

  useEffect(() => {
    drawNow();
    return () => { if (rafRef.current) { cancelAnimationFrame(rafRef.current); rafRef.current = 0; } };
  }, [drawNow]);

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
    if (!h || !scene || !state) return null;
    if (h.kind === "phase") {
      const m = scene.moments.find((x) => x.id === h.id);
      return m ? `${momentTitle(m)} · scor ${Math.round(m.score_total)}` : null;
    }
    if (h.kind === "marker") return `Asta! · ${wallClock(scene.startedAt, h.t0)}`;
    if (h.block) {
      const angle = ANGLE_LABEL[h.block.angle] ?? h.block.angle;
      const len = num(h.t1 - h.t0, 1);
      if (h.kind === "cut") {
        const beats = h.block.beats ? ` · ${num(h.block.beats, h.block.beats % 1 ? 1 : 0)} bătăi` : "";
        return `Cadru ${duration(h.t0 - scene.start)} · ${angle}${beats} (${len} s)`;
      }
      return `${wallClock(scene.startedAt, h.t0)} · ${angle} (${len} s)`;
    }
    return null;
  };

  const handleClick = (x: number, y: number) => {
    if (!scene || !state) return;
    const hit = hitAt(x, y);
    if (!hit) return;
    if (hit.kind === "phase") {
      selectMoment(hit.id);
      return;
    }
    if (hit.kind === "marker") {
      const m = state.moments.find((x) => hit.t0 >= x.start_t && hit.t0 <= x.end_t);
      if (m) selectMoment(m.id);
      return;
    }
    if (hit.kind === "cut" && scene.clip) {
      seekProgram(scene.clip.id, Math.max(0, hit.t0 - scene.start), hit.block?.cutIndex ?? null);
      return;
    }
    if (hit.kind === "shot") {
      const t = tOf(viewRef.current, x);
      // dacă secvența atinge un montaj existent, sărim direct în Program la acel cadru
      const matchEdit = state.edits.find((e) => t >= e.clip_start_t && t <= e.clip_end_t)
        ?? state.edits.find((e) => hit.t1 > e.clip_start_t && hit.t0 < e.clip_end_t);
      if (matchEdit) {
        const matchClip = state.clips.find((c) => c.edit_id === matchEdit.id);
        if (matchClip) {
          const clamped = Math.max(matchEdit.clip_start_t, Math.min(matchEdit.clip_end_t, t));
          const cutIdx = matchEdit.cuts.findIndex((c) => clamped >= c.start_t - 1e-3 && clamped <= c.end_t + 1e-3);
          seekProgram(matchClip.id, clamped - matchEdit.clip_start_t, cutIdx >= 0 ? cutIdx : null);
          return;
        }
      }
      const matchClip = state.clips.find((c) => c.start_t != null && c.end_t != null && t >= c.start_t && t <= c.end_t);
      if (matchClip && matchClip.start_t != null) {
        seekProgram(matchClip.id, t - matchClip.start_t, null);
        return;
      }
      const matchMoment = state.moments.find((m) => t >= m.start_t && t <= m.end_t);
      if (matchMoment) selectMoment(matchMoment.id);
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
    autoFitRef.current = true;
    viewRef.current = fitView(scene.start, scene.end, size.w, effectiveMode === "clip" ? 0.08 : 0.02);
    scheduleDraw();
  };

  // cârlig de test (doar în dev): citește blocurile desenate și vederea curentă
  useEffect(() => {
    if (!import.meta.env.DEV) return;
    (window as unknown as { __timeline?: unknown }).__timeline = {
      getState: () => ({
        mode: effectiveMode,
        view: { ...viewRef.current },
        width: size.w,
        height: size.h,
        rows,
        hits: hitsRef.current,
        scene,
      }),
      setView: (v: View) => { autoFitRef.current = false; viewRef.current = v; drawNow(); },
      setMode: (m: Mode) => setMode(m),
      paintNow: () => drawNow(),
    };
  }, [effectiveMode, size.w, size.h, rows, scene, drawNow]);

  return (
    <PanelFrame testId="panel-timeline"
      title={
        <>
          Cronologie
          {effectiveMode === "clip" && clip && (
            <span className="tabular ml-2 text-sm font-semibold text-ink-muted">
              {edit ? `${edit.cuts.length} cadre · ${num(edit.clip_end_t - edit.clip_start_t, 1)} s` : `${num(clip.duration_s, 1)} s`}
            </span>
          )}
        </>
      }
      aside={
        <div className="flex items-center gap-2">
          {hoverText && <span data-testid="timeline-hover" className="tabular max-w-[320px] truncate text-ink-soft">{hoverText}</span>}
          <div role="tablist" aria-label="Mod cronologie" className="flex overflow-hidden rounded bg-bg ring-1 ring-rule">
            <button type="button" role="tab" aria-selected={effectiveMode === "evening"} data-testid="timeline-mode-evening"
              onClick={() => setMode("evening")}
              className={cn("px-2.5 py-0.5 text-[13px] font-bold transition-colors",
                effectiveMode === "evening" ? "bg-accent/15 text-accent" : "text-ink-soft hover:text-ink")}>
              Seara
            </button>
            <button type="button" role="tab" aria-selected={effectiveMode === "clip"} data-testid="timeline-mode-clip"
              disabled={!clip} onClick={() => setMode("clip")}
              className={cn("border-l border-rule px-2.5 py-0.5 text-[13px] font-bold transition-colors disabled:cursor-not-allowed disabled:opacity-40",
                effectiveMode === "clip" ? "bg-accent/15 text-accent" : "text-ink-soft hover:text-ink")}>
              Clipul
            </button>
          </div>
          <div className="flex items-center overflow-hidden rounded bg-panel-2 ring-1 ring-rule">
            <button type="button" data-testid="timeline-zoom-out" onClick={() => zoomCenter(1 / 1.4)} title="Depărtează"
              className="px-2 py-1 text-ink-soft hover:bg-[#34343a] hover:text-ink">
              <ZoomOut className="size-3.5" />
            </button>
            <button type="button" data-testid="timeline-fit" onClick={fitAll} title="Încadrează tot"
              className="border-x border-rule px-2 py-0.5 text-[13px] font-semibold text-ink-soft hover:bg-[#34343a] hover:text-ink">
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
        <div className="flex h-full min-h-0 overflow-hidden select-none">
          <div data-testid="timeline-tracks" className="w-28 shrink-0 overflow-hidden border-r border-rule bg-panel">
            {rows.map((r) => (
              <div key={r.key} style={{ height: r.h }}
                className="flex items-center gap-1.5 border-b border-rule/60 px-2.5 text-[13px] font-semibold">
                {r.kind === "ruler" && (
                  <span className="tabular truncate text-ink-muted">{bpm ? `${num(bpm, 0)} BPM` : "Timp"}</span>
                )}
                {r.kind === "phases" && <span className="truncate text-ink-muted">Potențial</span>}
                {r.kind === "track" && r.angle && (
                  <>
                    <span className="size-2.5 shrink-0 rounded-xs" style={{ background: ANGLE_COLOR[r.angle] }} />
                    <span className="truncate text-ink-soft">{ANGLE_LABEL[r.angle] ?? r.angle}</span>
                  </>
                )}
                {r.kind === "sound" && <span className="truncate text-ink-muted">Sunet</span>}
              </div>
            ))}
          </div>
          <div ref={viewportRef} className="relative min-w-0 flex-1 overflow-hidden">
            <canvas ref={canvasRef} data-testid="timeline-canvas"
              onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp} onPointerLeave={onPointerLeave}
              className="block size-full cursor-grab active:cursor-grabbing" />
          </div>
        </div>
      )}
    </PanelFrame>
  );
}
