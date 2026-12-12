// Legătura cu serverul: /ws, cu reconectare. La reconectare vine din nou `hello`.
import { serverUrl, useGrefier } from "@/store/state";
import type { GrefierEvent } from "@/lib/contract";

export function wsUrl(base = serverUrl): string {
  return base.replace(/^http/, "ws").replace(/\/$/, "") + "/ws";
}

export function connect(): () => void {
  let ws: WebSocket | null = null;
  let stopped = false;
  let retry: ReturnType<typeof setTimeout> | undefined;
  const { setLink, apply } = useGrefier.getState();

  const open = () => {
    setLink("connecting");
    ws = new WebSocket(wsUrl());
    ws.onopen = () => setLink("open");
    ws.onmessage = (m) => {
      try { apply(JSON.parse(m.data) as GrefierEvent); } catch { /* mesaj stricat: îl ignorăm */ }
    };
    ws.onclose = () => {
      if (stopped) return;
      setLink("closed", `Serverul nu răspunde (${serverUrl}). Reîncerc…`);
      retry = setTimeout(open, 1500);
    };
  };
  open();
  return () => { stopped = true; clearTimeout(retry); ws?.close(); };
}
