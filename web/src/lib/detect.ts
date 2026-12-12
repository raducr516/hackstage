// Detectare (B10): calcule pure peste stare, folosite de pagină și de teste.
// Semnalele se aleg după numele din contract (0.5.0-0.10.0); ce lipsește se spune, nu se inventează.
import type { Angle, JournalKind, JournalLine, Moment, SignalSeries, Signals, Source } from "@/lib/contract";
import { duration, num } from "@/lib/format";

export interface Pt { t: number; v: number }

export type RowKey = "potential" | "hall" | "motion" | "light" | "music" | "people";

export interface SignalRow {
  key: RowKey;
  label: string;
  /** de unde vine: numele seriei și sursa (sau „jurnal”) */
  origin: string;
  unit: string;
  points: Pt[];
  /** puncte rare (din jurnal), nu linie */
  dots: boolean;
  /** motivul pentru care rândul nu are date; null = are */
  missing: string | null;
  note: string | null;
  digits: number;
  /** cea mai mică variație din fereastră care face dintr-un maxim un vârf (sub ea semnalul e plat) */
  minSpread: number;
  /** scara fixă de jos (0 pentru semnalele 0–1), ca un semnal aproape nul să nu pară plin de vârfuri */
  floor: number | null;
}

/** Variația minimă pe unitate: sub ea, un „vârf” e doar zgomot. */
const MIN_SPREAD: Record<string, number> = { "0–1": 0.05, dB: 1.5, dBFS: 1.5, LUFS: 1.5, "× obișnuit": 0.25, abateri: 0.5, oameni: 1 };
function finish(row: Omit<SignalRow, "minSpread" | "floor">): SignalRow {
  return { ...row, minSpread: MIN_SPREAD[row.unit] ?? 0, floor: row.unit === "0–1" ? 0 : null };
}

interface GroupDef {
  key: RowKey; label: string; names: string[]; missing: string; digits: Record<string, number>;
}

/** Ordinea fixă a rândurilor: curba, apoi cele cinci semnale din fișa B10. */
export const GROUPS: GroupDef[] = [
  { key: "potential", label: "Curba de potențial", names: ["potential"], missing: "Motorul nu a trimis încă curba de potențial.", digits: { potential: 2 } },
  { key: "hall", label: "Zgomotul sălii", names: ["crowd", "cheer", "crowd_dev"], missing: "Niciun semnal al sălii în seara asta.", digits: { crowd: 2, cheer: 2, crowd_dev: 1 } },
  { key: "motion", label: "Mișcarea", names: ["motion"], missing: "Nicio cameră nu trimite încă mișcarea.", digits: { motion: 2 } },
  { key: "light", label: "Lumina", names: ["light", "flash", "warm"], missing: "Nicio cameră nu trimite încă lumina.", digits: { light: 2, flash: 2, warm: 2 } },
  { key: "music", label: "Energia muzicii", names: ["loudness", "level_1s", "level", "rise_db"], missing: "Sunetul serii nu a trimis încă nivelul.", digits: { loudness: 1, level_1s: 1, level: 1, rise_db: 1 } },
  { key: "people", label: "Oamenii de pe scenă", names: ["people", "stage_people"], missing: "Motorul nu numără încă oamenii de pe scenă.", digits: { people: 0, stage_people: 0 } },
];

const UNIT_RO: Record<string, string> = {
  "0..1": "0–1", "x mediana secvenței": "× obișnuit", abateri: "abateri", LUFS: "LUFS", dBFS: "dBFS", dB: "dB",
};

/** Unghiurile care arată scena (nu publicul, aerianul, transmisia montată sau necunoscutul). */
const STAGE_ANGLES = new Set<Angle>(["wide", "medium", "closeup"]);
export const isStageAngle = (a: Angle | null | undefined) => !!a && STAGE_ANGLES.has(a);
const sourceAngle = (sources: Source[], id?: string | null): Angle | null => {
  const s = sources.find((x) => x.id === id);
  return s ? s.angle : null;
};

const finite = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

/** Punctele unei serii în [a, b] (valorile lipsă se sar). */
export function seriesPoints(s: SignalSeries, a: number, b: number): Pt[] {
  if (!(s.dt > 0) || !s.values.length) return [];
  const i0 = Math.max(0, Math.ceil((a - s.t0) / s.dt - 1e-9));
  const i1 = Math.min(s.values.length - 1, Math.floor((b - s.t0) / s.dt + 1e-9));
  const out: Pt[] = [];
  for (let i = i0; i <= i1; i++) {
    const v = s.values[i];
    if (finite(v)) out.push({ t: s.t0 + i * s.dt, v });
  }
  return out;
}

const hasData = (s: SignalSeries) => s.values.some(finite);

