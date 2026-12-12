// Video viu prin hls.js (STATE-A, A1: playerul nativ din Chrome cade la x4).
import { useEffect, useRef, useState } from "react";
import Hls from "hls.js";

export function HlsVideo({ src, className, onState }: {
  src: string | null; className?: string; onState?: (s: "playing" | "failed") => void;
}) {
  const ref = useRef<HTMLVideoElement>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const video = ref.current;
    setFailed(false);
    if (!video || !src) return;
    const fail = () => { setFailed(true); onState?.("failed"); };
    const ok = () => onState?.("playing");
    video.addEventListener("playing", ok);
    let hls: Hls | null = null;
    if (Hls.isSupported()) {
      hls = new Hls({ liveSyncDurationCount: 2, manifestLoadingMaxRetry: 2 });
      hls.on(Hls.Events.ERROR, (_e, data) => { if (data.fatal) fail(); });
      hls.loadSource(src);
      hls.attachMedia(video);
    } else {
      video.src = src;
      video.addEventListener("error", fail, { once: true });
    }
    video.play().catch(() => { /* pornește când vin date */ });
    return () => { video.removeEventListener("playing", ok); hls?.destroy(); };
  }, [src, onState]);

  if (!src || failed) return null;
  return <video ref={ref} muted playsInline autoPlay className={className} />;
}
