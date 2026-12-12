// Pagina Cifre (B12): calcule pure, fără React, ca să se poată verifica ușor.
// Ce vine din contract se arată ca atare; ce se calculează aici spune din ce și pe câte valori.
// Harta „cele mai reluate momente” are formatul `greffier-replayed/1` (docs/date.md); nu vine prin API.
import type { Clip, Moment, State } from "@/lib/contract";

export interface ReplayedInterval { start_s: number; end_s: number; intensity: number }
export interface Replayed {
  format: "greffier-replayed/1";
  video: string; duration_s: number; url: string; accessed: string; note: string;
  intervals: ReplayedInterval[];
}

export type ParseResult = { ok: true; data: Replayed } | { ok: false; error: string };

const isNum = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);
const str = (x: unknown) => (typeof x === "string" ? x : "");

/** Citește și verifică un fișier `greffier-replayed/1`. Mesajele de eroare sunt în română. */
export function parseReplayed(text: string): ParseResult {
  let raw: unknown;
  try { raw = JSON.parse(text); } catch { return { ok: false, error: "Fișierul nu e JSON valid." }; }
  if (!raw || typeof raw !== "object") return { ok: false, error: "Fișierul nu conține un obiect JSON." };
  const o = raw as Record<string, unknown>;
  if (o.format !== "greffier-replayed/1" && o.format !== "grefier-replayed/1")
    return { ok: false, error: `Formatul trebuie să fie „greffier-replayed/1”, nu „${String(o.format ?? "lipsă")}”.` };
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
      format: "greffier-replayed/1", video: str(o.video), duration_s: o.duration_s, url: str(o.url),
      accessed: str(o.accessed), note: str(o.note), intervals,
    },
  };
}

/** Fișierul de exemplu din repo se declară singur inventat (nota sau adresa). */
export function isExampleReplayed(r: Replayed): boolean {
  return /exemplu|inventat/i.test(r.note) || /EXEMPLU/.test(r.url);
}

/** Un vârf al hărții: un platou (intervale lipite cu aceeași intensitate), cu indicii intervalelor lui. */
export interface ReplayedPeak { start_s: number; end_s: number; intensity: number; first: number; last: number }

const EPS_T = 0.001;
const EPS_V = 1e-9;

/**
 * Vârfurile hărții, cel mult n, cele mai intense întâi (la egalitate, cel mai devreme).
 * - Intervalele lipite (sfârșitul unuia = începutul următorului) cu aceeași intensitate fac un singur platou.
 * - Un platou e vârf dacă are intensitatea peste 0 și e strict mai mare decât fiecare vecin al lui.
 * - Vecinii: platoul lipit dinainte și cel de după; un gol (între intervale, sau între marginea filmării și
 *   primul / ultimul interval) contează ca vecin cu intensitatea 0; marginea filmării atinsă de un interval nu e
 *   vecin. Un platou fără niciun vecin (harta toată plată) nu e vârf.
 */
export function replayedPeaks(intervals: ReplayedInterval[], n = 3, durationS = Number.NaN): ReplayedPeak[] {
  const runs: ReplayedPeak[] = [];
  intervals.forEach((iv, i) => {
    const prev = runs[runs.length - 1];
    if (prev && Math.abs(iv.start_s - prev.end_s) <= EPS_T && Math.abs(iv.intensity - prev.intensity) <= EPS_V) {
      prev.end_s = iv.end_s; prev.last = i;
    } else runs.push({ start_s: iv.start_s, end_s: iv.end_s, intensity: iv.intensity, first: i, last: i });
  });
  const peaks = runs.filter((r, k) => {
    if (r.intensity <= EPS_V) return false;
    const nb: number[] = [];
    if (k > 0) nb.push(Math.abs(r.start_s - runs[k - 1].end_s) <= EPS_T ? runs[k - 1].intensity : 0);
    else if (r.start_s > EPS_T) nb.push(0);
    if (k < runs.length - 1) nb.push(Math.abs(runs[k + 1].start_s - r.end_s) <= EPS_T ? runs[k + 1].intensity : 0);
    else if (Number.isFinite(durationS) && r.end_s < durationS - EPS_T) nb.push(0);
    return nb.length > 0 && nb.every((v) => r.intensity > v + EPS_V);
  });
  return peaks.sort((a, b) => b.intensity - a.intensity || a.start_s - b.start_s).slice(0, n);
}

/** Fazele care intră în comparație și în grafic: toate, în afară de cele lăsate de aplicație. */
export function comparableMoments(moments: Moment[]): Moment[] {
  return moments.filter((m) => m.status !== "dropped");
}

export interface PeakHit { rank: number; peak: ReplayedPeak; start_t: number; end_t: number; moments: Moment[] }

/**
 * Comparația cu publicul: câte dintre primele trei vârfuri cad într-o fază găsită de aplicație.
 * „Cade într-o fază” = intervalul vârfului, mutat pe ceasul serii cu `offsetS`, se intersectează cu
 * [start_t, end_t] al unei faze care nu e lăsată („dropped”). Timpii hărții sunt de la începutul filmării.
 */
export function peakHits(r: Replayed, moments: Moment[], offsetS: number, n = 3): PeakHit[] {
  const ms = comparableMoments(moments);
  return replayedPeaks(r.intervals, n, r.duration_s).map((peak, i) => {
    const start_t = peak.start_s + offsetS;
    const end_t = peak.end_s + offsetS;
    return { rank: i + 1, peak, start_t, end_t, moments: ms.filter((m) => m.start_t < end_t && m.end_t > start_t) };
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

/** Clipurile terminate: randate și trecute de verificare (orice stare în afară de „se randează”). */
export const FINISHED_CLIP: ReadonlySet<Clip["status"]> = new Set(["ready", "review", "approved", "rejected", "sent"]);

export interface Derived {
  /** clipuri terminate ale fazelor (cu moment_id) pe ora ceasului serii; null sub un minut de seară */
  clipsPerHour: number | null; momentClips: number; eveningS: number;
  latencyP90: number | null; latencyN: number;
  workMean: number | null; workN: number;
}

/** Cifre calculate aici din contract (nu de A13): fiecare spune pe câte valori stă. */
export function derive(state: State): Derived {
  const momentClips = state.clips.filter((c) => c.moment_id && FINISHED_CLIP.has(c.status)).length;
  const eveningS = state.clock.now_t;
  const lat = timings(state.clips, "latency");
  const work = timings(state.clips, "total");
  return {
    clipsPerHour: eveningS >= 60 ? momentClips / (eveningS / 3600) : null, momentClips, eveningS,
    latencyP90: percentile(lat, 90), latencyN: lat.length,
    workMean: mean(work), workN: work.length,
  };
}

/** Ce nu se măsoară încă (vine de la motor, cu proba lungă de o oră). Text pentru juriu, fără nume interne. */
export const NOT_MEASURED: { label: string; why: string }[] = [
  { label: "Secunde de înregistrare pierdute", why: "nu se măsoară încă" },
  { label: "Clipuri pe oră pe o probă de o oră", why: "proba lungă nu s-a făcut încă; mai sus e doar seara curentă" },
  { label: "Latența la percentila 90 pe proba lungă", why: "mai sus e calculată doar din clipurile serii curente" },
  { label: "Timpul de lucru pe clip, la început și la sfârșit", why: "ar arăta dacă laptopul încetinește; nu se măsoară încă" },
  { label: "Costul AI pe oră pe proba lungă", why: "acum se vede doar costul ultimei ore" },
  { label: "Raportul cu cifrele finale", why: "nu e scris încă" },
];
