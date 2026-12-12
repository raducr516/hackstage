// Desenul cronologiei pe canvas. Pur față de DOM: primește contextul, scena, vederea, și
// întoarce ce a desenat (dreptunghiurile), pentru clic, hover și teste.
import { duration, wallClock } from "@/lib/format";
import { momentTitle } from "@/lib/derive";
import {
  ANGLE_COLOR, downbeats, tickStep, xOf, type Block, type Row, type Scene, type View,
} from "./model";

export interface Hit {
  kind: "shot" | "cut" | "phase" | "marker";
  id: string;
  t0: number;
  t1: number;
  x0: number;
  x1: number;
  y0: number;
  y1: number;
  block?: Block;
}

export interface Paint {
  view: View;
  rows: Row[];
  width: number;
  height: number;
  playhead: number | null;
  hoverId: string | null;
  selectedMomentId: string | null;
  selectedCutId?: string | null;
  /** miniatura gata de desenat, sau null (se încarcă / lipsește) */
  thumb: (url: string) => CanvasImageSource | null;
}

const C = {
  panel: "#1a1a1c",
  lane: "#202023",
  laneAlt: "#1d1d20",
  rule: "#3f3f44",
  ink: "#f0efec",
  soft: "#c9c7c2",
  muted: "#b0aea8",
  accent: "#f2d24b",
  sound: "#8d8b86",
  outside: "rgba(11,11,12,0.62)",
};
const FONT = '600 13px "Archivo Variable", Arial, sans-serif';
const FONT_BOLD = '700 13px "Archivo Variable", Arial, sans-serif';

/** Text tăiat cu „…” ca să încapă în `max` pixeli; gol dacă nu încape nici o literă. */
function fit(ctx: CanvasRenderingContext2D, text: string, max: number): string {
  if (max < 14) return "";
  if (ctx.measureText(text).width <= max) return text;
  let lo = 0, hi = text.length;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (ctx.measureText(text.slice(0, mid) + "…").width <= max) lo = mid; else hi = mid - 1;
  }
  return lo > 0 ? text.slice(0, lo) + "…" : "";
}

function hatch(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, color: string) {
  ctx.save();
  ctx.beginPath();
  ctx.rect(x, y, w, h);
  ctx.clip();
  ctx.strokeStyle = color;
  ctx.lineWidth = 1;
  ctx.beginPath();
  for (let i = x - h; i < x + w; i += 6) { ctx.moveTo(i, y + h); ctx.lineTo(i + h, y); }
  ctx.stroke();
  ctx.restore();
}

