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
