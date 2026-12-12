import { useEffect, useRef, useState } from "react";
import { useGreffier } from "@/store/state";
import { createUpload, uploadFileBytes } from "./api";
import type { Angle, UploadOrigin } from "./contract";
import { defaultNameFromFile, formatBytes } from "./uploads";

export function useUpload(origin: UploadOrigin) {
  const activeId = useGreffier((s) => s.activeUploadId);
  const [progress, setProgress] = useState<{ loaded: number; total: number } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const controller = useRef<AbortController | null>(null);

  useEffect(() => {
    const unsubscribe = useGreffier.subscribe((next, prev) => {
      // Un PUT întârziat nu trebuie să readucă o încărcare închisă prin WebSocket.
      if (prev.activeUploadId && !next.activeUploadId) {
        controller.current?.abort();
        setError(null);
      }
    });
    return () => {
      unsubscribe();
      controller.current?.abort();
    };
  }, []);

  function reset() {
    useGreffier.setState({ activeUploadId: null });
    setError(null);
  }

  async function send(file: File, name: string, angle: Angle = "unknown") {
    if (controller.current) return;
    reset();
    const ctrl = new AbortController();
    controller.current = ctrl;
    setProgress({ loaded: 0, total: file.size });
    try {
      const accepted = await createUpload({
        origin, file_name: file.name, bytes_total: file.size,
        name: name.trim() || defaultNameFromFile(file.name) || file.name,
        angle, rights: "own",
      }, ctrl.signal);
      useGreffier.setState({ activeUploadId: accepted.upload_id });
      if (file.size > accepted.max_bytes) {
        throw new Error(`Fișierul depășește limita de ${formatBytes(accepted.max_bytes)}.`);
      }
      const uploaded = await uploadFileBytes(
        accepted.put_url, file, (loaded, total) => setProgress({ loaded, total }),
        ctrl.signal, accepted.upload_id,
      );
      if (ctrl.signal.aborted) return;
      const { state, apply } = useGreffier.getState();
      apply({ type: "upload.updated", seq: -1, t: state?.clock.now_t ?? 0, data: uploaded });
    } catch (err) {
      if (!ctrl.signal.aborted) setError(err instanceof Error ? err.message : "Nu am putut trimite fișierul.");
    } finally {
      controller.current = null;
      setProgress(null);
    }
  }

  return { activeId, progress, submitting: !!progress, error, send, reset };
}