/** Înfășurătoarea mai multor surse: pe fiecare pas, cea mai mare valoare (vârful din oricare cameră). */
function envelope(list: SignalSeries[], a: number, b: number): Pt[] {
  const dt = Math.min(...list.map((s) => s.dt));
  const buckets = new Map<number, Pt>();
  for (const s of list) {
    for (const p of seriesPoints(s, a, b)) {
      const k = Math.round(p.t / dt);
      const cur = buckets.get(k);
      if (!cur || p.v > cur.v) buckets.set(k, { t: k * dt, v: p.v });
    }
  }
  return [...buckets.values()].sort((x, y) => x.t - y.t);
}

/** Rândurile de semnale pentru fereastra [a, b]. */
export function buildRows(
  signals: Signals, sources: Source[], journal: JournalLine[], moments: Moment[], a: number, b: number,
): SignalRow[] {
  const ref = sources.find((s) => s.sync_reference)?.id ?? null;
  const name = (id: string | null | undefined) => sources.find((s) => s.id === id)?.name ?? id ?? "";
  const hallUnmeasured = moments.length > 0 && moments.every((m) => m.hall_measured === false);
  return GROUPS.map((g): SignalRow => {
    for (const n of g.names) {
      const all = signals.series.filter((s) => s.name === n && hasData(s));
      if (!all.length) continue;
      const evening = all.find((s) => !s.source_id);
      // sunetul serii stă pe sursa de referință; imaginea are câte o serie pe cameră, deci vârful din oricare
      const onRef = g.key === "hall" || g.key === "music" ? all.find((s) => s.source_id === ref) : undefined;
      let points: Pt[]; let origin: string; let unit: string;
      if (evening) { points = seriesPoints(evening, a, b); origin = n; unit = evening.unit; }
      else if (onRef || all.length === 1) {
        const s = onRef ?? all[0];
        points = seriesPoints(s, a, b); origin = `${n} · ${name(s.source_id)}`; unit = s.unit;
      } else { points = envelope(all, a, b); origin = `${n} · cel mai mare din ${all.length} camere`; unit = all[0].unit; }
      const note = g.key === "hall" && hallUnmeasured ? "Seara nu are public măsurabil: sala nu intră în scor." : null;
      return finish({
        key: g.key, label: g.label, origin, unit: UNIT_RO[unit] ?? unit, points, dots: false,
        missing: points.length ? null : "Fără valori în fereastra asta.", note, digits: g.digits[n] ?? 2,
      });
    }
    if (g.key === "people") {
      // contractul nu are încă o serie. Liniile de scenă din jurnal pot purta values.people, dar doar
      // un cadru pe scenă (larg, mediu, prim-plan) numără oamenii de pe scenă; publicul, aerianul,
      // transmisia montată sau un unghi necunoscut nu.
      const counted = journal.filter((j) => finite(j.values?.people));
      const onStage = counted.filter((j) => j.kind === "scene" && isStageAngle(j.angle ?? sourceAngle(sources, j.source_id)));
      if (onStage.length) {
        const points = onStage.filter((j) => j.t >= a && j.t <= b).map((j) => ({ t: j.t, v: j.values.people }))
          .sort((x, y) => x.t - y.t);
        return finish({
          key: g.key, label: g.label, origin: "din jurnal (cadre pe scenă)", unit: "oameni", points, dots: true,
          missing: points.length ? null : "Nicio linie cu oameni pe scenă în fereastra asta.",
          note: "Puncte rare: doar liniile de scenă cu cadru pe scenă (fără public).", digits: 0,
        });
      }
      if (counted.length) {
        return finish({
          key: g.key, label: g.label, origin: "", unit: "", points: [], dots: false, note: null, digits: 0,
          missing: "Jurnalul numără oameni doar în cadre de public sau fără unghi de scenă.",
        });
      }
    }
    return finish({ key: g.key, label: g.label, origin: "", unit: "", points: [], dots: false, missing: g.missing, note: null, digits: 2 });
  });
}

export function formatValue(row: Pick<SignalRow, "digits" | "unit">, v: number): string {
  const unit = row.unit && row.unit !== "0–1" ? ` ${row.unit}` : "";
  return `${num(v, row.digits)}${unit}`;
}

/** Valoarea cea mai apropiată de t (cel mult `maxGap` secunde distanță). */
export function valueAt(points: Pt[], t: number, maxGap = 2.5): Pt | null {
  let lo = 0; let hi = points.length - 1;
  if (hi < 0) return null;
  while (lo < hi) { const mid = (lo + hi) >> 1; if (points[mid].t < t) lo = mid + 1; else hi = mid; }
  const cands = [points[lo], points[lo - 1]].filter(Boolean) as Pt[];
  const best = cands.sort((x, y) => Math.abs(x.t - t) - Math.abs(y.t - t))[0];
  return best && Math.abs(best.t - t) <= maxGap ? best : null;
}

