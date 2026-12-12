// Calcule mici peste starea din depozit, folosite de mai multe panouri.
import {
  RIGHTS_LABEL,
  type Beats, type Clip, type ClipStatus, type Edit, type Moment, type MomentOrigin, type MomentStatus,
  type Rights, type ScoreParts, type State,
} from "@/lib/contract";
import type { Tone } from "@/components/StatusBadge";

export const CLIP_STATUS_LABEL: Record<ClipStatus, string> = {
  rendering: "se randează", ready: "gata", review: "de văzut",
  approved: "aprobat", rejected: "respins", sent: "trimis",
};

/** Tonul insignei de stare a clipului (galbenul plin rămâne doar pe Aprobă). */
export const STATUS_TONE: Record<ClipStatus, Tone> = {
  rendering: "neutral", ready: "accent", review: "warn", approved: "ok", rejected: "bad", sent: "neutral",
};

/** Drepturile pe scurt; textul lung e RIGHTS_LABEL din contract (în titlu). */
export const RIGHTS_SHORT: Record<Rights, string> = {
  ...RIGHTS_LABEL,
  organizer_preview: "previzualizare",
};

export const ANGLE_LABEL: Record<string, string> = {
  wide: "larg", medium: "mediu", closeup: "prim-plan", crowd: "public", aerial: "aerian", other: "altceva",
  broadcast: "transmisie", unknown: "necunoscut",
};

export const KIND_LABEL: Record<string, string> = {
  drop: "drop", singalong: "cor", crowd_roar: "urale", surge: "urcare", speech: "vorbă", marker: "marcaj",
};

export const MOMENT_STATUS_LABEL: Record<MomentStatus, string> = {
  detected: "detectată", pending: "în așteptare", ready: "gata",
  edited: "montată", expired: "expirată", dropped: "lăsată",
};

export const MOMENT_STATUS_TONE: Record<MomentStatus, Tone> = {
  detected: "neutral", pending: "warn", ready: "accent",
  edited: "ok", expired: "neutral", dropped: "bad",
};

export const MOMENT_ORIGIN_LABEL: Record<MomentOrigin, string> = {
  editor: "Redactor", local: "local", marker: "marcaj", chat: "chat",
};

export const SAFETY_FLAG_LABEL: Record<string, string> = {
  faces_in_foreground: "Fețe în prim-plan",
  strobe: "Stroboscop",
  explicit: "Limbaj explicit",
  copyright: "Drepturi",
};

export const SCORE_PARTS: { key: keyof ScoreParts; label: string; shortLabel: string; max: number }[] = [
  { key: "hook", label: "Primele 2 secunde", shortLabel: "Primele 2 s", max: 25 },
  { key: "strength", label: "Forța momentului", shortLabel: "Forța", max: 25 },
  { key: "clarity", label: "Fără context", shortLabel: "Fără context", max: 20 },
  { key: "reaction", label: "Reacția sălii", shortLabel: "Sala", max: 15 },
  { key: "quality", label: "Imagine și sunet", shortLabel: "Calitate", max: 15 },
];

/** Faza activă pentru Cartonașul fazei și cronologie: cea selectată, altfel cea mai recentă fază activă. */
export function activeMoment(
  state: Pick<State, "moments"> | null | undefined,
  selectedMomentId: string | null,
): Moment | null {
  const moments = state?.moments;
  if (!moments || moments.length === 0) return null;
  if (selectedMomentId) {
    const chosen = moments.find((m) => m.id === selectedMomentId);
    if (chosen) return chosen;
  }
  const active = moments.filter((m) => m.status !== "expired" && m.status !== "dropped");
  return active[active.length - 1] ?? moments[moments.length - 1] ?? null;
}

/** Clipul din Program: cel ales, altfel cel mai nou care se poate vedea. */
export function programClip(state: State | null, selectedId: string | null): Clip | null {
  if (!state) return null;
  const clips = state.clips;
  if (selectedId) {
    const c = clips.find((x) => x.id === selectedId);
    if (c) return c;
  }
  const viewable = clips.filter((c) => c.status !== "rendering" && c.status !== "rejected");
  return viewable[viewable.length - 1] ?? clips[clips.length - 1] ?? null;
}

