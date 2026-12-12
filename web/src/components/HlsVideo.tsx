// Video viu prin hls.js (STATE-A, A1: playerul nativ din Chrome cade la x4).
// La o eroare fatală (listă încă goală, server repornit) reîncearcă singur la 3 s.
import { useEffect, useRef, useState } from "react";
import Hls from "hls.js";

const RETRY_MS = 3000;

export function HlsVideo({ src, className, onState, onTime }: {
  src: string | null; className?: string;
  onState?: (s: "playing" | "failed") => void;
  /** poziția în listă (s de la primul segment), la ~0,5 s */
  onTime?: (t: number) => void;
}) {
  const ref = useRef<HTMLVideoElement>(null);
  const [attempt, setAttempt] = useState(0);
  const [failed, setFailed] = useState(false);
  const cb = useRef({ onState, onTime });
  cb.current = { onState, onTime };

  useEffect(() => {
    const video = ref.current;
    setFailed(false);
    if (!video || !src) return;
    let retry: ReturnType<typeof setTimeout> | undefined;
    const fail = () => {
      setFailed(true);
      cb.current.onState?.("failed");
      retry = setTimeout(() => setAttempt((n) => n + 1), RETRY_MS);
    };
    const ok = () => { setFailed(false); cb.current.onState?.("playing"); };
    const tick = setInterval(() => {
      if (video.readyState >= 2) cb.current.onTime?.(video.currentTime);
    }, 500);
    video.addEventListener("playing", ok);
    let hls: Hls | null = null;
    if (Hls.isSupported()) {
      hls = new Hls({ liveSyncDurationCount: 2, manifestLoadingMaxRetry: 2 });
      hls.on(Hls.Events.ERROR, (_e, data) => {
        if (!data.fatal) return;
        hls?.destroy();
        hls = null;
        fail();
      });
      hls.loadSource(src);
      hls.attachMedia(video);
    } else {
      video.src = src;
      video.addEventListener("error", fail, { once: true });
    }
    video.play().catch(() => { /* pornește când vin date */ });
    return () => {
      clearTimeout(retry);
      clearInterval(tick);
      video.removeEventListener("playing", ok);
      hls?.destroy();
    };
  }, [src, attempt]);

  if (!src) return null;
  // elementul rămâne montat cât reîncearcă; peste el stă mesajul monitorului
  return <video ref={ref} muted playsInline autoPlay className={className} style={failed ? { visibility: "hidden" } : undefined} />;
}
