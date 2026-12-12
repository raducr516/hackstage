// Calcule și reguli pentru Peretele de clipuri (/perete, B13).
import type { Clip, ClipStatus, Edit, Moment, Segment, Source, State } from "@/lib/contract";
import { clipEdit, clipMoment, momentTitle } from "@/lib/derive";
import { wallClock } from "@/lib/format";

export type WallStatusFilter = "all" | ClipStatus;
export type WallSortKey = "newest" | "oldest" | "score_desc" | "score_asc";
export type WallDensity = "compact" | "standard" | "large";

export const WALL_FILTER_ORDER: WallStatusFilter[] = [
  "all",
  "approved",
  "ready",
  "review",
  "rendering",
  "sent",
  "rejected",
];

export const WALL_FILTER_LABELS: Record<WallStatusFilter, string> = {
  all: "Toate",
  approved: "Aprobate",
  ready: "Gata",
  review: "De văzut",
  rendering: "Se randează",
  sent: "Trimise",
  rejected: "Respinse",
};

export const WALL_SORT_LABELS: Record<WallSortKey, string> = {
  newest: "Cele mai noi",
  oldest: "Cele mai vechi",
  score_desc: "Scor descrescător",
  score_asc: "Scor crescător",
};

export interface WallClipItem {
  clip: Clip;
  moment: Moment | null;
  edit: Edit | null;
  title: string;
  score: number | null;
  /** Timp de generare în ms (pentru sortare cronologică stabilă). */
  timeMs: number;
  /** Ora de afișat (ora de perete a generării sau poziția în seară). */
  timeLabel: string;
}

export interface WallCounts {
  total: number;
  generated: number;
  approved: number;
  byStatus: Record<ClipStatus, number>;
}

export interface SourceCompareInfo {
  source: Source;
  proxyPath: string;
  /** Secunde în lista HLS proxy unde începe clipul (0 = începutul listei). */
  proxyOffsetS: number;
}

export function buildWallItems(state: State | null): WallClipItem[] {
  if (!state) return [];
  const { clock } = state;
  return state.clips.map((clip, idx) => {
    const moment = clipMoment(state, clip);
    const edit = clipEdit(state, clip);
    const title = momentTitle(moment, clip);
    const score = moment ? moment.score_total : null;
    const parsedCreated = Date.parse(clip.created_at);
    const timeMs = Number.isFinite(parsedCreated) ? parsedCreated : idx;
    const timeLabel = Number.isFinite(parsedCreated)
      ? wallClock(clip.created_at)
      : clip.start_t != null
        ? wallClock(clock.started_at, clip.start_t)
        : "–";
    return { clip, moment, edit, title, score, timeMs, timeLabel };
  });
}

export function computeWallCounts(clips: Clip[]): WallCounts {
  const byStatus: Record<ClipStatus, number> = {
    rendering: 0,
    ready: 0,
    review: 0,
    approved: 0,
    rejected: 0,
    sent: 0,
  };
  for (const c of clips) {
    byStatus[c.status] += 1;
  }
  const total = clips.length;
  const generated = total - byStatus.rendering;
  const approved = byStatus.approved + byStatus.sent;
  return { total, generated, approved, byStatus };
}

export function filterAndSortWallItems(
  items: WallClipItem[],
  filter: WallStatusFilter,
  sort: WallSortKey,
): WallClipItem[] {
  const filtered = filter === "all" ? items : items.filter((it) => it.clip.status === filter);
  return [...filtered].sort((a, b) => {
    if (sort === "newest") {
      return b.timeMs - a.timeMs || b.clip.id.localeCompare(a.clip.id);
    }
    if (sort === "oldest") {
      return a.timeMs - b.timeMs || a.clip.id.localeCompare(b.clip.id);
    }
    if (sort === "score_desc") {
      const sa = a.score ?? -1;
      const sb = b.score ?? -1;
      return sb - sa || b.timeMs - a.timeMs;
    }
    // score_asc: clipurile fără scor rămân la final
    const sa = a.score ?? Number.POSITIVE_INFINITY;
    const sb = b.score ?? Number.POSITIVE_INFINITY;
    return sa - sb || a.timeMs - b.timeMs;
  });
}

/** Determină dacă infrastructura curentă permite compararea sincronizată cu sursa originală
 *  (doar în mod live, când sursa principală a clipului are `proxy_url` disponibil). */
export function resolveSourceCompare(
  state: State | null,
  clip: Clip,
  edit: Edit | null,
): SourceCompareInfo | null {
  if (!state || state.clock.mode !== "live") return null;
  const sourceId = clip.source_id ?? edit?.cuts[0]?.source_id ?? null;
  if (!sourceId) return null;
  const source = state.sources.find((s) => s.id === sourceId);
  if (!source?.proxy_url) return null;

  const clipStartT = clip.start_t ?? edit?.clip_start_t ?? null;
  if (clipStartT == null) return null;

  const proxySegments: Segment[] = state.segments.filter(
    (seg) => seg.source_id === sourceId && seg.track === "proxy",
  );
  if (proxySegments.length === 0) return null;

  let firstStart = proxySegments[0].start_t;
  for (const seg of proxySegments) {
    if (seg.start_t < firstStart) firstStart = seg.start_t;
  }
  const proxyOffsetS = Math.max(0, clipStartT - firstStart);
  return { source, proxyPath: source.proxy_url, proxyOffsetS };
}
