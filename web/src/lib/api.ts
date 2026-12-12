// Comenzile către server (contract §5). Erorile au corpul {error: {code, message}}.
import { serverUrl } from "@/store/state";
import type { Clip } from "@/lib/contract";

export function mediaUrl(path: string | null | undefined): string | null {
  if (!path) return null;
  return /^https?:/.test(path) ? path : serverUrl.replace(/\/$/, "") + path;
}

async function post<T>(path: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(serverUrl.replace(/\/$/, "") + path, {
      method: "POST",
      headers: { "content-type": "application/json" },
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

/** Marcaj „Asta!” pe laptop (ruta serverului vine la A6; 404/405 semnalează fallback local). */
export async function createMarker(body: { t: number; text: string }): Promise<{ ok: true } | { fallback: true }> {
  let res: Response;
  try {
    res = await fetch(serverUrl.replace(/\/$/, "") + "/api/markers", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error("Serverul nu răspunde.");
  }
  if (res.status === 404 || res.status === 405) return { fallback: true };
  if (res.ok) return { ok: true };
  const data = await res.json().catch(() => null);
  const msg = data?.error?.message as string | undefined;
  throw new Error(msg ?? `Eroare ${res.status}`);
}
