import { useCallback, useState } from "react";
import { VideoOff } from "lucide-react";
import { useGrefier } from "@/store/state";
import { PanelFrame } from "@/components/PanelFrame";
import { HlsVideo } from "@/components/HlsVideo";
import { mediaUrl } from "@/lib/api";
import { ANGLE_LABEL, RIGHTS_SHORT } from "@/lib/derive";
import { num, wallClock } from "@/lib/format";
import type { Source, SyncState } from "@/lib/contract";
import { cn } from "@/lib/utils";

const NO_SOURCES: Source[] = [];

const SYNC: Record<SyncState, { label: string; cls: string }> = {
  locked: { label: "prinsă", cls: "bg-ok/15 text-ok" },
  searching: { label: "caută", cls: "bg-warn/15 text-warn" },
  lost: { label: "pierdută", cls: "bg-bad/15 text-bad" },
};

const CAPTURE_DOWN: Record<string, string> = {
  idle: "nepornită", starting: "pornește", ended: "încheiată", failed: "căzută", refused: "refuzată",
};

function signedSeconds(x: number): string {
  return `${x > 0 ? "+" : x < 0 ? "−" : "±"}${num(Math.abs(x), 2)} s`;
}

function Monitor({ src, frameTime }: { src: Source; frameTime: string | null }) {
  const [live, setLive] = useState(false);
  const onState = useCallback((s: "playing" | "failed") => setLive(s === "playing"), []);
  const sync = SYNC[src.sync_state];
  const down = src.capture_state !== "running" ? CAPTURE_DOWN[src.capture_state] : null;

  return (
    <article data-testid={`monitor-${src.id}`} className="flex min-w-0 flex-col gap-1.5">
      <div className="relative aspect-video overflow-hidden rounded-sm bg-black ring-1 ring-rule">
        <HlsVideo src={src.capture_state === "running" ? mediaUrl(src.proxy_url) : null}
          onState={onState} className="absolute inset-0 size-full object-cover" />
        {!live && (
          <div data-overlay className="absolute inset-0 flex flex-col items-center justify-center gap-1 text-ink-muted">
            <VideoOff className="size-5" />
            <span className="text-sm">{down ? `Captură ${down}` : "Fără imagine încă"}</span>
          </div>
        )}
        <span data-overlay className="absolute left-1.5 top-1.5 rounded-sm bg-black/70 px-1.5 py-0.5 text-xs font-semibold text-ink-soft">
          {ANGLE_LABEL[src.angle]}
        </span>
        {frameTime && (
          <span data-overlay data-testid="frame-time" title="Ora cadrului" className="tabular absolute bottom-1.5 right-1.5 rounded-sm bg-black/70 px-1.5 py-0.5 text-sm font-semibold text-ink">
            {frameTime}
          </span>
        )}
      </div>
      <div className="flex min-w-0 items-center gap-2">
        <span className="truncate font-semibold text-ink" title={src.name}>{src.name}</span>
        <span data-testid="sync-badge" title={`Sincronizarea: raportul vârfului ${num(src.sync_confidence, 1)}`}
          className={cn("ml-auto shrink-0 rounded-sm px-1.5 py-0.5 text-xs font-bold", sync.cls)}>
          {sync.label}
        </span>
      </div>
      <div className="tabular flex min-w-0 items-center gap-2 text-sm text-ink-muted">
        <span title="Decalajul față de ceasul serii" className="shrink-0 text-ink-soft">{signedSeconds(src.offset_s)}</span>
        <span className="shrink-0">· raport {num(src.sync_confidence, 1)}</span>
        <span title={src.rights === "organizer_preview" ? "Material organizator: doar previzualizare, fără descărcare" : undefined}
          className={cn("ml-auto truncate", src.rights === "organizer_preview" ? "text-warn" : "")}>
          {RIGHTS_SHORT[src.rights]}
        </span>
      </div>
      {src.message && <p className="text-sm text-warn">{src.message}</p>}
    </article>
  );
}

export function SourcesPanel() {
  const sources = useGrefier((s) => s.state?.sources) ?? NO_SOURCES;
  const clock = useGrefier((s) => s.state?.clock);
  const frameTime = clock ? wallClock(clock.started_at, clock.now_t) : null;
  const locked = sources.filter((s) => s.sync_state === "locked").length;

  return (
    <PanelFrame testId="panel-sources" title="Surse sincronizate"
      aside={<span className="tabular">{locked} din {sources.length} prinse</span>}>
      {sources.length === 0 ? (
        <p className="p-4 text-ink-muted">Nicio sursă. Pornește o seară dintr-un preset.</p>
      ) : (
        <div className="grid gap-x-3 gap-y-4 p-3 [grid-template-columns:repeat(auto-fill,minmax(200px,1fr))]">
          {sources.map((s) => <Monitor key={s.id} src={s} frameTime={frameTime} />)}
        </div>
      )}
    </PanelFrame>
  );
}