export function clipMoment(state: State | null, clip: Clip | null): Moment | null {
  if (!state || !clip?.moment_id) return null;
  return state.moments.find((m) => m.id === clip.moment_id) ?? null;
}

export function clipEdit(state: State | null, clip: Clip | null): Edit | null {
  if (!state || !clip?.edit_id) return null;
  return state.edits.find((e) => e.id === clip.edit_id) ?? null;
}

export function momentEdit(state: State | null, moment: Moment | null): Edit | null {
  if (!state || !moment) return null;
  const matches = state.edits.filter((e) => e.moment_id === moment.id);
  return matches[matches.length - 1] ?? null;
}

/** Montajul activ pentru „De ce așa” și Cronologie: al clipului din Program, sau al fazei active în lucru. */
export function activeEdit(
  state: State | null,
  selectedClipId: string | null,
  selectedMomentId: string | null,
): Edit | null {
  if (!state) return null;
  const clip = programClip(state, selectedClipId);
  const selMoment = activeMoment(state, selectedMomentId);
  if (selMoment) {
    const selHasViewableClip = state.clips.some(
      (c) => c.moment_id === selMoment.id && c.status !== "rendering" && c.status !== "rejected",
    );
    if (!selHasViewableClip) {
      const pendingEdit = momentEdit(state, selMoment);
      if (pendingEdit) return pendingEdit;
    }
  }
  const fromClip = clipEdit(state, clip);
  if (fromClip) return fromClip;
  return momentEdit(state, selMoment);
}

/** Curăță ID-urile interne (ex. „clip-0003 în lucru” → „clip #3 în lucru”) pentru afișare pe proiector. */
export function formatRenderMessage(msg: string | null | undefined): string {
  if (!msg) return "";
  return msg.replace(/\bclip-0*(\d+)\b/gi, "clip #$1").trim();
}

export interface ProgramWorkState {
  scope: "foreground" | "background";
  phase: "editing" | "rendering";
  label: string;
  detail: string;
  rawDetail?: string;
  moment: Moment | null;
}

export function isEditableMoment(m: Moment): boolean {
  return m.status === "ready" && (m.score_total >= 50 || m.origin === "marker");
}

/** Starea de lucru a montajului/randării pentru panoul Program:
 *  - `foreground`: faza/clipul curent este chiar în montaj sau randare (afișat pe monitorul 9:16);
 *  - `background`: în Program se redă un clip anterior, dar în fundal se montează/randează ceva nou. */
