// Pagina Cifre (B12): calcule pure, fără React, ca să se poată verifica ușor.
// Ce vine din contract se arată ca atare; ce se calculează aici spune din ce și pe câte valori.
// Harta „cele mai reluate momente” are formatul `grefier-replayed/1` (docs/date.md); nu vine prin API.
import type { Clip, Moment, State } from "@/lib/contract";

export interface ReplayedInterval { start_s: number; end_s: number; intensity: number }
export interface Replayed {
  format: "grefier-replayed/1";
  video: string; duration_s: number; url: string; accessed: string; note: string;
  intervals: ReplayedInterval[];
}

export type ParseResult = { ok: true; data: Replayed } | { ok: false; error: string };

const isNum = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);
const str = (x: unknown) => (typeof x === "string" ? x : "");

/** Citește și verifică un fișier `grefier-replayed/1`. Mesajele de eroare sunt în română. */
export function parseReplayed(text: string): ParseResult {
  let raw: unknown;
  try { raw = JSON.parse(text); } catch { return { ok: false, error: "Fișierul nu e JSON valid." }; }
  if (!raw || typeof raw !== "object") return { ok: false, error: "Fișierul nu conține un obiect JSON." };
  const o = raw as Record<string, unknown>;
  if (o.format !== "grefier-replayed/1")
    return { ok: false, error: `Formatul trebuie să fie „grefier-replayed/1”, nu „${String(o.format ?? "lipsă")}”.` };
  if (!isNum(o.duration_s) || o.duration_s <= 0) return { ok: false, error: "Lipsește „duration_s” (secunde, peste 0)." };
  if (!Array.isArray(o.intervals) || o.intervals.length === 0) return { ok: false, error: "„intervals” lipsește sau e gol." };
  const intervals: ReplayedInterval[] = [];
  for (const [i, it] of o.intervals.entries()) {
    const r = (it ?? {}) as Record<string, unknown>;
    if (!isNum(r.start_s) || !isNum(r.end_s) || !isNum(r.intensity))
      return { ok: false, error: `Intervalul ${i + 1}: „start_s”, „end_s” și „intensity” trebuie să fie numere.` };
    if (r.start_s < 0 || r.end_s <= r.start_s || r.end_s > o.duration_s + 0.001)
      return { ok: false, error: `Intervalul ${i + 1}: capetele nu sunt în 0..duration_s sau sfârșitul nu e după început.` };
    if (r.intensity < 0 || r.intensity > 1)
      return { ok: false, error: `Intervalul ${i + 1}: „intensity” trebuie să fie între 0 și 1.` };
    const prev = intervals[intervals.length - 1];
    if (prev && r.start_s < prev.end_s - 0.001)
      return { ok: false, error: `Intervalul ${i + 1}: intervalele trebuie să fie în ordine, fără suprapuneri.` };
    intervals.push({ start_s: r.start_s, end_s: r.end_s, intensity: r.intensity });
  }
  return {
    ok: true,
    data: {
      format: "grefier-replayed/1", video: str(o.video), duration_s: o.duration_s, url: str(o.url),
      accessed: str(o.accessed), note: str(o.note), intervals,
    },
  };
}

/** Fișierul de exemplu din repo se declară singur inventat (nota sau adresa). */
export function isExampleReplayed(r: Replayed): boolean {
  return /exemplu|inventat/i.test(r.note) || /EXEMPLU/.test(r.url);
}

/** Primele n vârfuri ale hărții: intensitatea cea mai mare; la egalitate, cel mai devreme. */
export function topPeaks(intervals: ReplayedInterval[], n = 3): ReplayedInterval[] {
  return [...intervals].sort((a, b) => b.intensity - a.intensity || a.start_s - b.start_s).slice(0, n);
}

export interface PeakHit { rank: number; peak: ReplayedInterval; start_t: number; end_t: number; moments: Moment[] }

/**
 * Comparația cu publicul (plan, A13 pasul 8): câte dintre primele trei vârfuri cad într-o fază găsită de aplicație.
 * „Cade într-o fază” = intervalul vârfului, mutat pe ceasul serii cu `offsetS`, se intersectează cu
 * [start_t, end_t] al unei faze (orice stare). Timpii hărții sunt de la începutul filmării.
 */
export function peakHits(r: Replayed, moments: Moment[], offsetS: number, n = 3): PeakHit[] {
  return topPeaks(r.intervals, n).map((peak, i) => {
    const start_t = peak.start_s + offsetS;
    const end_t = peak.end_s + offsetS;
    return { rank: i + 1, peak, start_t, end_t, moments: moments.filter((m) => m.start_t < end_t && m.end_t > start_t) };
  });
}

/** Percentila prin rangul cel mai apropiat (valoare existentă, nu interpolată). */
export function percentile(values: number[], p: number): number | null {
  const v = values.filter(Number.isFinite).sort((a, b) => a - b);
  if (!v.length) return null;
  const rank = Math.max(1, Math.ceil((p / 100) * v.length));
  return v[rank - 1];
}

export function mean(values: number[]): number | null {
  const v = values.filter(Number.isFinite);
  return v.length ? v.reduce((s, x) => s + x, 0) / v.length : null;
}

/** Valorile unui timp din `timings_s`, doar la clipurile care îl au. */
export function timings(clips: Clip[], key: string): number[] {
  return clips.map((c) => c.timings_s?.[key]).filter((x): x is number => isNum(x));
}

export interface Derived {
  /** clipuri ale fazelor (cu moment_id) pe ora ceasului serii; null sub un minut de seară */
  clipsPerHour: number | null; momentClips: number; eveningS: number;
  latencyP90: number | null; latencyN: number;
  workMean: number | null; workN: number;
}

/** Cifre calculate aici din contract (nu de A13): fiecare spune pe câte valori stă. */
export function derive(state: State): Derived {
  const momentClips = state.clips.filter((c) => c.moment_id).length;
  const eveningS = state.clock.now_t;
  const lat = timings(state.clips, "latency");
  const work = timings(state.clips, "total");
  return {
    clipsPerHour: eveningS >= 60 ? momentClips / (eveningS / 3600) : null, momentClips, eveningS,
    latencyP90: percentile(lat, 90), latencyN: lat.length,
    workMean: mean(work), workN: work.length,
  };
}

/** Ce cere planul de la A13 și nu are încă un câmp în contract (CONTRACT.md §4, „Figures”). */
export const A13_MISSING: { label: string; why: string }[] = [
  { label: "Secunde de captură pierdute", why: "nu există câmp în Figures; nu se poate calcula corect din segmente în interfață" },
  { label: "Clipuri pe oră din prima trecere a probei lungi", why: "A13 nu a predat cifra; aici se arată doar calculul pe seara curentă" },
  { label: "Percentila 90 a latenței, măsurată de A13", why: "Figures are doar mediana; aici se calculează din timings_s.latency" },
  { label: "Timpul mediu de lucru pe clip, primele vs. ultimele 10 minute", why: "nu există câmp; aici e doar media din timings_s.total" },
  { label: "Costul Redactorului pe oră, pe proba lungă", why: "Cost are doar „ultima oră” și totalul" },
  { label: "docs/cifre.md", why: "nu există încă în repo" },
];
