// Comenzile către server (contract §5). Erorile au corpul {error: {code, message}}.
import { serverUrl } from "@/store/state";
import type {
  ChatRequest, Clip, CostMode, ProfileRules, SubtitleCue, Upload, UploadAccepted, UploadRequest,
} from "@/lib/contract";
import { getActivePhoneKey } from "@/lib/phoneLink";

function authHeaders(extra?: Record<string, string>): Record<string, string> {
  const key = getActivePhoneKey();
  if (!key) return extra ? { ...extra } : {};
  return { ...(extra ?? {}), "X-Greffier-Key": key };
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

async function request<T>(method: "POST" | "DELETE", path: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(serverUrl.replace(/\/$/, "") + path, {
      method,
      headers: authHeaders({ "content-type": "application/json" }),
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error("Serverul nu răspunde.");
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const msg = data?.error?.message as string | undefined;
    if (method === "DELETE" && res.status === 404 && !msg) {
      throw new Error("Camera sau încărcarea nu a fost găsită.");
    }
    throw new Error(msg ?? `Eroare ${res.status}`);
  }
  return data as T;
}

const post = <T>(path: string, body?: unknown) => request<T>("POST", path, body);

export const removeSource = (id: string) =>
  request<{ source_id: string }>("DELETE", `/api/sources/${encodeURIComponent(id)}`);
export const removeUpload = (id: string) =>
  request<{ upload_id: string }>("DELETE", `/api/uploads/${encodeURIComponent(id)}`);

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
  subtitles: SubtitleCue[];
}

/** Rezultatul unei corecturi trimise la A10:
 *  - `accepted`: serverul a primit cererea (2xx); clipul e corectat abia la `clip.updated` pe WebSocket;
 *  - `local`: ruta lipsește încă (404 fără `error.code = not_found`, sau 405); modificarea rămâne doar aici.
 *  `404` cu `error.code = not_found` înseamnă clip inexistent și aruncă eroare. */
export type ClipUpdateResult = { kind: "accepted" } | { kind: "local" };

/** Citește corpul JSON; o anulare în timpul citirii se propagă, nu devine „corp gol”. */
async function readJson(res: Response, signal?: AbortSignal): Promise<unknown> {
  try {
    const data: unknown = await res.json();
    if (signal?.aborted) throw signal.reason ?? new DOMException("Aborted", "AbortError");
    return data;
  } catch (err) {
    if (signal?.aborted) throw signal.reason ?? new DOMException("Aborted", "AbortError");
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    return null;
  }
}

function errorBody(data: unknown): { code?: string; message?: string } {
  const e = (data as { error?: { code?: unknown; message?: unknown } } | null)?.error;
  return {
    code: typeof e?.code === "string" ? e.code : undefined,
    message: typeof e?.message === "string" ? e.message : undefined,
  };
}

async function postClipUpdate(path: string, body: unknown, signal?: AbortSignal): Promise<ClipUpdateResult> {
  let res: Response;
  try {
    res = await fetch(serverUrl.replace(/\/$/, "") + path, {
      method: "POST",
      headers: authHeaders({ "content-type": "application/json" }),
      body: JSON.stringify(body),
      signal,
    });
  } catch (err) {
    if (signal?.aborted || (err instanceof DOMException && err.name === "AbortError")) {
      throw signal?.reason ?? err;
    }
    throw new Error("Serverul nu răspunde.");
  }
  const data = await readJson(res, signal);
  if (res.ok) return { kind: "accepted" };
  const err = errorBody(data);
  if (res.status === 404) {
    if (err.code === "not_found") throw new Error("Clipul nu mai există pe server.");
    return { kind: "local" };
  }
  if (res.status === 405) return { kind: "local" };
  throw new Error(err.message ?? `Eroare ${res.status}`);
}

/** Aplică textele și subtitrările unui clip (propunere A10: POST /api/clips/<id>/texts). */
export const updateClipTexts = (id: string, body: ClipTextsPayload, signal?: AbortSignal) =>
  postClipUpdate(`/api/clips/${encodeURIComponent(id)}/texts`, body, signal);

/** Schimbă stilul unui clip (propunere A10: POST /api/clips/<id>/style). */
export const updateClipStyle = (id: string, styleId: string, signal?: AbortSignal) =>
  postClipUpdate(`/api/clips/${encodeURIComponent(id)}/style`, { style_id: styleId }, signal);

/** Pornește o încărcare nouă (contract 0.12.0 §10: POST /api/uploads).
 *  Fără succes fictiv când ruta lipsește: 404/405 aruncă o eroare clară în română. */
export async function createUpload(body: UploadRequest, signal?: AbortSignal): Promise<UploadAccepted> {
  let res: Response;
  try {
    res = await fetch(serverUrl.replace(/\/$/, "") + "/api/uploads", {
      method: "POST",
      headers: authHeaders({ "content-type": "application/json" }),
      body: JSON.stringify(body),
      signal,
    });
  } catch (err) {
    if (signal?.aborted || (err instanceof DOMException && err.name === "AbortError")) {
      throw signal?.reason ?? err;
    }
    throw new Error("Serverul nu răspunde.");
  }
  const data = await readJson(res, signal);
  if (res.ok && data && typeof data === "object") {
    const rec = data as Partial<UploadAccepted>;
    if (typeof rec.upload_id === "string" && typeof rec.put_url === "string") {
      validateUploadPutUrl(rec.put_url, rec.upload_id);
      return {
        upload_id: rec.upload_id,
        put_url: rec.put_url,
        max_bytes: typeof rec.max_bytes === "number" ? rec.max_bytes : 4 * 1024 * 1024 * 1024,
      };
    }
  }
  const err = errorBody(data);
  if (res.status === 404 || res.status === 405) {
    throw new Error("Trimiterea de filmări și unghiuri noi nu este pornită încă pe server.");
  }
  if (res.status === 413) {
    throw new Error(err.message ?? "Fișierul este prea mare pentru limita acceptată de server.");
  }
  if (res.status === 409) {
    throw new Error(err.message ?? "Nu rulează nicio seară în care să fie adăugat unghiul.");
  }
  throw new Error(err.message ?? "Serverul a refuzat cererea de încărcare.");
}

/** Validează că `put_url` rămâne pe originea serverului și exact pe `/api/uploads/<id>/file` (fără redirect extern). */
export function validateUploadPutUrl(putUrl: string, uploadId?: string): string {
  const baseHref = typeof window !== "undefined"
    ? new URL(serverUrl, window.location.origin).href
    : new URL(serverUrl, "http://127.0.0.1:8701").href;
  const base = new URL(baseHref);
  let resolved: URL;
  try {
    resolved = new URL(putUrl, base);
  } catch {
    throw new Error("Adresa de încărcare primită de la server nu este validă.");
  }
  if (resolved.origin !== base.origin || resolved.search !== "" || resolved.hash !== "") {
    throw new Error("Adresa de încărcare nu aparține serverului Greffier și a fost blocată.");
  }
  if (uploadId !== undefined) {
    if (!uploadId || uploadId.includes("/") || uploadId.includes("..")) {
      throw new Error("Identificatorul încărcării nu este valid.");
    }
    const expectedPath = `/api/uploads/${encodeURIComponent(uploadId)}/file`;
    if (resolved.pathname !== expectedPath) {
      throw new Error("Ruta de încărcare nu corespunde încărcării cerute și a fost blocată.");
    }
  } else if (!/^\/api\/uploads\/[^/]+\/file$/.test(resolved.pathname)) {
    throw new Error("Ruta de încărcare nu este permisă și a fost blocată.");
  }
  return resolved.href;
}

/** Trimite octeții fișierului video (contract 0.12.0 §10: PUT /api/uploads/<id>/file). */
export function uploadFileBytes(
  putUrl: string,
  file: Blob,
  onProgress?: (loaded: number, total: number) => void,
  signal?: AbortSignal,
  uploadId?: string,
): Promise<Upload> {
  let fullUrl: string;
  try {
    fullUrl = validateUploadPutUrl(putUrl, uploadId);
  } catch (err) {
    return Promise.reject(err instanceof Error ? err : new Error("Adresa de încărcare a fost blocată."));
  }
  return new Promise<Upload>((resolve, reject) => {
    if (signal?.aborted) {
      reject(signal.reason ?? new DOMException("Aborted", "AbortError"));
      return;
    }
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", fullUrl, true);
    const headers = authHeaders({ "content-type": "application/octet-stream" });
    for (const [k, v] of Object.entries(headers)) xhr.setRequestHeader(k, v);

    const onAbort = () => {
      xhr.abort();
      reject(signal?.reason ?? new DOMException("Aborted", "AbortError"));
    };
    signal?.addEventListener("abort", onAbort, { once: true });

    xhr.upload.onprogress = (ev) => {
      if (onProgress) onProgress(ev.loaded, ev.lengthComputable ? ev.total : file.size);
    };
    xhr.onerror = () => {
      signal?.removeEventListener("abort", onAbort);
      reject(new Error("Legătura s-a întrerupt în timpul trimiterii fișierului."));
    };
    xhr.onload = () => {
      signal?.removeEventListener("abort", onAbort);
      let parsed: unknown = null;
      try {
        parsed = xhr.responseText ? JSON.parse(xhr.responseText) : null;
      } catch {
        parsed = null;
      }
      if (xhr.status >= 200 && xhr.status < 300 && parsed && typeof parsed === "object") {
        resolve(parsed as Upload);
        return;
      }
      const err = errorBody(parsed);
      if (xhr.status === 404 || xhr.status === 405) {
        reject(new Error(err.message ?? "Trimiterea fișierului nu este pornită încă pe server."));
        return;
      }
      if (xhr.status === 413) {
        reject(new Error(err.message ?? "Fișierul depășește limita de mărime a serverului."));
        return;
      }
      if (xhr.status === 409) {
        reject(new Error(err.message ?? "Fișierul a fost deja primit sau încărcarea a fost închisă."));
        return;
      }
      reject(new Error(err.message ?? "Fișierul nu a putut fi primit de server."));
    };
    xhr.send(file);
  });
}

export type SettingsApplyResult =
  | { kind: "applied" }
  | { kind: "unsupported"; message: string };

async function postSettings(
  path: string,
  body: unknown,
  unsupportedMessage: string,
  signal?: AbortSignal,
): Promise<SettingsApplyResult> {
  let res: Response;
  try {
    res = await fetch(serverUrl.replace(/\/$/, "") + path, {
      method: "POST",
      headers: authHeaders({ "content-type": "application/json" }),
      body: JSON.stringify(body),
      signal,
    });
  } catch (err) {
    if (signal?.aborted || (err instanceof DOMException && err.name === "AbortError")) {
      throw signal?.reason ?? err;
    }
    throw new Error("Serverul nu răspunde.");
  }
  const data = await readJson(res, signal);
  if (res.ok) return { kind: "applied" };
  const err = errorBody(data);
  if (res.status === 404 || res.status === 405) {
    return { kind: "unsupported", message: unsupportedMessage };
  }
  throw new Error(err.message ?? "Serverul a respins modificarea.");
}

/** Aplică profilul și stilul pe server (rută planificată; fără aplicare falsă când serverul nu o acceptă). */
export const applyProfileSettings = (
  profileId: string,
  body: { rules: ProfileRules; style_id?: string | null },
  signal?: AbortSignal,
) =>
  postSettings(
    `/api/profiles/${encodeURIComponent(profileId)}`,
    body,
    "Serverul nu permite încă schimbarea profilului din interfață. Valorile active ale motorului rămân neschimbate.",
    signal,
  );

/** Aplică plafonul și modul de cost pe server (rută planificată; fără aplicare falsă când serverul nu o acceptă). */
export const applyCostSettings = (
  body: { mode: CostMode; cap_total_usd: number; cap_hour_usd: number },
  signal?: AbortSignal,
) =>
  postSettings(
    "/api/cost",
    body,
    "Serverul nu permite încă schimbarea modului sau a plafonului de cost din interfață. Valorile active ale motorului rămân neschimbate.",
    signal,
  );
