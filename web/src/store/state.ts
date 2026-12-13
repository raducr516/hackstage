// Un singur depozit de stare: starea întreagă din `hello`, apoi evenimentele de pe /ws.
import { create } from "zustand";
import { isLocalHostname } from "@/lib/phoneLink";
import type {
  Beats, ChatReply, ChatRequest, Clip, ClipJudged, Cost, Edit, Figures, GreffierEvent, JournalLine, Moment, ProcessStatus,
  Segment, Shot, ShowClock, Signals, Source, State, Upload, UploadProgress, UploadStatus,
} from "@/lib/contract";

export type Link = "connecting" | "open" | "closed";

export type SelectionSource = "auto" | "manual";

export interface LocalMarker { id: string; t: number; text: string }

/** Un punct din istoria scorului unei faze, așa cum a venit pe /ws (t = ceasul serii al evenimentului). */
export interface ScorePoint { t: number; score: number; confidence: number; status: Moment["status"] }

/** Adaugă scorul fazelor din eveniment doar când se schimbă ceva (scor, încredere, stare). */
export function nextMomentScores(
  cur: Record<string, ScorePoint[]>,
  ev: GreffierEvent,
  state: State | null,
): Record<string, ScorePoint[]> {
  let moments: Moment[] = [];
  let t = ev.t;
  if (ev.type === "hello" && state) { moments = state.moments; t = state.clock.now_t; }
  else if (ev.type === "moment.created" || ev.type === "moment.updated") moments = [ev.data as Moment];
  if (!moments.length) return cur;
  let out = cur;
  for (const m of moments) {
    const list = out[m.id] ?? [];
    const last = list[list.length - 1];
    const score = m.score_total ?? 0;
    const confidence = m.confidence ?? 0;
    if (last && last.score === score && last.confidence === confidence && last.status === m.status) continue;
    const at = Number.isFinite(t) ? Math.max(t, last?.t ?? t) : (last?.t ?? 0);
    if (out === cur) out = { ...cur };
    out[m.id] = [...list, { t: at, score, confidence, status: m.status }];
  }
  return out;
}

let nextLocalMarkerId = 1;

interface Store {
  activeUploadId: string | null;
  state: State | null;
  link: Link;
  serverUrl: string;
  lastError: string | null;
  /** clipul arătat în Program; null = cel mai nou clip gata sau de văzut */
  selectedClipId: string | null;
  /** faza selectată în cronologie (poate fi și una fără clip încă) */
  selectedMomentId: string | null;
  /** distinge selecția automată de cea manuală (pentru reconectare `hello` și reluări `clip.created`) */
  selectionSource: SelectionSource;
  /** cât timp e adevărat (editări nesalvate în Subtitrări), un clip nou nu mută selecția */
  selectionLocked: boolean;
  lockSelection: (locked: boolean) => void;
  /** ID-urile clipurilor deja văzute în seara curentă */
  seenClipIds: string[];
  /** B10: istoria scorului fiecărei faze din seara curentă, strânsă din evenimente */
  momentScores: Record<string, ScorePoint[]>;
  /** marcaje locale (modul exemplu / fallback); separate de state.journal ca să nu afecteze seq */
  localMarkers: LocalMarker[];
  /** cereri de chat locale / fallback; separate de state.chat și resetate doar la schimbare de seară */
  localChatRequests: ChatRequest[];
  /** salt cerut în Program (clic pe un cadru din cronologie sau din „De ce așa”) */
  programSeek: {
    clipId: string | null;
    editId?: string | null;
    offsetS: number;
    cutIndex: number | null;
    nonce: number;
    focusTimeline?: boolean;
  } | null;
  selectClip: (id: string | null) => void;
  selectMoment: (id: string | null) => void;
  seekProgram: (
    clipId: string | null,
    offsetS: number,
    cutIndex?: number | null,
    opts?: { editId?: string | null; focusTimeline?: boolean },
  ) => void;
  addLocalMarker: (t: number, text?: string) => void;
  addChatRequest: (req: ChatRequest) => void;
  setLink: (link: Link, error?: string | null) => void;
  apply: (ev: GreffierEvent) => void;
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
  // Contract 0.5.0: fiecare serie nouă se lipește la seria cu același name și source_id,
  // la poziția (t0 - t0_serie) / dt, păstrând istoricul și la suprapuneri sau goluri.
  const series = cur.series.slice();
  for (const s of inc.series) {
    const i = series.findIndex((x) => x.name === s.name && (x.source_id ?? null) === (s.source_id ?? null));
    if (i < 0) { series.push(s); continue; }
    const old = series[i];
    if (!s.values.length) continue;
    if (!old.values.length || old.dt <= 0 || s.dt <= 0 || Math.abs(old.dt - s.dt) > 1e-6) {
      series[i] = s;
      continue;
    }
    const dt = old.dt;
    const offset = Math.round((s.t0 - old.t0) / dt);
    if (offset >= 0) {
      const len = Math.max(old.values.length, offset + s.values.length);
      const values = new Array<number>(len).fill(Number.NaN);
      for (let k = 0; k < old.values.length; k++) values[k] = old.values[k];
      for (let k = 0; k < s.values.length; k++) values[offset + k] = s.values[k];
      series[i] = { ...old, values };
    } else {
      const shift = -offset;
      const len = Math.max(s.values.length, shift + old.values.length);
      const values = new Array<number>(len).fill(Number.NaN);
      for (let k = 0; k < old.values.length; k++) values[shift + k] = old.values[k];
      for (let k = 0; k < s.values.length; k++) values[k] = s.values[k];
      series[i] = { ...old, t0: s.t0, values };
    }
  }
  return { series };
}