function ruler(ctx: CanvasRenderingContext2D, s: Scene, p: Paint, row: Row) {
  const { view: v, width } = p;
  const t0 = v.t0, t1 = v.t0 + width / v.pps;
  ctx.fillStyle = C.panel;
  ctx.fillRect(0, row.y, width, row.h);
  ctx.font = FONT;
  ctx.textBaseline = "top";

  // porțiunile fără ritm, hașurate pe toată înălțimea riglei
  for (const nr of s.beats?.no_rhythm ?? []) {
    if (nr.end_t < t0 || nr.start_t > t1) continue;
    const a = xOf(v, nr.start_t), b = xOf(v, nr.end_t);
    hatch(ctx, a, row.y, b - a, row.h, "rgba(176,174,168,0.22)");
  }

  const bars = downbeats(s.beats, t0, t1, s.mode === "clip" ? s.start : undefined);
  const barPx = s.beats?.tempo_bpm ? (240 / s.beats.tempo_bpm) * v.pps : 0;

  if (s.mode === "clip" && bars.length && (s.edit?.tempo_bpm ?? s.beats?.tempo_bpm)) {
    // măsurile clipului, numerotate de la prima bătaie tare din clip
    const first = downbeats(s.beats, s.start - 0.05, s.end + 60, s.start)[0] ?? s.start;
    const barLen = 240 / (s.edit?.tempo_bpm ?? s.beats!.tempo_bpm!);
    const every = Math.max(1, Math.ceil(36 / Math.max(1, barPx)));
    for (const t of bars) {
      const n = Math.round((t - first) / barLen) + 1;
      const x = xOf(v, t);
      ctx.fillStyle = C.rule;
      ctx.fillRect(Math.round(x), row.y + row.h - 10, 1, 10);
      if (n >= 1 && (n - 1) % every === 0) {
        ctx.fillStyle = t >= s.start - 0.01 && t <= s.end + 0.01 ? C.ink : C.muted;
        ctx.fillText(n === 1 ? "măsura 1" : String(n), x + 4, row.y + 5);
      }
    }
    // bătăile, mai scurte, când sunt destul de rare ca să se vadă
    if (barPx / 4 >= 7) {
      ctx.fillStyle = "rgba(176,174,168,0.45)";
      for (const t of s.beats?.beats ?? []) {
        if (t < t0 || t > t1) continue;
        ctx.fillRect(Math.round(xOf(v, t)), row.y + row.h - 5, 1, 5);
      }
    }
  } else {
    const step = tickStep(v.pps);
    const minor = step / (step >= 60 ? 6 : 5);
    ctx.fillStyle = C.rule;
    for (let t = Math.ceil(t0 / minor) * minor; t <= t1; t += minor) {
      ctx.fillRect(Math.round(xOf(v, t)), row.y + row.h - 4, 1, 4);
    }
    // măsurile, ca semne scurte jos, când există tempo și au loc
    if (barPx >= 5) {
      ctx.fillStyle = "rgba(176,174,168,0.55)";
      for (const t of bars) ctx.fillRect(Math.round(xOf(v, t)), row.y + row.h - 8, 1, 8);
    }
    for (let t = Math.ceil(t0 / step) * step; t <= t1; t += step) {
      const x = xOf(v, t);
      ctx.fillStyle = C.rule;
      ctx.fillRect(Math.round(x), row.y + row.h - 12, 1, 12);
      ctx.fillStyle = C.soft;
      const label = s.mode === "clip" ? duration(t - s.start) : wallClock(s.startedAt, t);
      if (t >= 0 && x + 60 <= width) ctx.fillText(label, x + 4, row.y + 5);
    }
  }
  ctx.fillStyle = C.rule;
  ctx.fillRect(0, row.y + row.h - 1, width, 1);
}

function phases(ctx: CanvasRenderingContext2D, s: Scene, p: Paint, row: Row, hits: Hit[]) {
  const { view: v, width } = p;
  ctx.fillStyle = C.lane;
  ctx.fillRect(0, row.y, width, row.h);

  for (const m of s.moments) {
    const a = xOf(v, m.start_t), b = xOf(v, m.end_t);
    if (b < 0 || a > width) continue;
    const sel = m.id === p.selectedMomentId;
    const hov = p.hoverId === m.id;
    ctx.fillStyle = sel ? "rgba(242,210,75,0.16)" : hov ? "rgba(255,255,255,0.13)" : "rgba(255,255,255,0.08)";
    ctx.fillRect(a, row.y + 1, b - a, row.h - 2);
    ctx.strokeStyle = sel ? C.accent : "rgba(255,255,255,0.32)";
    ctx.lineWidth = sel ? 2 : 1;
    ctx.strokeRect(a + 0.5, row.y + 1.5, b - a - 1, row.h - 3);
    // vârful fazei
    const xp = xOf(v, m.peak_t);
    ctx.setLineDash([3, 3]);
    ctx.strokeStyle = sel ? C.accent : "rgba(240,239,236,0.55)";
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(Math.round(xp) + 0.5, row.y + 2); ctx.lineTo(Math.round(xp) + 0.5, row.y + row.h - 2); ctx.stroke();
    ctx.setLineDash([]);
    hits.push({ kind: "phase", id: m.id, t0: m.start_t, t1: m.end_t, x0: a, x1: b, y0: row.y, y1: row.y + row.h });
  }

  // curba de potențial viral (0..1), peste faze
  const pot = s.potential;
  if (pot && pot.values.length) {
    const top = row.y + 4, h = row.h - 8;
    const i0 = Math.max(0, Math.floor((v.t0 - pot.t0) / pot.dt) - 1);
    const i1 = Math.min(pot.values.length - 1, Math.ceil((v.t0 + width / v.pps - pot.t0) / pot.dt) + 1);
    if (i1 >= i0) {
      const step = Math.max(1, Math.floor((i1 - i0) / (width / 2)));
      ctx.beginPath();
      let first = true;
      let lastX = 0;
      for (let i = i0; i <= i1; i += step) {
        const x = xOf(v, pot.t0 + i * pot.dt);
        const y = top + h * (1 - Math.max(0, Math.min(1, pot.values[i])));
        if (first) { ctx.moveTo(x, y); first = false; } else ctx.lineTo(x, y);
        lastX = x;
      }
      ctx.strokeStyle = C.accent;
      ctx.lineWidth = 2;
      ctx.lineJoin = "round";
      ctx.stroke();
      ctx.lineTo(lastX, row.y + row.h);
      ctx.lineTo(xOf(v, pot.t0 + i0 * pot.dt), row.y + row.h);
      ctx.closePath();
      ctx.fillStyle = "rgba(242,210,75,0.08)";
      ctx.fill();
    }
  }

  // titlurile fazelor, deasupra curbei, pe un fond ca să rămână lizibile
  ctx.font = FONT_BOLD;
  ctx.textBaseline = "middle";
  for (const m of s.moments) {
    const a = Math.max(0, xOf(v, m.start_t)), b = Math.min(width, xOf(v, m.end_t));
    const text = fit(ctx, `${momentTitle(m)} · ${Math.round(m.score_total)}`, b - a - 12);
    if (!text) continue;
    const w = ctx.measureText(text).width;
    ctx.fillStyle = "rgba(26,26,28,0.82)";
    ctx.fillRect(a + 3, row.y + 4, w + 8, 18);
    ctx.fillStyle = m.id === p.selectedMomentId ? C.accent : C.ink;
    ctx.fillText(text, a + 7, row.y + 13);
  }

  // apăsările „Asta!” de pe telefon
  for (const j of s.markers) {
    const x = xOf(v, j.t);
    if (x < -40 || x > width + 4) continue;
    ctx.fillStyle = C.ink;
    ctx.fillRect(Math.round(x) - 1, row.y, 2, row.h);
    const label = "Asta!";
    const w = ctx.measureText(label).width + 10;
    const bx = Math.round(x) + 2, by = row.y + row.h - 20;
    ctx.fillStyle = C.ink;
    ctx.fillRect(bx, by, w, 18);
    ctx.fillStyle = "#111113";
    ctx.fillText(label, bx + 5, by + 9);
    hits.push({ kind: "marker", id: `marker-${j.seq}`, t0: j.t, t1: j.t, x0: x - 3, x1: bx + w, y0: by, y1: by + 18 });
  }
}

