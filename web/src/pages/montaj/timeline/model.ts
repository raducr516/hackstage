// Cronologia (B4): scara de timp, rândurile și blocurile, calculate pur din stare.
// Desenul (draw.ts) și testele folosesc exact aceleași funcții, deci poziția unui bloc
// pe ecran se poate compara cu timpul lui.
import type { Angle, Beats, Clip, Edit, JournalLine, Moment, Shot, SignalSeries, Signals, Source } from "@/lib/contract";
import type { LocalMarker } from "@/store/state";

export type Mode = "evening" | "clip";

/** Vederea: timpul din marginea stângă și câți pixeli are o secundă. */
export interface View { t0: number; pps: number }

export const xOf = (v: View, t: number) => (t - v.t0) * v.pps;
export const tOf = (v: View, x: number) => v.t0 + x / v.pps;

/** Ordinea fixă a pistelor; culorile trec validatorul de paletă (dataviz) pe fundalul panoului,
 *  iar unghiul are mereu și eticheta lui, deci nu e doar culoare. */
export const ANGLE_ORDER: Angle[] = ["wide", "closeup", "medium", "crowd", "aerial", "broadcast", "other", "unknown"];
export const ANGLE_COLOR: Record<Angle, string> = {
  wide: "#338ced", closeup: "#00a888", medium: "#9887ef", crowd: "#e24d8b", aerial: "#d28e05",
  broadcast: "#8d8b86", other: "#5c5b58", unknown: "#5c5b58",
};

export const RULER_H = 28;
export const PHASE_H = 48;
export const SOUND_H = 28;
const TRACK_MIN = 20;
const TRACK_MAX = 40;

export interface Row { key: string; kind: "ruler" | "phases" | "track" | "sound"; angle?: Angle; y: number; h: number }

/** Rândurile de sus în jos: rigla, fazele cu curba, câte o pistă pe unghi, sunetul. */
export function layoutRows(height: number, angles: Angle[]): Row[] {
  const free = height - RULER_H - PHASE_H - SOUND_H;
  const th = angles.length ? Math.max(TRACK_MIN, Math.min(TRACK_MAX, Math.floor(free / angles.length))) : 0;
  const rows: Row[] = [{ key: "ruler", kind: "ruler", y: 0, h: RULER_H }, { key: "phases", kind: "phases", y: RULER_H, h: PHASE_H }];
  let y = RULER_H + PHASE_H;
  for (const a of angles) { rows.push({ key: `track-${a}`, kind: "track", angle: a, y, h: th }); y += th; }
  rows.push({ key: "sound", kind: "sound", y, h: SOUND_H });
  return rows;
}

export function totalRowsHeight(rows: Row[]): number {
  const last = rows[rows.length - 1];
  return last ? last.y + last.h : 0;
}

export interface Block {
  kind: "shot" | "cut";
  id: string;
  source_id: string;
  angle: Angle;
  t0: number;
  t1: number;
  /** cadrul face parte din montajul arătat (modul „clipul”) */
  chosen: boolean;
  borrowed?: boolean;
  beats?: number;
  thumbnail?: string | null;
  open?: boolean;
  /** indexul cadrului în montaj (modul „clipul”) */
  cutIndex?: number;
}

export interface TimelineMarker { id: string; t: number; text: string }

export interface Scene {
  mode: Mode;
  /** intervalul care are sens de arătat */
  start: number;
  end: number;
  angles: Angle[];
  blocks: Block[];
  moments: Moment[];
  markers: TimelineMarker[];
  potential: SignalSeries | null;
  loudness: SignalSeries | null;
  beats: Beats | null;
  /** în modul „clipul” */
  edit: Edit | null;
  clip: Clip | null;
  startedAt: string;
}

export interface SceneInputs {
  shots: Shot[];
  moments: Moment[];
  journal: JournalLine[];
  localMarkers?: LocalMarker[];
  signals: Signals;
  beats: Beats[];
  sources: Source[];
  startedAt: string;
}

function eveningSeries(signals: Signals, name: string): SignalSeries | null {
  return signals.series.find((s) => s.name === name && !s.source_id && s.values.length > 0) ?? null;
}

/** Pista de sunet: doar serii nevide; loudness de seară, apoi sursa de referință (loudness/level_1s/level), apoi orice sursă. */
function pickSoundSeries(signals: Signals, sources: Source[]): SignalSeries | null {
  const nonEmpty = signals.series.filter((s) => s.values.length > 0);
  const eveningLoudness = nonEmpty.find((s) => s.name === "loudness" && !s.source_id);
  if (eveningLoudness) return eveningLoudness;
  const ref = sources.find((s) => s.sync_reference)?.id;
  const names = ["loudness", "level_1s", "level"];
  if (ref) {
    for (const name of names) {
      const onRef = nonEmpty.find((s) => s.name === name && s.source_id === ref);
      if (onRef) return onRef;
    }
  }
  for (const name of names) {
    const any = nonEmpty.find((s) => s.name === name);
    if (any) return any;
  }
  return null;
}

/** Bătăile de folosit: ale sursei de sunet a montajului, altfel ale referinței, altfel primele cu tempo. */
function pickBeats(beats: Beats[], sources: Source[], preferSource?: string | null): Beats | null {
  const ref = sources.find((s) => s.sync_reference)?.id;
  return beats.find((b) => b.source_id === preferSource)
    ?? beats.find((b) => b.source_id === ref)
    ?? beats.find((b) => b.tempo_bpm)
    ?? beats[0] ?? null;
}