export interface RowPeak { t: number; v: number; rank: number }

/** Vârful rândului în [a, b]: cel mai mare punct și locul lui între toate punctele ferestrei.
 *  E „vizibil” când stă în cele mai înalte 20 % din fereastră și rândul nu e plat. */
export function peakIn(points: Pt[], a: number, b: number, minSpread = 0): RowPeak | null {
  const inside = points.filter((p) => p.t >= a && p.t <= b);
  if (!inside.length || points.length < 3) return null;
  const top = inside.reduce((m, p) => (p.v > m.v ? p : m));
  const lo = Math.min(...points.map((p) => p.v));
  const hi = Math.max(...points.map((p) => p.v));
  if (hi - lo < Math.max(1e-9, minSpread)) return null;
  // doar valorile strict mai mici: pe o porțiune plată, „maximul” egal cu restul nu e vârf
  const rank = points.filter((p) => p.v < top.v).length / points.length;
  return { ...top, rank };
}

export const isVisiblePeak = (p: RowPeak | null) => !!p && p.rank >= 0.8;

/** Cel mai înalt punct al rândului în jurul lui t (clic pe grafic). */
export function localMax(points: Pt[], t: number, radius: number): Pt | null {
  let best: Pt | null = null;
  for (const p of points) if (Math.abs(p.t - t) <= radius && (!best || p.v > best.v)) best = p;
  return best;
}

const EXPLAIN_KINDS: Partial<Record<JournalKind, number>> = { sound: 0, music: 0, marker: 0.5, scene: 1, speech: 1.5 };

export interface Explanation { main: JournalLine | null; around: JournalLine[] }

/** Linia de jurnal de lângă un vârf: cea aleasă de om (seq), altfel cea mai apropiată în timp despre ce
 *  s-a auzit sau văzut, între 8 s înainte și 4 s după (sunetul și muzica întâi); plus liniile din jur.
 *  E o apropiere în timp, nu o cauză dovedită. */
export function explainPeak(journal: JournalLine[], t: number, chosenSeq?: number | null): Explanation {
  let main: JournalLine | null = chosenSeq != null ? journal.find((j) => j.seq === chosenSeq) ?? null : null;
  let best = main ? -Infinity : Infinity;
  for (const j of main ? [] : journal) {
    const pen = EXPLAIN_KINDS[j.kind];
    if (pen === undefined || j.t < t - 8 || j.t > t + 4) continue;
    const cost = Math.abs(j.t - t) + pen;
    if (cost < best) { best = cost; main = j; }
  }
  const around = journal.filter((j) => j !== main && j.t >= t - 15 && j.t <= t + 10)
    .sort((x, y) => x.t - y.t || x.seq - y.seq).slice(0, 6);
  return { main, around };
}

/** Text fără diacritice și cu litere mici, pentru căutare. */
export function fold(s: string): string {
  return s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
}

export const JOURNAL_KIND_LABEL: Record<JournalKind, string> = {
  sound: "sunet", music: "muzică", scene: "scenă", speech: "vorbă", marker: "marcaj", system: "sistem",
};

/** Liniile de jurnal care conțin toate cuvintele căutate (în text, tip, sursă sau oră), cele mai noi sus. */
export function searchJournal(
  journal: JournalLine[], query: string, kind: JournalKind | "all", sourceName: (id?: string | null) => string,
): JournalLine[] {
  const words = fold(query).split(/\s+/).filter(Boolean);
  return journal
    .filter((j) => kind === "all" || j.kind === kind)
    .filter((j) => {
      if (!words.length) return true;
      const hay = fold(`${j.text} ${JOURNAL_KIND_LABEL[j.kind]} ${sourceName(j.source_id)} ${duration(j.t)}`);
      return words.every((w) => hay.includes(w));
    })
    .sort((x, y) => y.t - x.t || y.seq - x.seq);
}

/** Fereastra arătată: în live ultimele `span` secunde; altfel centrată pe vârful ales. */
/** Faza (nelăsată) a cărei fereastră conține t; la suprapunere, cea cu vârful cel mai aproape. */
export function momentAt(moments: Moment[], t: number): Moment | null {
  const inside = moments.filter((m) => t >= m.start_t && t <= m.end_t);
  return inside.sort((x, y) => Math.abs(x.peak_t - t) - Math.abs(y.peak_t - t))[0] ?? null;
}

export function viewWindow(nowT: number, span: number, center: number | null): [number, number] {
  if (center == null) {
    const end = Math.max(span, nowT);
    return [end - span, end];
  }
  const a = Math.max(0, center - span / 2);
  return [a, a + span];
}
