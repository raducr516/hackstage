// Comenzile către server (contract §5). Erorile au corpul {error: {code, message}}.
import { serverUrl } from "@/store/state";
import type { ChatRequest, Clip, SubtitleCue } from "@/lib/contract";
import { getActivePhoneKey } from "@/lib/phoneLink";

function authHeaders(extra?: Record<string, string>): Record<string, string> {
  const key = getActivePhoneKey();
  if (!key) return extra ? { ...extra } : {};
  return { ...(extra ?? {}), "X-Grefier-Key": key };
}

export function isServerUrl(url: string): boolean {
  const base = serverUrl.replace(/\/$/, "");
  return url.startsWith(base + "/") || url === base;
}

export function mediaUrl(path: string | null | undefined): string | null {
  if (!path) return null;
  const isAbs = /^https?:/.test(path);
  const full = isAbs ? path : serverUrl.replace(/\/$/, "") + path;
  const key = getActivePhoneKey();
  if (!key || (isAbs && !isServerUrl(full))) return full;
  const sep = full.includes("?") ? "&" : "?";
  return `${full}${sep}k=${encodeURIComponent(key)}`;
}

async function post<T>(path: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(serverUrl.replace(/\/$/, "") + path, {
      method: "POST",
      headers: authHeaders({ "content-type": "application/json" }),
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error("Serverul nu răspunde.");
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const msg = data?.error?.message as string | undefined;
    throw new Error(msg ?? `Eroare ${res.status}`);
  }
  return data as T;
}

export const approveClip = (id: string) => post<Clip>(`/api/clips/${id}/approve`);
export const rejectClip = (id: string) => post<Clip>(`/api/clips/${id}/reject`);

export interface ClipRequested { clip_id: string; source_id: string; start_t: number; end_t: number; status: "rendering" }
/** Clipul la comandă (contract 0.3.0): fără corp = ultimele 20 s din arhiva primei surse cu imagine. */
export const cutClip = (body: { source_id?: string; length_s?: number } = {}) => post<ClipRequested>("/api/clips", body);

export interface MarkerAccepted { ok: true; marker_id: string; t: number }

/** Marcaj „Asta!” pe laptop (contract 0.7.0: POST /api/markers {t?, note?} -> 202 {marker_id, t}). */
export async function createMarker(
  body: { t?: number; note?: string },
  signal?: AbortSignal,
): Promise<MarkerAccepted | { fallback: true }> {
  let res: Response;
  try {
    res = await fetch(serverUrl.replace(/\/$/, "") + "/api/markers", {
      method: "POST",
      headers: authHeaders({ "content-type": "application/json" }),
      body: JSON.stringify(body),
      signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new Error("Serverul nu răspunde.");
  }
  if (res.status === 404 || res.status === 405) return { fallback: true };
  const data = await res.json().catch(() => null);
  if (res.ok) {
    return {
      ok: true,
      marker_id: typeof data?.marker_id === "string" ? data.marker_id : "",
      t: typeof data?.t === "number" ? data.t : (body.t ?? 0),
    };
  }
  const msg = data?.error?.message as string | undefined;
  throw new Error(msg ?? `Eroare ${res.status}`);
}

export interface ChatAccepted { ok: true; request: ChatRequest }

/** Trimite o cerere de chat din telefon (ruta serverului vine la A11; 404/405 -> fallback local). */
export async function sendChat(
  body: { text: string; clip_id?: string | null; moment_id?: string | null },
  signal?: AbortSignal,
): Promise<ChatAccepted | { fallback: true }> {
  let res: Response;
  try {
    res = await fetch(serverUrl.replace(/\/$/, "") + "/api/chat", {
      method: "POST",
      headers: authHeaders({ "content-type": "application/json" }),
      body: JSON.stringify(body),
      signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new Error("Serverul nu răspunde.");
  }
  if (res.status === 404 || res.status === 405) return { fallback: true };
  const data = await res.json().catch(() => null);
  if (res.ok) {
    const raw = (data?.request ?? data) as Partial<ChatRequest> | null;
    const req: ChatRequest = {
      id: typeof raw?.id === "string" && raw.id
        ? raw.id
        : typeof data?.request_id === "string" && data.request_id
          ? data.request_id
          : `chat-srv-${Date.now()}`,
      text: typeof raw?.text === "string" ? raw.text : body.text,
      clip_id: raw?.clip_id ?? body.clip_id ?? null,
      moment_id: raw?.moment_id ?? body.moment_id ?? null,
      created_at: typeof raw?.created_at === "string" ? raw.created_at : new Date().toISOString(),
    };
    return { ok: true, request: req };
  }
  const msg = data?.error?.message as string | undefined;
  throw new Error(msg ?? `Eroare ${res.status}`);
}

export interface ClipTextsPayload {
  top_text: string;
  name_band: string;
  post_text: string;
  style_id: string;
  subtitles: SubtitleCue[];
}

export interface ClipUpdateAccepted {
  ok: true;
  clip?: Clip;
}

function extractClip(data: unknown): Clip | undefined {
  if (!data || typeof data !== "object") return undefined;
  const obj = data as Record<string, unknown>;
  const cand = (obj.clip && typeof obj.clip === "object" ? obj.clip : obj) as Record<string, unknown>;
  if (typeof cand.id === "string" && cand.texts && typeof cand.texts === "object") {
    return cand as unknown as Clip;
  }
  return undefined;
}

/** Aplică textele și subtitrările unui clip (A10: POST /api/clips/<id>/texts; 404/405 -> fallback local). */
export async function updateClipTexts(
  id: string,
  body: ClipTextsPayload,
  signal?: AbortSignal,
): Promise<ClipUpdateAccepted | { fallback: true }> {
  let res: Response;
  try {
    res = await fetch(serverUrl.replace(/\/$/, "") + `/api/clips/${encodeURIComponent(id)}/texts`, {
      method: "POST",
      headers: authHeaders({ "content-type": "application/json" }),
      body: JSON.stringify(body),
      signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new Error("Serverul nu răspunde.");
  }
  if (res.status === 404 || res.status === 405) return { fallback: true };
  const data = await res.json().catch(() => null);
  if (res.ok) return { ok: true, clip: extractClip(data) };
  const msg = data?.error?.message as string | undefined;
  throw new Error(msg ?? `Eroare ${res.status}`);
}

/** Schimbă stilul unui clip (A10: POST /api/clips/<id>/style; 404/405 -> fallback local). */
export async function updateClipStyle(
  id: string,
  styleId: string,
  signal?: AbortSignal,
): Promise<ClipUpdateAccepted | { fallback: true }> {
  let res: Response;
  try {
    res = await fetch(serverUrl.replace(/\/$/, "") + `/api/clips/${encodeURIComponent(id)}/style`, {
      method: "POST",
      headers: authHeaders({ "content-type": "application/json" }),
      body: JSON.stringify({ style_id: styleId }),
      signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new Error("Serverul nu răspunde.");
  }
  if (res.status === 404 || res.status === 405) return { fallback: true };
  const data = await res.json().catch(() => null);
  if (res.ok) return { ok: true, clip: extractClip(data) };
  const msg = data?.error?.message as string | undefined;
  throw new Error(msg ?? `Eroare ${res.status}`);
}