/** Contract 0.4.0–0.6.0: un decalaj nou mută segmentele, semnalele, liniile de jurnal cu source_t
 *  și bătăile sursei cu diferența; ordinea din jurnal rămâne după seq. */
function applySource(state: State, src: Source): State {
  const old = state.sources.find((x) => x.id === src.id);
  const sources = upsert(state.sources, src, (x) => x.id);
  const delta = old ? src.offset_s - old.offset_s : 0;
  if (delta === 0) return { ...state, sources };
  const segments = state.segments.map((g) => g.source_id === src.id
    ? { ...g, start_t: g.start_t + delta, end_t: g.end_t + delta } : g);
  // 0.5.0: seriile de semnale ale sursei se mută la fel (secvențele vin retrimise ca shot.updated)
  const series = state.signals.series.map((x) => x.source_id === src.id ? { ...x, t0: x.t0 + delta } : x);
  // 0.6.0: liniile de jurnal ale sursei care au source_t se mută pe loc (păstrând ordinea după seq)
  const journal = state.journal.map((j) => (j.source_id === src.id && j.source_t != null)
    ? { ...j, t: j.t + delta } : j);
  // 0.6.0: bătăile sursei se mută cu diferența până la următorul beats.updated
  const beats = state.beats.map((b) => b.source_id === src.id
    ? {
      ...b,
      window: { start_t: b.window.start_t + delta, end_t: b.window.end_t + delta },
      beats: b.beats.map((t) => t + delta),
      downbeats: b.downbeats.map((t) => t + delta),
      no_rhythm: b.no_rhythm.map((nr) => ({ start_t: nr.start_t + delta, end_t: nr.end_t + delta })),
    }
    : b);
  return { ...state, sources, segments, signals: { series }, journal, beats };
}

const UPLOAD_STATUS_RANK: Record<UploadStatus, number> = {
  uploading: 0,
  checking: 1,
  aligning: 2,
  aligned: 3,
  same_picture: 4,
  refused: 4,
  added: 4,
};

function mergeUpload(existing: Upload | undefined, incoming: Upload, localOptimistic: boolean): Upload {
  if (!existing || !localOptimistic) return incoming;
  const oldRank = UPLOAD_STATUS_RANK[existing.status] ?? 0;
  const newRank = UPLOAD_STATUS_RANK[incoming.status] ?? 0;
  // Răspunsul PUT local (seq < 0, de obicei „checking”) nu trebuie să regreseze o stare mai nouă primită prin WS.
  if (oldRank > newRank) return existing;
  if (oldRank === newRank && existing.bytes_received > incoming.bytes_received) return existing;
  return incoming;
}

