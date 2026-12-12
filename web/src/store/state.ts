// Un singur depozit de stare: starea întreagă din `hello`, apoi evenimentele de pe /ws.
import { create } from "zustand";
import type {
  Beats, ChatReply, Clip, Cost, Edit, Figures, GrefierEvent, JournalLine, Moment, ProcessStatus,
  Segment, Shot, ShowClock, Signals, Source, State,
} from "@/lib/contract";

export type Link = "connecting" | "open" | "closed";

interface Store {
  state: State | null;
  link: Link;
  serverUrl: string;
  lastError: string | null;
  /** clipul arătat în Program; null = cel mai nou clip gata sau de văzut */
  selectedClipId: string | null;
  selectClip: (id: string | null) => void;
  setLink: (link: Link, error?: string | null) => void;
  apply: (ev: GrefierEvent) => void;
}

function upsert<T>(list: T[], item: T, key: (x: T) => string): T[] {
  const k = key(item);
  const i = list.findIndex((x) => key(x) === k);
  if (i < 0) return [...list, item];
  const copy = list.slice();
  copy[i] = item;
  return copy;
}

function mergeSignals(cur: Signals, inc: Signals): Signals {
  // exemplu: seriile întregi; live: doar valorile noi, continuate de la t0
  const series = cur.series.slice();
  for (const s of inc.series) {
    const i = series.findIndex((x) => x.name === s.name);
    if (i < 0) { series.push(s); continue; }
    const old = series[i];
    const expected = old.t0 + old.values.length * old.dt;
    series[i] = Math.abs(s.t0 - expected) < old.dt / 2 && s.t0 > old.t0
      ? { ...old, values: [...old.values, ...s.values] }
      : s;
  }
  return { series };
}

/** Contract 0.4.0: un decalaj nou mută segmentele deja ținute ale sursei cu diferența;
 *  serverul nu le retrimite. */
function applySource(state: State, src: Source): State {
  const old = state.sources.find((x) => x.id === src.id);
  const sources = upsert(state.sources, src, (x) => x.id);
  const delta = old ? src.offset_s - old.offset_s : 0;
  if (delta === 0) return { ...state, sources };
  const segments = state.segments.map((g) => g.source_id === src.id
    ? { ...g, start_t: g.start_t + delta, end_t: g.end_t + delta } : g);
  return { ...state, sources, segments };
}

export function reduce(state: State | null, ev: GrefierEvent): State | null {
  if (ev.type === "hello") return ev.data as State;
  if (!state) return state;
  const d = ev.data;
  switch (ev.type) {
    case "clock": return { ...state, clock: d as ShowClock };
    case "source.updated": return applySource(state, d as Source);
    case "segment.added": return { ...state, segments: [...state.segments, d as Segment] };
    case "shot.added": return { ...state, shots: upsert(state.shots, d as Shot, (x) => x.id) };
    case "journal.appended": {
      const line = d as JournalLine;
      if (state.journal.some((j) => j.seq === line.seq)) return state;
      return { ...state, journal: [...state.journal, line] };
    }
    case "moment.created":
    case "moment.updated": return { ...state, moments: upsert(state.moments, d as Moment, (x) => x.id) };
    case "edit.created": return { ...state, edits: upsert(state.edits, d as Edit, (x) => x.id) };
    case "clip.created":
    case "clip.updated": return { ...state, clips: upsert(state.clips, d as Clip, (x) => x.id) };
    case "beats.updated": return { ...state, beats: upsert(state.beats, d as Beats, (x) => x.source_id) };
    case "signals.appended": return { ...state, signals: mergeSignals(state.signals, d as Signals) };
    case "chat.reply": return { ...state, chat: { ...state.chat, replies: [...state.chat.replies, d as ChatReply] } };
    case "cost.updated": return { ...state, cost: d as Cost };
    case "process.updated": return { ...state, processes: upsert(state.processes, d as ProcessStatus, (x) => x.name) };
    case "figures.updated": return { ...state, figures: d as Figures };
    default: return state;
  }
}

export const serverUrl = (import.meta.env.VITE_GREFIER_URL as string | undefined) ?? "http://127.0.0.1:8701";

export const useGrefier = create<Store>((set) => ({
  state: null,
  link: "connecting",
  serverUrl,
  lastError: null,
  selectedClipId: null,
  selectClip: (id) => set({ selectedClipId: id }),
  setLink: (link, error = null) => set({ link, lastError: error }),
  apply: (ev) => {
    if (ev.type === "error") {
      const body = ev.data as { message?: string };
      set({ lastError: body.message ?? "eroare" });
      return;
    }
    set((s) => {
      const next = reduce(s.state, ev);
      // seară nouă (alt started_at): selecția veche nu mai înseamnă nimic
      const fresh = ev.type === "hello" && !!s.state && !!next && s.state.clock.started_at !== next.clock.started_at;
      return fresh ? { state: next, selectedClipId: null } : { state: next };
    });
  },
}));

// testele e2e citesc și împing evenimente prin depozit (doar în dev)
if (import.meta.env.DEV) (window as unknown as { __grefier: typeof useGrefier }).__grefier = useGrefier;
