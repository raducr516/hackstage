// Legătura cu serverul: /ws, cu reconectare. La reconectare vine din nou `hello`.
import { serverUrl, useGreffier } from "@/store/state";
import type { GreffierEvent } from "@/lib/contract";
import { getActivePhoneKey } from "@/lib/phoneLink";

export function wsUrl(base = serverUrl, key: string | null = getActivePhoneKey()): string {
  const wsBase = base.replace(/^http/, "ws").replace(/\/$/, "") + "/ws";
  if (!key) return wsBase;
  return `${wsBase}?k=${encodeURIComponent(key)}`;
}

let activeReconnect: (() => void) | null = null;

/** Forțează o reconectare imediată la server (folosit de butonul „Reîncearcă acum” din bara de stare). */
export function reconnectNow(): void {
  activeReconnect?.();
}

export function connect(key?: string | null): () => void {
  let ws: WebSocket | null = null;
  let stopped = false;
  let retry: ReturnType<typeof setTimeout> | undefined;
  const { setLink, apply } = useGreffier.getState();

  const open = () => {
    clearTimeout(retry);
    retry = undefined;
    setLink("connecting");
    const effectiveKey = key === undefined ? getActivePhoneKey() : key;
    ws = new WebSocket(wsUrl(serverUrl, effectiveKey));
    ws.onopen = () => setLink("open");
    ws.onmessage = (m) => {
      try { apply(JSON.parse(m.data) as GreffierEvent); } catch { /* mesaj stricat: îl ignorăm */ }
    };
    ws.onclose = () => {
      if (stopped) return;
      setLink("closed", `Serverul nu răspunde (${serverUrl}). Reîncerc…`);
      retry = setTimeout(open, 1500);
    };
  };
  const forceReconnect = () => {
    if (stopped) return;
    clearTimeout(retry);
    retry = undefined;
    if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
      ws.onclose = null;
      ws.close();
    }
    open();
  };
  activeReconnect = forceReconnect;
  open();
  return () => {
    stopped = true;
    clearTimeout(retry);
    if (activeReconnect === forceReconnect) activeReconnect = null;
    ws?.close();
  };
}
