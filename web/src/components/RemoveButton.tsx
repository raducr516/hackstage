import { useState } from "react";
import { Trash2, X } from "lucide-react";
import { removeSource, removeUpload } from "@/lib/api";
import { useGreffier } from "@/store/state";

type Target = { source: { id: string; name: string } } | { uploadId: string };

export function RemoveButton(props: Target) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const source = "source" in props ? props.source : null;

  async function remove() {
    if (pending) return;
    if (source && !window.confirm(`Scoți camera „${source.name}” din montaj? Clipurile deja făcute rămân.`)) return;
    setPending(true);
    setError("");
    const start = useGreffier.getState().state?.clock.started_at;
    try {
      const event = "source" in props
        ? { type: "source.removed", data: await removeSource(props.source.id) }
        : { type: "upload.removed", data: await removeUpload(props.uploadId) };
      const { state, apply } = useGreffier.getState();
      if (state && state.clock.started_at === start) {
        apply({ ...event, seq: -1, t: state.clock.now_t });
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="flex flex-col items-start gap-1">
      <button type="button" disabled={pending} onClick={() => void remove()}
        className="flex items-center gap-1.5 rounded px-2 py-1 text-sm font-semibold text-bad hover:bg-bad/10 disabled:opacity-50">
        {source ? <Trash2 className="size-4" /> : <X className="size-4" />}
        {source ? "Scoate camera" : "Închide încărcarea"}
      </button>
      {error && <span role="alert" className="text-sm text-bad">{error}</span>}
    </div>
  );
}