export function reduce(state: State | null, ev: GreffierEvent): State | null {
  if (ev.type === "hello") {
    const incoming = ev.data as State;
    return { ...incoming, uploads: incoming.uploads ?? [] };
  }
  if (!state) return state;
  const d = ev.data;
  switch (ev.type) {
    case "clock": return { ...state, clock: d as ShowClock };
    case "source.removed": {
      const { source_id } = d as { source_id: string };
      return {
        ...state,
        sources: state.sources.filter((s) => s.id !== source_id),
        segments: state.segments.filter((x) => x.source_id !== source_id),
        shots: state.shots.filter((x) => x.source_id !== source_id),
      };
    }
    case "source.updated": return applySource(state, d as Source);
    case "segment.added": return { ...state, segments: [...state.segments, d as Segment] };
    case "shot.added":
    case "shot.updated": return { ...state, shots: upsert(state.shots, d as Shot, (x) => x.id) };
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
    case "clip.judged": {
      const j = d as ClipJudged;
      if (!j.clip_id) return state;
      if (!state.clips.some((c) => c.id === j.clip_id)) return state;
      return {
        ...state,
        clips: state.clips.map((c) => (c.id === j.clip_id ? { ...c, judge: j.judge } : c)),
      };
    }
    case "beats.updated": return { ...state, beats: upsert(state.beats, d as Beats, (x) => x.source_id) };
    case "signals.appended": return { ...state, signals: mergeSignals(state.signals, d as Signals) };
    case "chat.request": {
      const request = d as ChatRequest;
      return { ...state, chat: { ...state.chat, requests: upsert(state.chat.requests, request, (x) => x.id) } };
    }
    case "chat.reply": {
      const reply = d as ChatReply;
      const key = (r: ChatReply) => `${r.request_id}::${r.created_at}::${r.status}`;
      return { ...state, chat: { ...state.chat, replies: upsert(state.chat.replies, reply, key) } };
    }
    case "cost.updated": return { ...state, cost: d as Cost };
    case "process.updated": return { ...state, processes: upsert(state.processes, d as ProcessStatus, (x) => x.name) };
    case "figures.updated": return { ...state, figures: d as Figures };
    case "upload.removed": {
      const { upload_id } = d as { upload_id: string };
      return { ...state, uploads: (state.uploads ?? []).filter((u) => u.id !== upload_id) };
    }
    case "upload.created":
    case "upload.updated":
    case "upload.aligned":
    case "upload.same_picture":
    case "upload.refused": {
      const u = d as Upload;
      const list = state.uploads ?? [];
      const existing = list.find((x) => x.id === u.id);
      const merged = mergeUpload(existing, u, ev.seq < 0);
      if (merged === existing) return state;
      return { ...state, uploads: upsert(list, merged, (x) => x.id) };
    }
    case "upload.progress": {
      const p = d as UploadProgress;
      const list = state.uploads ?? [];
      if (!list.some((x) => x.id === p.upload_id)) return state;
      return {
        ...state,
        uploads: list.map((x) => (x.id === p.upload_id
          ? { ...x, bytes_received: p.bytes_received, bytes_total: p.bytes_total ?? x.bytes_total }
          : x)),
      };
    }
    default: return state;
  }
}

export const serverUrl = import.meta.env.DEV && typeof window !== "undefined" && !isLocalHostname(window.location.hostname)
  ? window.location.origin
  : (import.meta.env.VITE_GREFFIER_URL as string | undefined) ?? "http://127.0.0.1:8701";

