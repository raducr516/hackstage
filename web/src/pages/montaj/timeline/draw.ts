// Desenul cronologiei pe canvas. Pur față de DOM: primește contextul, scena, vederea, și
// întoarce ce a desenat (dreptunghiurile), pentru clic, hover și teste.
import { duration, num, wallClock } from "@/lib/format";
import { barAt, momentTitle } from "@/lib/derive";
import type { MomentStatus } from "@/lib/contract";
import {
  ANGLE_COLOR, downbeats, RULER_H, tickStep, xOf, type Block, type Row, type Scene, type View,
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
  status?: MomentStatus;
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
  panel: "#161719",
  lane: "#1d1f22",
  laneAlt: "#191b1e",
  rule: "#313337",
  ink: "#f0efec",
  soft: "#c9c7c2",
  muted: "#b0aea8",
  accent: "#f2d24b",
  marker: "#f6b463",
  sep: "#0b0b0c",
  sound: "#8d8b86",
  outside: "rgba(11,11,12,0.62)",
};
const FONT = '600 12px "Archivo Variable", Arial, sans-serif';
const FONT_BOLD = '700 12px "Archivo Variable", Arial, sans-serif';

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
  if (w <= 0 || h <= 0) return;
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

function rulerLabel(s: Scene, t: number, step: number): string {
  const base = s.mode === "clip" ? duration(t - s.start) : wallClock(s.startedAt, Math.floor(t));
  if (step >= 1) return s.mode === "clip" ? duration(t - s.start) : wallClock(s.startedAt, t);
  const rel = s.mode === "clip" ? Math.max(0, t - s.start) : Math.max(0, t);
  const tenths = Math.round((rel - Math.floor(rel)) * 10) % 10;
  return `${base},${tenths}`;
}

export interface RulerBar { t: number; bar: number; label: string | null }

/** Tempoul efectiv al cronologiei: când există un montaj activ cu `tempo_bpm == null`, nu cădem pe tempoul sursei. */
function effectiveTempo(s: Scene): number | null {
  if (s.edit) return s.edit.tempo_bpm ?? null;
  return s.beats?.tempo_bpm ?? null;
}

/** Măsurile riglei în modul „clipul”, folosind exact barAt (aceeași funcție ca în „De ce așa”). */
export function clipRulerBars(s: Scene, v: View, width: number): RulerBar[] {
  const tempo = effectiveTempo(s);
  if (s.mode !== "clip" || !tempo) return [];
  const t0 = v.t0, t1 = v.t0 + width / v.pps;
  const bars = downbeats(s.beats, t0, t1);
  if (!bars.length) return [];
  const barPx = (240 / tempo) * v.pps;
  const firstBar = barAt(s.beats ?? undefined, s.start, tempo);
  const every = Math.max(1, Math.ceil(44 / Math.max(1, barPx)));
  const out: RulerBar[] = [];
  for (const t of bars) {
    const n = barAt(s.beats ?? undefined, t, tempo);
    if (n == null) continue;
    const show = firstBar == null
      ? (n - 1) % every === 0
      : (Math.abs(n - firstBar) % every === 0 && !(barPx < 84 && n === firstBar + 1));
    out.push({ t, bar: n, label: show ? (n === firstBar ? `măsura ${n}` : String(n)) : null });
  }
  return out;
}

