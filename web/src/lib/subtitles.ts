import type { Clip, Edit, JournalLine, SubtitleCue } from "@/lib/contract";

export type StyleVariant = "label" | "ugc";

export interface EditableCue {
  id: string;
  start_s: number;
  end_s: number;
  text: string;
  added?: boolean;
}

/** Durata minimă a unei replici și durata propusă pentru o replică nouă (secunde). */
export const MIN_CUE_S = 0.5;
export const DEFAULT_CUE_S = 2.5;

/** Stilul efectiv al clipului, doar din `style_id`. Orice alt stil (ex. „plain” din motor) = null. */
export function styleVariantOf(styleId: string | null | undefined): StyleVariant | null {
  const s = (styleId ?? "").toLowerCase();
  if (s.includes("ugc")) return "ugc";
  if (s.includes("label")) return "label";
  return null;
}

export function styleDisplayName(variant: StyleVariant): string {
  return variant === "ugc" ? "UGC" : "Label";
}

export function styleLabel(variant: StyleVariant | null): string {
  return variant ? styleDisplayName(variant) : "de bază";
}

function round1(x: number): number {
  return Math.round(x * 10) / 10;
}

function floor1(x: number): number {
  return Math.floor(x * 10 + 1e-6) / 10;
}

function ceil1(x: number): number {
  return Math.ceil(x * 10 - 1e-6) / 10;
}

/** Capătul clipului rotunjit în jos la 0,1 s (o replică nu poate trece de el nici după rotunjire). */
export function clipLimit(durationS: number): number {
  return floor1(Math.max(MIN_CUE_S, Number.isFinite(durationS) ? durationS : 0));
}

/** Cea mai mare valoare permisă pentru începutul unei replici. */
export function maxCueStart(durationS: number): number {
  return Math.max(0, round1(clipLimit(durationS) - MIN_CUE_S));
}

/** Aduce o replică în clip: timpi la 0,1 s, început în [0, durată − minim], sfârșit în [început + minim, durată]. */
export function normalizeCue<T extends { start_s: number; end_s: number }>(cue: T, durationS: number): T {
  const lim = clipLimit(durationS);
  const rawStart = Number.isFinite(cue.start_s) ? cue.start_s : 0;
  const rawEnd = Number.isFinite(cue.end_s) ? cue.end_s : rawStart + DEFAULT_CUE_S;
  const start = Math.max(0, Math.min(maxCueStart(durationS), round1(rawStart)));
  const end = Math.max(round1(start + MIN_CUE_S), Math.min(lim, round1(rawEnd)));
  return { ...cue, start_s: start, end_s: Math.min(lim, end) };
}