export function programWorkState(
  state: State | null,
  selectedClipId: string | null,
  selectedMomentId: string | null,
): ProgramWorkState | null {
  if (!state) return null;
  const clip = programClip(state, selectedClipId);
  const selMoment = activeMoment(state, selectedMomentId);
  const renderProc = state.processes.find((p) => p.name === "render");
  const renderRunning = renderProc?.state === "running";
  const rawRenderMsg = renderProc?.message?.trim() ?? "";
  const cleanRenderMsg = formatRenderMessage(rawRenderMsg);
  const hasViewableClip = !!clip && clip.status !== "rendering";

  if (clip && clip.status === "rendering") {
    return {
      scope: "foreground",
      phase: "rendering",
      label: "Se randează…",
      detail: cleanRenderMsg || "Se pregătește clipul 9:16",
      rawDetail: rawRenderMsg || undefined,
      moment: clipMoment(state, clip),
    };
  }

  if (!hasViewableClip) {
    const target = selMoment ?? state.moments.find((m) => isEditableMoment(m)) ?? null;
    if (target) {
      const targetEdit = momentEdit(state, target);
      const targetClip = state.clips.find((c) => c.moment_id === target.id && c.status !== "rejected") ?? null;
      if (targetClip?.status === "rendering" || targetEdit || (renderRunning && !targetClip)) {
        return {
          scope: "foreground",
          phase: "rendering",
          label: "Se randează…",
          detail: cleanRenderMsg || (targetEdit ? `${targetEdit.cuts.length} cadre pregătite` : "Se pregătește clipul 9:16"),
          rawDetail: rawRenderMsg || undefined,
          moment: target,
        };
      }
      if (isEditableMoment(target) && !targetEdit && !targetClip) {
        return {
          scope: "foreground",
          phase: "editing",
          label: "Se montează…",
          detail: "Se aleg cadrele pe bătăi",
          moment: target,
        };
      }
    }
    if (renderRunning) {
      return {
        scope: "foreground",
        phase: "rendering",
        label: "Se randează…",
        detail: cleanRenderMsg || "Se pregătește clipul 9:16",
        rawDetail: rawRenderMsg || undefined,
        moment: null,
      };
    }
    return null;
  }

  const renderingClip = state.clips.find((c) => c.status === "rendering") ?? null;
  const editWithoutReadyClip = state.edits.find(
    (e) => !state.clips.some((c) => c.edit_id === e.id && c.status !== "rendering"),
  ) ?? null;
  if (renderingClip || editWithoutReadyClip || renderRunning) {
    const m = renderingClip
      ? clipMoment(state, renderingClip)
      : editWithoutReadyClip
        ? state.moments.find((x) => x.id === editWithoutReadyClip.moment_id) ?? null
        : null;
    return {
      scope: "background",
      phase: "rendering",
      label: "Se randează…",
      detail: cleanRenderMsg || (editWithoutReadyClip ? `${editWithoutReadyClip.cuts.length} cadre pregătite` : ""),
      rawDetail: rawRenderMsg || undefined,
      moment: m,
    };
  }

  const editingMoment = state.moments.find(
    (m) => isEditableMoment(m) && !state.edits.some((e) => e.moment_id === m.id) && !state.clips.some((c) => c.moment_id === m.id),
  ) ?? null;
  if (editingMoment) {
    return {
      scope: "background",
      phase: "editing",
      label: "Se montează…",
      detail: momentTitle(editingMoment),
      moment: editingMoment,
    };
  }

  return null;
}

/** Indexul cadrului din montaj care acoperă poziția `offsetS` (în secunde de la începutul clipului). */
export function cutIndexAt(edit: Edit | null, offsetS: number | null): number | null {
  if (!edit || offsetS == null || !Number.isFinite(offsetS) || edit.cuts.length === 0) return null;
  const t = edit.clip_start_t + offsetS;
  for (let i = 0; i < edit.cuts.length; i++) {
    const c = edit.cuts[i];
    const isLast = i === edit.cuts.length - 1;
    if (t >= c.start_t - 0.02 && (isLast ? t <= c.end_t + 0.1 : t < c.end_t - 0.001)) {
      return i;
    }
  }
  if (t < edit.cuts[0].start_t) return 0;
  return edit.cuts.length - 1;
}

/** Toleranță de aliniere la măsuri (50 ms — acoperă rotunjirea la cadru 25/30 fps). */
export const BAR_TOLERANCE_S = 0.05;

/** Măsura (de la 1) în care cade timpul t, după primele bătăi tari; null fără ritm. */
export function barAt(beats: Beats | undefined, t: number, tempo?: number | null): number | null {
  if (beats && beats.downbeats.length > 0) {
    let n = 0;
    for (const d of beats.downbeats) { if (d <= t + BAR_TOLERANCE_S) n++; else break; }
    return Math.max(1, n);
  }
  const bpm = tempo ?? beats?.tempo_bpm;
  if (!bpm) return null;
  const origin = beats?.window.start_t ?? 0;
  return Math.max(1, Math.floor((t - origin + BAR_TOLERANCE_S) / (4 * 60 / bpm)) + 1);
}

/** Titlul unei faze: textul de sus, altfel subiectul, altfel felul ei. */
export function momentTitle(m: Moment | null, clip?: Clip | null): string {
  if (m) return m.top_text || m.subject || KIND_LABEL[m.kind] || m.kind;
  if (clip?.texts.top_text) return clip.texts.top_text;
  if (clip && clip.start_t != null) return "Clip la comandă";
  return "Fără fază";
}
