import type { Clip, Edit, JournalLine, SubtitleCue } from "@/lib/contract";

export type StyleVariant = "label" | "ugc";

export interface EditableCue {
  id: string;
  start_s: number;
  end_s: number;
  text: string;
  added?: boolean;
}

export function normalizeStyleVariant(styleId: string | null | undefined, profileId?: string | null): StyleVariant {
  const s = (styleId ?? "").toLowerCase();
  if (s.includes("ugc")) return "ugc";
  if (s.includes("label")) return "label";
  return (profileId ?? "").toLowerCase().includes("ugc") ? "ugc" : "label";
}

export function styleDisplayName(variant: StyleVariant): string {
  return variant === "ugc" ? "UGC" : "Label";
}

function round1(x: number): number {
  return Math.round(x * 10) / 10;
}

/** Derivarea replicilor de subtitrare ale unui clip:
 *  1. Dacă `clip.subtitles` există în payload (A10), îl folosește direct.
 *  2. Altfel derivă replicile din liniile `journal` de tip `speech` care cad în intervalul clipului. */
export function deriveClipSubtitles(
  clip: Clip | null,
  edit: Edit | null,
  journal: JournalLine[],
): EditableCue[] {
  if (!clip) return [];
  const dur = Math.max(0.5, clip.duration_s || 0);

  if (Array.isArray(clip.subtitles)) {
    return clip.subtitles.map((c, idx) => {
      const start = Math.max(0, Math.min(dur, round1(Number.isFinite(c.start_s) ? c.start_s : 0)));
      const end = Math.max(start + 0.2, Math.min(dur, round1(Number.isFinite(c.end_s) ? c.end_s : start + 2.5)));
      return {
        id: c.id && c.id.trim() ? c.id : `cue-${idx + 1}`,
        start_s: start,
        end_s: end,
        text: c.text ?? "",
      };
    });
  }

  const clipStart = edit?.clip_start_t ?? clip.start_t ?? null;
  const clipEnd = edit?.clip_end_t ?? clip.end_t ?? (clipStart != null ? clipStart + dur : null);
  if (clipStart == null || clipEnd == null) return [];

  const speechLines = journal
    .filter((j) => j.kind === "speech" && j.t >= clipStart - 0.5 && j.t <= clipEnd + 0.5 && j.text.trim())
    .sort((a, b) => a.t - b.t);

  const cues: EditableCue[] = [];
  for (let i = 0; i < speechLines.length; i++) {
    const line = speechLines[i];
    const start = Math.max(0, Math.min(Math.max(0, dur - 0.5), round1(line.t - clipStart)));
    const nextLine = speechLines[i + 1];
    const nextStart = nextLine ? round1(nextLine.t - clipStart) : dur;
    const rawEnd = Math.min(dur, start + 3.2, nextStart > start + 0.4 ? nextStart - 0.1 : dur);
    const end = Math.max(start + 0.4, Math.min(dur, round1(rawEnd)));
    cues.push({
      id: `speech-${line.seq}`,
      start_s: start,
      end_s: end,
      text: line.text.trim(),
    });
  }
  return cues;
}

export function cleanCuesForApi(cues: EditableCue[]): SubtitleCue[] {
  return cues.map((c) => ({
    id: c.id,
    start_s: round1(c.start_s),
    end_s: round1(Math.max(c.start_s + 0.2, c.end_s)),
    text: c.text,
  }));
}

export function sameCues(a: EditableCue[], b: EditableCue[]): boolean {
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

/** Găsește replica activă la timpul `t` (secunde în clip). */
export function activeCueAt(cues: EditableCue[], t: number): EditableCue | null {
  for (const c of cues) {
    if (t >= c.start_s - 0.02 && t <= c.end_s + 0.02) return c;
  }
  return null;
}

/** Împarte o replică în grupuri de 2–4 cuvinte și întoarce grupul activ și indexul cuvântului curent. */
export function subtitleWordWindow(
  cue: EditableCue,
  t: number,
): { words: string[]; activeIndex: number } {
  const tokens = cue.text.trim().split(/\s+/).filter(Boolean);
  if (tokens.length === 0) return { words: [], activeIndex: -1 };

  const span = Math.max(0.2, cue.end_s - cue.start_s);
  const progress = Math.max(0, Math.min(0.9999, (t - cue.start_s) / span));
  const wordIdx = Math.min(tokens.length - 1, Math.floor(progress * tokens.length));

  // Împărțim în grupuri de câte 3 cuvinte (2–4 cuvinte, evitând un singur cuvânt orfan la final)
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

  for (const ch of chunks) {
    if (wordIdx >= ch.start && wordIdx < ch.start + ch.words.length) {
      return { words: ch.words, activeIndex: wordIdx - ch.start };
    }
  }
  const last = chunks[chunks.length - 1];
  return { words: last.words, activeIndex: last.words.length - 1 };
}