function blocks(ctx: CanvasRenderingContext2D, s: Scene, p: Paint, rows: Row[], hits: Hit[]) {
  const { view: v, width } = p;
  const byAngle = new Map(rows.filter((r) => r.kind === "track").map((r) => [r.angle!, r]));
  rows.forEach((r, i) => {
    if (r.kind !== "track") return;
    ctx.fillStyle = i % 2 ? C.laneAlt : C.lane;
    ctx.fillRect(0, r.y, width, r.h);
    ctx.fillStyle = "rgba(63,63,68,0.7)";
    ctx.fillRect(0, r.y + r.h - 1, width, 1);
  });

  ctx.font = FONT;
  ctx.textBaseline = "middle";
  // întâi secvențele (în „clipul” doar context, șterse), apoi cadrele alese
  for (const pass of [false, true]) {
    for (const b of s.blocks) {
      if (b.chosen !== pass) continue;
      const row = byAngle.get(b.angle);
      if (!row) continue;
      const x0 = xOf(v, b.t0), x1 = xOf(v, b.t1);
      if (x1 < 0 || x0 > width) continue;
      const y0 = row.y + 2, h = row.h - 4;
      const color = ANGLE_COLOR[b.angle];
      const context = s.mode === "clip" && !b.chosen;
      const w = Math.max(1, x1 - x0 - 2); // 2 px între blocuri vecine
      ctx.globalAlpha = context ? 0.28 : 1;
      ctx.fillStyle = color;
      ctx.fillRect(x0 + 1, y0, w, h);
      ctx.globalAlpha = 1;

      // miniatura secvenței, în stânga blocului, dacă încape și s-a încărcat
      const tw = Math.round((h - 4) * 16 / 9);
      if (!context && b.thumbnail && h >= 18 && w >= tw + 8) {
        const img = p.thumb(b.thumbnail);
        if (img) ctx.drawImage(img, x0 + 3, y0 + 2, tw, h - 4);
      }
      if (b.borrowed) hatch(ctx, x0 + 1, y0, w, h, "rgba(17,17,19,0.55)");
      if (b.open) {
        // secvența curentă încă crește: margine dreaptă deschisă, punctată
        ctx.setLineDash([2, 3]);
        ctx.strokeStyle = C.ink;
        ctx.beginPath(); ctx.moveTo(x0 + w + 0.5, y0); ctx.lineTo(x0 + w + 0.5, y0 + h); ctx.stroke();
        ctx.setLineDash([]);
      }
      if (p.hoverId === b.id || p.selectedCutId === b.id) {
        ctx.strokeStyle = p.selectedCutId === b.id ? C.accent : C.ink;
        ctx.lineWidth = 2;
        ctx.strokeRect(x0 + 2, y0 + 1, w - 2, h - 2);
      }
      if (b.kind === "cut" && h >= 16) {
        const label = b.beats ? `${b.beats} b` : "";
        const text = label ? fit(ctx, label, w - 10) : "";
        if (text) { ctx.fillStyle = "#0b0b0c"; ctx.fillText(text, x0 + 6, y0 + h / 2 + 0.5); }
      }
      hits.push({ kind: b.kind, id: b.id, t0: b.t0, t1: b.t1, x0, x1, y0, y1: y0 + h, block: b });
    }
  }
}