function ruler(ctx: CanvasRenderingContext2D, s: Scene, p: Paint, row: Row) {
  const { view: v, width } = p;
  const t0 = v.t0, t1 = v.t0 + width / v.pps;
  ctx.fillStyle = C.panel;
  ctx.fillRect(0, row.y, width, row.h);
  ctx.font = FONT;
  ctx.textBaseline = "top";

  // porțiunile fără ritm, hașurate doar în interiorul viewport-ului [0, width]
  for (const nr of s.beats?.no_rhythm ?? []) {
    if (nr.end_t < t0 || nr.start_t > t1) continue;
    const a = Math.max(0, xOf(v, nr.start_t));
    const b = Math.min(width, xOf(v, nr.end_t));
    if (b > a) hatch(ctx, a, row.y, b - a, row.h, "rgba(176,174,168,0.22)");
  }

  const tempo = effectiveTempo(s);
  const bars = tempo ? downbeats(s.beats, t0, t1) : [];
  const barPx = tempo ? (240 / tempo) * v.pps : 0;

  if (s.mode === "clip" && bars.length && tempo) {
    for (const b of clipRulerBars(s, v, width)) {
      const x = xOf(v, b.t);
      ctx.fillStyle = C.rule;
      ctx.fillRect(Math.round(x), row.y + row.h - 9, 1, 9);
      if (b.label) {
        ctx.fillStyle = b.t >= s.start - 0.05 && b.t <= s.end + 0.05 ? C.ink : C.muted;
        ctx.fillText(b.label, x + 4, row.y + 4);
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
      ctx.fillRect(Math.round(x), row.y + row.h - 11, 1, 11);
      ctx.fillStyle = C.soft;
      const label = rulerLabel(s, t, step);
      if (t >= 0 && x + 64 <= width) ctx.fillText(label, x + 4, row.y + 4);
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
    const isPending = m.status === "pending" || m.status === "detected";
    const isMuted = m.status === "expired" || m.status === "dropped";

    if (isPending) {
      // fază în așteptare / detectată: discretă, contur punctat fin, fără să concureze cu ready/edited
      ctx.fillStyle = sel ? "rgba(242,210,75,0.10)" : hov ? "rgba(255,255,255,0.07)" : "rgba(255,255,255,0.03)";
      ctx.fillRect(a, row.y + 1, b - a, row.h - 2);
      ctx.save();
      ctx.setLineDash([4, 4]);
      ctx.strokeStyle = sel ? C.accent : "rgba(240,239,236,0.50)";
      ctx.lineWidth = sel ? 2 : 1.5;
      ctx.strokeRect(a + 0.5, row.y + 1.5, Math.max(1, b - a - 1), row.h - 3);
      ctx.restore();
    } else if (isMuted) {
      // expirată / lăsată: estompată
      ctx.fillStyle = sel ? "rgba(242,210,75,0.08)" : "rgba(255,255,255,0.02)";
      ctx.fillRect(a, row.y + 1, b - a, row.h - 2);
      ctx.strokeStyle = sel ? C.accent : "rgba(176,174,168,0.20)";
      ctx.lineWidth = sel ? 1.5 : 1;
      ctx.strokeRect(a + 0.5, row.y + 1.5, Math.max(1, b - a - 1), row.h - 3);
    } else {
      // gata / montată: bloc vizibil cu accent cald
      ctx.fillStyle = sel ? "rgba(242,210,75,0.22)" : hov ? "rgba(242,210,75,0.16)" : "rgba(242,210,75,0.11)";
      ctx.fillRect(a, row.y + 1, b - a, row.h - 2);
      ctx.strokeStyle = sel ? C.accent : "rgba(242,210,75,0.55)";
      ctx.lineWidth = sel ? 2 : 1.5;
      ctx.strokeRect(a + 0.5, row.y + 1.5, Math.max(1, b - a - 1), row.h - 3);
    }

    // vârful fazei
    const xp = xOf(v, m.peak_t);
    ctx.setLineDash(isPending ? [2, 4] : [3, 3]);
    ctx.strokeStyle = sel
      ? C.accent
      : isPending ? "rgba(176,174,168,0.38)" : isMuted ? "rgba(176,174,168,0.22)" : "rgba(242,210,75,0.75)";
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(Math.round(xp) + 0.5, row.y + 2); ctx.lineTo(Math.round(xp) + 0.5, row.y + row.h - 2); ctx.stroke();
    ctx.setLineDash([]);
    hits.push({ kind: "phase", id: m.id, status: m.status, t0: m.start_t, t1: m.end_t, x0: a, x1: b, y0: row.y, y1: row.y + row.h });
  }

  // curba de potențial viral (0..1), peste faze (întreruptă pe goluri NaN)
  const pot = s.potential;
  if (pot && pot.values.length) {
    const top = row.y + 4, h = row.h - 8;
    const i0 = Math.max(0, Math.floor((v.t0 - pot.t0) / pot.dt) - 1);
    const i1 = Math.min(pot.values.length - 1, Math.ceil((v.t0 + width / v.pps - pot.t0) / pot.dt) + 1);
    if (i1 >= i0) {
      const step = Math.max(1, Math.floor((i1 - i0) / (width / 2)));
      let segStartX: number | null = null;
      let segLastX = 0;
      const flush = () => {
        if (segStartX == null) return;
        ctx.strokeStyle = C.accent;
        ctx.lineWidth = 2;
        ctx.lineJoin = "round";
        ctx.stroke();
        ctx.lineTo(segLastX, row.y + row.h);
        ctx.lineTo(segStartX, row.y + row.h);
        ctx.closePath();
        ctx.fillStyle = "rgba(242,210,75,0.08)";
        ctx.fill();
        segStartX = null;
      };
      for (let i = i0; i <= i1; i += step) {
        const val = pot.values[i];
        if (!Number.isFinite(val)) { flush(); continue; }
        const x = xOf(v, pot.t0 + i * pot.dt);
        const y = top + h * (1 - Math.max(0, Math.min(1, val)));
        if (segStartX == null) { ctx.beginPath(); ctx.moveTo(x, y); segStartX = x; }
        else ctx.lineTo(x, y);
        segLastX = x;
      }
      flush();
    }
  }

  // apăsările „Asta!” de pe telefon: linie punctată coral, desenată ÎNAINTE de etichetele fazelor
  ctx.font = FONT_BOLD;
  ctx.textBaseline = "middle";
  for (const j of s.markers) {
    const x = xOf(v, j.t);
    if (x < -44 || x > width + 4) continue;
    const rx = Math.round(x) + 0.5;
    ctx.save();
    ctx.strokeStyle = C.marker;
    ctx.lineWidth = 2;
    ctx.setLineDash([4, 3]);
    ctx.beginPath();
    ctx.moveTo(rx, row.y + 22);
    ctx.lineTo(rx, row.y + row.h);
    ctx.stroke();
    ctx.restore();
    const label = "Asta!";
    const w = ctx.measureText(label).width + 10;
    const bx = Math.round(x) + 3, by = row.y + row.h - 20;
    ctx.fillStyle = C.marker;
    ctx.fillRect(bx, by, w, 18);
    ctx.fillStyle = "#0b0b0c";
    ctx.fillText(label, bx + 5, by + 9.5);
    hits.push({ kind: "marker", id: j.id, t0: j.t, t1: j.t, x0: x - 3, x1: bx + w, y0: by, y1: by + 18 });
  }

  // titlurile fazelor, deasupra curbei și a marcajelor, pe un fond ca să rămână lizibile
  for (const m of s.moments) {
    const a = Math.max(0, xOf(v, m.start_t)), b = Math.min(width, xOf(v, m.end_t));
    const isPending = m.status === "pending" || m.status === "detected";
    const isMuted = m.status === "expired" || m.status === "dropped";
    const baseText = `${momentTitle(m)} · ${Math.round(m.score_total)}`;
    const fullText = isPending ? `${baseText} · în așteptare` : baseText;
    const text = isPending
      ? (ctx.measureText(fullText).width <= b - a - 12 ? fullText : fit(ctx, `◌ ${baseText}`, b - a - 12))
      : fit(ctx, baseText, b - a - 12);
    if (!text) continue;
    const w = ctx.measureText(text).width;
    ctx.fillStyle = isPending ? "rgba(26,26,28,0.76)" : isMuted ? "rgba(26,26,28,0.68)" : "rgba(26,26,28,0.88)";
    ctx.fillRect(a + 3, row.y + 3, w + 8, 19);
    ctx.fillStyle = m.id === p.selectedMomentId ? C.accent : isPending ? C.soft : isMuted ? C.muted : C.ink;
    ctx.fillText(text, a + 7, row.y + 13);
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
      const bx = x0 + 1.5;
      const w = Math.max(1, x1 - x0 - 3); // 3 px gol între blocuri vecine
      ctx.globalAlpha = context ? 0.28 : 1;
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.roundRect(bx, y0, w, h, 3);
      ctx.fill();
      ctx.fillStyle = "rgba(0,0,0,.24)";
      ctx.fillRect(bx, y0 + 3, w, h - 3);
      ctx.globalAlpha = 1;
      if (!context) {
        // separator de 1 px pe marginea stângă, ca blocurile consecutive să se distingă clar
        ctx.fillStyle = C.sep;
        ctx.fillRect(Math.round(x0), y0, 1, h);
      }

      // miniatura secvenței, în stânga blocului, dacă încape și s-a încărcat
      const tw = Math.round((h - 4) * 16 / 9);
      if (!context && b.thumbnail && h >= 16 && w >= tw + 8) {
        const img = p.thumb(b.thumbnail);
        if (img) ctx.drawImage(img, bx + 2, y0 + 2, tw, h - 4);
      }
      if (b.borrowed) {
        const hx0 = Math.max(0, bx);
        const hx1 = Math.min(width, bx + w);
        if (hx1 > hx0) hatch(ctx, hx0, y0, hx1 - hx0, h, "rgba(17,17,19,0.55)");
      }
      if (b.open) {
        // secvența curentă încă crește: margine dreaptă deschisă, punctată
        ctx.setLineDash([2, 3]);
        ctx.strokeStyle = C.ink;
        ctx.beginPath(); ctx.moveTo(bx + w + 0.5, y0); ctx.lineTo(bx + w + 0.5, y0 + h); ctx.stroke();
        ctx.setLineDash([]);
      }
      if (p.hoverId === b.id || p.selectedCutId === b.id) {
        ctx.strokeStyle = p.selectedCutId === b.id ? C.accent : C.ink;
        ctx.lineWidth = 2;
        ctx.strokeRect(bx + 0.5, y0 + 1, Math.max(1, w - 1), h - 2);
      }
      if (b.kind === "cut" && h >= 16) {
        ctx.font = FONT_BOLD;
        const hasTempo = s.edit ? s.edit.tempo_bpm != null : false;
        const label = hasTempo
          ? (b.beats ? `${num(b.beats, b.beats % 1 ? 1 : 0)} b` : "")
          : (s.edit ? `${num(b.t1 - b.t0, 1)} s` : "");
        const text = label ? fit(ctx, label, w - 10) : "";
        if (text) { ctx.fillStyle = "#0b0b0c"; ctx.fillText(text, bx + 5, y0 + h / 2 + 0.5); }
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
  // anvelopa tăriei: LUFS (−40..−5) sau dBFS (−60..0 pentru level_1s / level din live 0.6.0)
  const isDbfs = lo.unit === "dBFS" || lo.name === "level_1s" || lo.name === "level";
  const amp = (x: number) => {
    if (!Number.isFinite(x)) return 0;
    return isDbfs ? Math.max(0, Math.min(1, (x + 60) / 60)) : Math.max(0, Math.min(1, (x + 40) / 35));
  };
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
  ctx.save();
  ctx.clip();
  ctx.fillStyle = "#83a8a2";
  for (let x = 0; x < width; x += 3) ctx.fillRect(x, row.y, 2, row.h);
  ctx.restore();
  ctx.fillStyle = "rgba(111,153,148,0.25)";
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

  // în „clipul”, ce e în afara clipului se întunecă sub riglă, ca cifrele măsurilor să rămână lizibile
  if (s.mode === "clip" && s.end > s.start) {
    const rulerRow = p.rows.find((r) => r.kind === "ruler");
    const maskTop = rulerRow ? rulerRow.y + rulerRow.h : RULER_H;
    const a = xOf(v, s.start), b = xOf(v, s.end);
    ctx.fillStyle = C.outside;
    if (a > 0) ctx.fillRect(0, maskTop, a, height - maskTop);
    if (b < width) ctx.fillRect(b, maskTop, width - b, height - maskTop);
  }

  // capul de redare (albul solid rămâne exclusiv pentru capul de redare)
  if (p.playhead != null) {
    const x = Math.round(xOf(v, p.playhead));
    if (x >= -2 && x <= width + 2) {
      ctx.fillStyle = C.accent;
      ctx.fillRect(x - 1, 0, 2, height);
      ctx.beginPath();
      ctx.moveTo(x - 6, 0); ctx.lineTo(x + 6, 0); ctx.lineTo(x, 8); ctx.closePath();
      ctx.fill();
    }
  }
  return hits;
}