export function sortCues<T extends { id: string; start_s: number }>(cues: T[]): T[] {
  return [...cues].sort((a, b) => a.start_s - b.start_s || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
}

/** Replicile clipului, doar din `clip.subtitles` (A10). Textele nu se inventează din jurnal. */
export function deriveClipSubtitles(clip: Clip | null): EditableCue[] {
  if (!clip || !Array.isArray(clip.subtitles)) return [];
  const dur = clip.duration_s || 0;
  return sortCues(
    clip.subtitles.map((c, idx) =>
      normalizeCue(
        {
          id: c.id && c.id.trim() ? c.id : `cue-${idx + 1}`,
          start_s: c.start_s,
          end_s: c.end_s,
          text: c.text ?? "",
        },
        dur,
      ),
    ),
  );
}

export interface SpeechInterval { start_s: number; end_s: number }

/** Intervalele cu vorbire din jurnal, strict în clip, unite când liniile sunt la cel mult 3 s una de alta.
 *  Rezultatul nu se suprapune (capătul final exclus) și nu are text: textul vine din transcriere sau de la om. */
export function speechIntervals(clip: Clip | null, edit: Edit | null, journal: JournalLine[]): SpeechInterval[] {
  if (!clip) return [];
  const dur = clip.duration_s || 0;
  const clipStart = edit?.clip_start_t ?? clip.start_t ?? null;
  const clipEnd = edit?.clip_end_t ?? clip.end_t ?? (clipStart != null ? clipStart + dur : null);
  if (clipStart == null || clipEnd == null || clipEnd <= clipStart) return [];
  const lim = clipLimit(dur);
  const times = journal
    .filter((j) => j.kind === "speech" && j.t >= clipStart && j.t < clipEnd)
    .map((j) => j.t - clipStart)
    .sort((a, b) => a - b);

  const out: SpeechInterval[] = [];
  let groupStart: number | null = null;
  let last = 0;
  const flush = () => {
    if (groupStart == null) return;
    const start = Math.min(maxCueStart(dur), floor1(groupStart));
    const end = Math.min(lim, ceil1(last + 3));
    if (end - start >= MIN_CUE_S - 1e-6) out.push({ start_s: start, end_s: end });
  };
  for (const t of times) {
    if (groupStart == null) {
      groupStart = t;
    } else if (t - last > 3) {
      flush();
      groupStart = t;
    }
    last = t;
  }
  flush();
  // după rotunjiri, intervalele rămân fără suprapunere
  for (let i = 1; i < out.length; i++) {
    if (out[i].start_s < out[i - 1].end_s) out[i - 1].end_s = out[i].start_s;
  }
  return out.filter((iv) => iv.end_s - iv.start_s >= MIN_CUE_S - 1e-6);
}

/** Replicile trimise la server: în clip, sortate, fără câmpurile interne. */
export function cuesForApi(cues: EditableCue[], durationS: number): SubtitleCue[] {
  return sortCues(cues.map((c) => normalizeCue(c, durationS))).map((c) => ({
    id: c.id,
    start_s: c.start_s,
    end_s: c.end_s,
    text: c.text.trim(),
  }));
}

export interface CueIssue { ids: string[]; text: string }

/** Probleme care opresc aplicarea: replici goale, prea scurte, în afara clipului sau suprapuse. */
export function cueIssues(cues: EditableCue[], durationS: number): CueIssue[] {
  const lim = clipLimit(durationS);
  const sorted = sortCues(cues);
  const issues: CueIssue[] = [];
  sorted.forEach((c, i) => {
    const n = i + 1;
    if (!c.text.trim()) issues.push({ ids: [c.id], text: `Replica ${n} e goală.` });
    if (c.start_s < -1e-6 || c.end_s > lim + 1e-6 || c.start_s > maxCueStart(durationS) + 1e-6) {
      issues.push({ ids: [c.id], text: `Replica ${n} iese din clip.` });
    } else if (c.end_s - c.start_s < MIN_CUE_S - 1e-6) {
      issues.push({ ids: [c.id], text: `Replica ${n} e mai scurtă de ${String(MIN_CUE_S).replace(".", ",")} s.` });
    }
    const prev = sorted[i - 1];
    if (prev && prev.end_s > c.start_s + 1e-6) {
      issues.push({ ids: [prev.id, c.id], text: `Replicile ${n - 1} și ${n} se suprapun.` });
    }
  });
  return issues;
}

/** Primul loc liber de cel puțin `MIN_CUE_S`, începând de la `from` (apoi de la începutul clipului). */
export function findFreeSlot(cues: EditableCue[], durationS: number, from = 0): SpeechInterval | null {
  const lim = clipLimit(durationS);
  const sorted = sortCues(cues);
  const gaps: SpeechInterval[] = [];
  let cursor = 0;
  for (const c of sorted) {
    if (c.start_s > cursor) gaps.push({ start_s: cursor, end_s: c.start_s });
    cursor = Math.max(cursor, c.end_s);
  }
  if (lim > cursor) gaps.push({ start_s: cursor, end_s: lim });

  const fit = (g: SpeechInterval, at: number): SpeechInterval | null => {
    const start = ceil1(Math.max(g.start_s, at));
    const end = Math.min(floor1(g.end_s), round1(start + DEFAULT_CUE_S));
    return end - start >= MIN_CUE_S - 1e-6 ? { start_s: start, end_s: end } : null;
  };
  const f = Math.max(0, Math.min(lim, from));
  for (const g of gaps) {
    if (g.end_s <= f) continue;
    const slot = fit(g, f);
    if (slot) return slot;
  }
  for (const g of gaps) {
    const slot = fit(g, g.start_s);
    if (slot) return slot;
  }
  return null;
}

export function sameCues(a: EditableCue[] | SubtitleCue[], b: EditableCue[] | SubtitleCue[]): boolean {
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) {
    if (
      Math.abs(a[i].start_s - b[i].start_s) > 0.05 ||
      Math.abs(a[i].end_s - b[i].end_s) > 0.05 ||
      a[i].text !== b[i].text
    ) {
      return false;
    }
  }
  return true;
}

/** Replica activă la timpul `t` (secunde în clip); capătul final e exclus. */
export function activeCueAt(cues: EditableCue[], t: number): EditableCue | null {
  for (const c of cues) {
    if (t >= c.start_s - 0.02 && t < c.end_s) return c;
  }
  return null;
}

/** Grupuri de 2-4 cuvinte (fără un cuvânt orfan la final). */
export function chunkWords(tokens: string[]): { start: number; words: string[] }[] {
  const chunks: { start: number; words: string[] }[] = [];
  let i = 0;
  while (i < tokens.length) {
    const remaining = tokens.length - i;
    const size = remaining === 4 ? 4 : remaining === 1 && chunks.length > 0 ? 0 : Math.min(3, remaining);
    if (size === 0) {
      chunks[chunks.length - 1].words.push(tokens[i]);
      i += 1;
    } else {
      chunks.push({ start: i, words: tokens.slice(i, i + size) });
      i += size;
    }
  }
  return chunks;
}

/** Grupul de cuvinte cel mai lung (după caractere) din toate replicile: cel mai greu de încadrat. */
export function longestChunk(cues: EditableCue[]): string[] {
  let best: string[] = [];
  let bestLen = 0;
  for (const c of cues) {
    for (const ch of chunkWords(c.text.trim().split(/\s+/).filter(Boolean))) {
      const len = ch.words.join(" ").length;
      if (len > bestLen) {
        best = ch.words;
        bestLen = len;
      }
    }
  }
  return best;
}

/** Grupul activ al replicii și indexul cuvântului curent. Timpii pe cuvânt nu există încă în contract,
 *  deci cuvântul curent e estimat prin împărțirea egală a replicii. */
export function subtitleWordWindow(
  cue: EditableCue,
  t: number,
): { words: string[]; activeIndex: number } {
  const tokens = cue.text.trim().split(/\s+/).filter(Boolean);
  if (tokens.length === 0) return { words: [], activeIndex: -1 };

  const span = Math.max(0.2, cue.end_s - cue.start_s);
  const progress = Math.max(0, Math.min(0.9999, (t - cue.start_s) / span));
  const wordIdx = Math.min(tokens.length - 1, Math.floor(progress * tokens.length));
  const chunks = chunkWords(tokens);

  for (const ch of chunks) {
    if (wordIdx >= ch.start && wordIdx < ch.start + ch.words.length) {
      return { words: ch.words, activeIndex: wordIdx - ch.start };
    }
  }
  const last = chunks[chunks.length - 1];
  return { words: last.words, activeIndex: last.words.length - 1 };
}