export const useGreffier = create<Store>((set) => ({
  state: null,
  activeUploadId: null,
  link: "connecting",
  serverUrl,
  lastError: null,
  selectedClipId: null,
  selectedMomentId: null,
  selectionSource: "auto",
  selectionLocked: false,
  lockSelection: (locked) => set((s) => (s.selectionLocked === locked ? s : { selectionLocked: locked })),
  seenClipIds: [],
  momentScores: {},
  localMarkers: [],
  localChatRequests: [],
  programSeek: null,
  selectClip: (id) => set((s) => {
    const clip = id ? s.state?.clips.find((c) => c.id === id) : null;
    return {
      selectedClipId: id,
      selectedMomentId: clip?.moment_id ?? null,
      selectionSource: id ? "manual" : "auto",
      programSeek: null,
    };
  }),
  selectMoment: (id) => set((s) => {
    if (!id) return { selectedMomentId: null, selectionSource: "auto" };
    const matching = s.state?.clips.filter((c) => c.moment_id === id) ?? [];
    const viewable = matching.filter((c) => c.status !== "rendering" && c.status !== "rejected");
    const clip = viewable[viewable.length - 1] ?? matching[matching.length - 1] ?? null;
    return {
      selectedMomentId: id,
      selectedClipId: clip ? clip.id : null,
      selectionSource: "manual",
      programSeek: null,
    };
  }),
  seekProgram: (clipId, offsetS, cutIndex = null, opts) => set((s) => {
    const clip = clipId ? s.state?.clips.find((c) => c.id === clipId) ?? null : null;
    const editId = opts?.editId ?? clip?.edit_id ?? null;
    const edit = editId ? s.state?.edits.find((e) => e.id === editId) ?? null : null;
    return {
      selectedClipId: clipId,
      selectedMomentId: clip?.moment_id ?? edit?.moment_id ?? (clipId ? null : s.selectedMomentId),
      selectionSource: "manual",
      programSeek: {
        clipId,
        editId,
        offsetS: Math.max(0, offsetS),
        cutIndex,
        nonce: (s.programSeek?.nonce ?? 0) + 1,
        focusTimeline: opts?.focusTimeline,
      },
    };
  }),
  addLocalMarker: (t, text = "Asta!") => set((s) => {
    if (!s.state) return s;
    const marker: LocalMarker = { id: `local-marker-${nextLocalMarkerId++}`, t, text };
    return { localMarkers: [...s.localMarkers, marker] };
  }),
  addChatRequest: (req) => set((s) => {
    if (!s.state) return s;
    return { localChatRequests: upsert(s.localChatRequests, req, (x) => x.id) };
  }),
  setLink: (link, error = null) => set({ link, lastError: error }),
  apply: (ev) => {
    if (ev.type === "error") {
      const body = ev.data as { message?: string };
      set({ lastError: body.message ?? "eroare" });
      return;
    }
    set((s) => {
      const out = step(s);
      const fresh = ev.type === "hello" && (!s.state || !out.state || s.state.clock.started_at !== out.state.clock.started_at);
      const nextState = out.state === undefined ? s.state : out.state;
      return { ...out, momentScores: nextMomentScores(fresh ? {} : s.momentScores, ev, nextState) };
    });
    function step(s: Store): Partial<Store> {
      const next = reduce(s.state, ev);
      if (ev.type === "upload.removed" && (ev.data as { upload_id: string }).upload_id === s.activeUploadId) {
        return { state: next, activeUploadId: null };
      }
      if (ev.type === "hello") {
        // seară nouă (alt started_at): selecția veche nu mai înseamnă nimic; marcajele locale se golesc la orice hello
        const helloClips = next?.clips ?? [];
        const fresh = !s.state || !next || s.state.clock.started_at !== next.clock.started_at;
        if (fresh) {
          return {
            state: next,
            activeUploadId: null,
            selectedClipId: null,
            selectedMomentId: null,
            selectionSource: "auto",
            seenClipIds: helloClips.map((c) => c.id),
            programSeek: null,
            localMarkers: [],
            localChatRequests: [],
          };
        }
        // reconectare în aceeași seară: păstrăm localChatRequests (filtrând doar pe cele deja în state.chat.requests)
        const srvChatIds = new Set((next?.chat.requests ?? []).map((r) => r.id));
        const keptLocalChat = s.localChatRequests.filter((r) => !srvChatIds.has(r.id));
        // reconectare în aceeași seară: păstrăm selecția manuală, dar la „auto” sărim la un clip gata/review mai nou
        const nextSeen = Array.from(new Set([...s.seenClipIds, ...helloClips.map((c) => c.id)]));
        const latestReady = [...helloClips].reverse().find((c) => c.status === "ready" || c.status === "review") ?? null;
        if (s.selectionSource === "auto" && !s.selectionLocked) {
          if (latestReady && latestReady.id !== s.selectedClipId) {
            return {
              state: next,
              selectedClipId: latestReady.id,
              selectedMomentId: latestReady.moment_id ?? null,
              selectionSource: "auto",
              seenClipIds: nextSeen,
              programSeek: null,
              localMarkers: [],
              localChatRequests: keptLocalChat,
            };
          }
          const stillHasClip = !s.selectedClipId || helloClips.some((c) => c.id === s.selectedClipId);
          return {
            state: next,
            selectedClipId: stillHasClip ? s.selectedClipId : null,
            seenClipIds: nextSeen,
            localMarkers: [],
            localChatRequests: keptLocalChat,
          };
        }
        const stillHasClip = !s.selectedClipId || helloClips.some((c) => c.id === s.selectedClipId);
        const stillHasMoment = !s.selectedMomentId || next.moments.some((m) => m.id === s.selectedMomentId);
        return {
          state: next,
          selectedClipId: stillHasClip ? s.selectedClipId : null,
          selectedMomentId: stillHasMoment ? s.selectedMomentId : null,
          seenClipIds: nextSeen,
          localMarkers: [],
          localChatRequests: keptLocalChat,
        };
      }
      if (ev.type === "moment.created") {
        const m = ev.data as Moment;
        if (m.status !== "dropped" && m.status !== "expired") {
          return { state: next, selectedMomentId: m.id };
        }
      }
      if (ev.type === "clip.created") {
        const c = ev.data as Clip;
        const prev = s.state?.clips.find((x) => x.id === c.id);
        const alreadySeen = s.seenClipIds.includes(c.id);
        const nextSeen = alreadySeen ? s.seenClipIds : [...s.seenClipIds, c.id];
        const isNewReady = (c.status === "ready" || c.status === "review") && (!alreadySeen || prev?.status === "rendering");
        if (isNewReady && !s.selectionLocked) {
          return {
            state: next,
            seenClipIds: nextSeen,
            selectedClipId: c.id,
            selectedMomentId: c.moment_id ?? null,
            selectionSource: "auto",
            programSeek: null,
          };
        }
        return { state: next, seenClipIds: nextSeen };
      }
      if (ev.type === "clip.updated") {
        const c = ev.data as Clip;
        const prev = s.state?.clips.find((x) => x.id === c.id);
        const nextSeen = s.seenClipIds.includes(c.id) ? s.seenClipIds : [...s.seenClipIds, c.id];
        if (!s.selectionLocked && prev?.status === "rendering" && (c.status === "ready" || c.status === "review")) {
          return {
            state: next,
            seenClipIds: nextSeen,
            selectedClipId: c.id,
            selectedMomentId: c.moment_id ?? null,
            selectionSource: "auto",
            programSeek: null,
          };
        }
        return { state: next, seenClipIds: nextSeen };
      }
      return { state: next };
    }
  },
}));

// poziția vie a <video> din Program (fără re-render React la fiecare cadru video)
export interface ProgramPlayback { clipId: string | null; currentTime: number | null; playing: boolean }
let programPlayback: ProgramPlayback = { clipId: null, currentTime: null, playing: false };
const playbackListeners = new Set<() => void>();

export function getProgramPlayback(): ProgramPlayback {
  return programPlayback;
}

export function setProgramPlayback(clipId: string | null, currentTime: number | null, playing: boolean) {
  if (
    programPlayback.clipId === clipId &&
    programPlayback.currentTime === currentTime &&
    programPlayback.playing === playing
  ) return;
  programPlayback = { clipId, currentTime, playing };
  for (const fn of playbackListeners) fn();
}

export function subscribeProgramPlayback(fn: () => void): () => void {
  playbackListeners.add(fn);
  return () => { playbackListeners.delete(fn); };
}

// testele e2e citesc și împing evenimente prin depozit (doar în dev)
if (import.meta.env.DEV) (window as unknown as { __greffier: typeof useGreffier }).__greffier = useGreffier;