function sortAngles(set: Set<Angle>): Angle[] {
  return ANGLE_ORDER.filter((a) => set.has(a));
}

export function buildScene(inp: SceneInputs, mode: Mode, clip: Clip | null, edit: Edit | null): Scene {
  const serverMarkers: TimelineMarker[] = inp.journal
    .filter((j) => j.kind === "marker")
    .map((j) => ({ id: `marker-${j.seq}`, t: j.t, text: j.text }));
  const localMarkers: TimelineMarker[] = (inp.localMarkers ?? []).map((m) => ({
    id: m.id,
    t: m.t,
    text: m.text,
  }));
  const base = {
    moments: inp.moments,
    markers: [...serverMarkers, ...localMarkers],
    potential: eveningSeries(inp.signals, "potential"),
    loudness: pickSoundSeries(inp.signals, inp.sources),
    startedAt: inp.startedAt,
  };
  const shots: Block[] = inp.shots.map((s) => ({
    kind: "shot", id: s.id, source_id: s.source_id, angle: s.angle, t0: s.start_t, t1: s.end_t,
    chosen: false, thumbnail: s.thumbnail, open: s.open,
  }));

  if (mode === "clip") {
    const start = edit ? edit.clip_start_t : clip?.start_t ?? 0;
    const end = edit ? edit.clip_end_t : clip?.end_t ?? start;
    const cuts: Block[] = edit
      ? edit.cuts.map((c, i) => ({
        kind: "cut", id: `${edit.id}#${i}`, source_id: c.source_id, angle: c.angle, t0: c.start_t, t1: c.end_t,
        chosen: true, borrowed: c.borrowed, beats: c.beats, cutIndex: i,
      }))
      : clip && clip.start_t != null && clip.end_t != null && clip.source_id
        ? [{
          kind: "cut", id: `${clip.id}#0`, source_id: clip.source_id,
          angle: inp.sources.find((s) => s.id === clip.source_id)?.angle ?? "unknown",
          t0: clip.start_t, t1: clip.end_t, chosen: true, cutIndex: 0,
        }]
        : [];
    // pe lângă cadrele alese, secvențele din care s-ar fi putut alege (șterse), în jurul clipului
    const pad = Math.max(4, (end - start) * 0.15);
    const context = shots.filter((b) => b.t1 > start - pad && b.t0 < end + pad);
    const angles = sortAngles(new Set([...cuts, ...context].map((b) => b.angle)));
    return {
      ...base, mode, start, end, angles, blocks: [...context, ...cuts],
      beats: pickBeats(inp.beats, inp.sources, edit?.audio_source_id ?? clip?.source_id), edit, clip,
    };
  }

  const ends = [...inp.shots.map((s) => s.end_t), ...inp.moments.map((m) => m.end_t)];
  const angles = sortAngles(new Set(shots.map((b) => b.angle)));
  return {
    ...base, mode, start: 0, end: Math.max(1, ...ends), angles, blocks: shots,
    beats: pickBeats(inp.beats, inp.sources), edit: null, clip: null,
  };
}

/** Pasul etichetelor de timp: cel mai mic pas care lasă cel puțin `minPx` între etichete. */
const STEPS = [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600];
export function tickStep(pps: number, minPx = 92): number {
  return STEPS.find((s) => s * pps >= minPx) ?? 3600;
}

/** Bătăile tari (începutul măsurilor) din fereastra bătăilor; fără ele, grila din tempo. */
export function downbeats(beats: Beats | null, from: number, to: number, origin?: number): number[] {
  if (!beats) return [];
  if (beats.downbeats.length) return beats.downbeats.filter((t) => t >= from - 1e-6 && t <= to + 1e-6);
  if (!beats.tempo_bpm) return [];
  const bar = (4 * 60) / beats.tempo_bpm;
  const o = origin ?? beats.window.start_t;
  const out: number[] = [];
  for (let t = o + Math.ceil((from - o) / bar) * bar; t <= to; t += bar) out.push(t);
  return out;
}

export const MIN_PPS = 0.05;
export const MAX_PPS = 400;

export function clampPps(pps: number): number {
  return Math.max(MIN_PPS, Math.min(MAX_PPS, pps));
}

/** Vederea care încape tot intervalul [a, b] în lățimea dată, cu o margine mică. */
export function fitView(a: number, b: number, width: number, margin = 0.02): View {
  const span = Math.max(1, b - a);
  const pad = span * margin;
  const pps = clampPps(width / (span + 2 * pad));
  const mid = (a + b) / 2;
  return { t0: mid - width / (2 * pps), pps };
}

/** Zoom în jurul unui punct de pe ecran (timpul de sub cursor rămâne pe loc). */
export function zoomAt(v: View, x: number, factor: number): View {
  const pps = clampPps(v.pps * factor);
  const t = tOf(v, x);
  return { t0: t - x / pps, pps };
}

/** Valoarea unei serii la timpul t (cea mai apropiată, fără interpolare); null în afara ei. */
export function seriesAt(s: SignalSeries, t: number): number | null {
  const i = Math.round((t - s.t0) / s.dt);
  return i >= 0 && i < s.values.length ? s.values[i] : null;
}
