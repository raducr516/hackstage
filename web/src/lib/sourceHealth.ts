// Starea detaliată a surselor (B11): decalaj, derivă din jurnal și goluri de captură din segmente.
import type { JournalLine, Segment, Source } from "@/lib/contract";
import { num } from "@/lib/format";

export const CAPTURE_GAP_THRESHOLD_S = 0.5;

export interface CaptureGap {
  start_t: number;
  end_t: number;
  duration_s: number;
}

export interface SourceHealth {
  source: Source;
  drift_ms: number | null;
  gaps: CaptureGap[];
  total_gap_s: number;
  segment_count: number;
  coverage_s: number;
  track_used: "archive" | "proxy" | "audio" | null;
}

export function signedSeconds(x: number): string {
  return `${x > 0 ? "+" : x < 0 ? "−" : ""}${num(Math.abs(x), 2)} s`;
}

export function signedMs(x: number): string {
  const abs = Math.abs(x);
  const digits = abs >= 100 ? 0 : 1;
  return `${x > 0 ? "+" : x < 0 ? "−" : ""}${num(abs, digits)} ms`;
}

function findSourceDriftMs(journal: JournalLine[], sourceId: string): number | null {
  for (let i = journal.length - 1; i >= 0; i--) {
    const line = journal[i];
    if (line.kind !== "system") continue;
    if (line.source_id !== sourceId) continue;
    const val = line.values?.drift_ms;
    if (typeof val === "number" && Number.isFinite(val)) return val;
  }
  return null;
}

function pickSegmentsForSource(segments: Segment[], sourceId: string): {
  track: "archive" | "proxy" | "audio" | null;
  list: Segment[];
} {
  const byTrack: Record<"archive" | "proxy" | "audio", Segment[]> = {
    archive: [],
    proxy: [],
    audio: [],
  };
  for (const seg of segments) {
    if (seg.source_id !== sourceId) continue;
    byTrack[seg.track].push(seg);
  }
  if (byTrack.archive.length > 0) return { track: "archive", list: byTrack.archive };
  if (byTrack.proxy.length > 0) return { track: "proxy", list: byTrack.proxy };
  if (byTrack.audio.length > 0) return { track: "audio", list: byTrack.audio };
  return { track: null, list: [] };
}

export function computeSourceHealth(
  sources: Source[],
  segments: Segment[],
  journal: JournalLine[],
): SourceHealth[] {
  return sources.map((source) => {
    const { track, list } = pickSegmentsForSource(segments, source.id);
    const sorted = [...list].sort((a, b) => a.start_t - b.start_t || a.index - b.index);
    const gaps: CaptureGap[] = [];
    let totalGap = 0;
    let coverage = 0;

    for (let i = 0; i < sorted.length; i++) {
      const cur = sorted[i];
      coverage += Math.max(0, cur.end_t - cur.start_t);
      if (i > 0) {
        const prev = sorted[i - 1];
        const gap = cur.start_t - prev.end_t;
        if (gap > CAPTURE_GAP_THRESHOLD_S) {
          gaps.push({ start_t: prev.end_t, end_t: cur.start_t, duration_s: gap });
          totalGap += gap;
        }
      }
    }

    return {
      source,
      drift_ms: findSourceDriftMs(journal, source.id),
      gaps,
      total_gap_s: totalGap,
      segment_count: sorted.length,
      coverage_s: coverage,
      track_used: track,
    };
  });
}