function sound(ctx: CanvasRenderingContext2D, s: Scene, p: Paint, row: Row) {
  const { view: v, width } = p;
  ctx.fillStyle = C.lane;
  ctx.fillRect(0, row.y, width, row.h);
  const lo = s.loudness;
  const mid = row.y + row.h / 2;
  ctx.fillStyle = C.rule;
  ctx.fillRect(0, Math.round(mid), width, 1);
  if (!lo || !lo.values.length) return;
  // anvelopa tăriei (LUFS → 0..1, de la −40 la −5), oglindită în jurul mijlocului
  const amp = (x: number) => Math.max(0, Math.min(1, (x + 40) / 35));
  const half = row.h / 2 - 3;
  const i0 = Math.max(0, Math.floor((v.t0 - lo.t0) / lo.dt) - 1);
  const i1 = Math.min(lo.values.length - 1, Math.ceil((v.t0 + width / v.pps - lo.t0) / lo.dt) + 1);
  if (i1 < i0) return;
  const step = Math.max(1, Math.floor((i1 - i0) / (width / 2)));
  ctx.beginPath();
  ctx.moveTo(xOf(v, lo.t0 + i0 * lo.dt), mid);
  for (let i = i0; i <= i1; i += step) ctx.lineTo(xOf(v, lo.t0 + i * lo.dt), mid - half * amp(lo.values[i]));
  for (let i = i1 - ((i1 - i0) % step); i >= i0; i -= step) ctx.lineTo(xOf(v, lo.t0 + i * lo.dt), mid + half * amp(lo.values[i]));
  ctx.closePath();
  ctx.fillStyle = "rgba(141,139,134,0.75)";
  ctx.fill();
}

export function paint(ctx: CanvasRenderingContext2D, s: Scene, p: Paint): Hit[] {
  const { width, height, view: v } = p;
  const hits: Hit[] = [];
  ctx.clearRect(0, 0, width, height);
  ctx.fillStyle = C.panel;
  ctx.fillRect(0, 0, width, height);
  for (const r of p.rows) {
    if (r.kind === "ruler") ruler(ctx, s, p, r);
    if (r.kind === "phases") phases(ctx, s, p, r, hits);
    if (r.kind === "sound") sound(ctx, s, p, r);
  }
  blocks(ctx, s, p, p.rows, hits);

  // în „clipul”, ce e în afara clipului se întunecă
  if (s.mode === "clip" && s.end > s.start) {
    const a = xOf(v, s.start), b = xOf(v, s.end);
    ctx.fillStyle = C.outside;
    if (a > 0) ctx.fillRect(0, RULER_TOP, a, height - RULER_TOP);
    if (b < width) ctx.fillRect(b, RULER_TOP, width - b, height - RULER_TOP);
  }

  // capul de redare
  if (p.playhead != null) {
    const x = Math.round(xOf(v, p.playhead));
    if (x >= -2 && x <= width + 2) {
      ctx.fillStyle = C.ink;
      ctx.fillRect(x - 1, 0, 2, height);
      ctx.beginPath();
      ctx.moveTo(x - 6, 0); ctx.lineTo(x + 6, 0); ctx.lineTo(x, 8); ctx.closePath();
      ctx.fill();
    }
  }
  return hits;
}

const RULER_TOP = 0;
