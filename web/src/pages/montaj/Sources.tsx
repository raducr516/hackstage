import { useCallback, useEffect, useMemo, useState } from "react";
import { Scissors, VideoOff } from "lucide-react";
import { useGrefier } from "@/store/state";
import { PanelFrame } from "@/components/PanelFrame";
import { HlsVideo } from "@/components/HlsVideo";
import { cutClip, mediaUrl } from "@/lib/api";
import { ANGLE_LABEL, RIGHTS_SHORT } from "@/lib/derive";
import { num, wallClock } from "@/lib/format";
import type { Segment, Source, SyncState } from "@/lib/contract";
import { cn } from "@/lib/utils";

const NO_SOURCES: Source[] = [];
const NO_SEGMENTS: Segment[] = [];
/** stările în care lista HLS are ce reda: în curs sau încheiată (rămâne ultimul cadru) */
const PLAYABLE = new Set(["running", "ended"]);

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

/** Copia mică a sursei pe ceasul serii: primul și ultimul segment `proxy`. */
function proxySpan(segments: Segment[], id: string): { first: number; last: number } | null {
  let first = Infinity, last = -Infinity;
  for (const g of segments) {
    if (g.source_id !== id || g.track !== "proxy") continue;
    if (g.start_t < first) first = g.start_t;
    if (g.end_t > last) last = g.end_t;
  }
  return first === Infinity ? null : { first, last };
}

function Monitor({ src, span, startedAt, example }: {
  src: Source; span: { first: number; last: number } | null; startedAt: string | null; example: boolean;
}) {
  const [live, setLive] = useState(false);
  const [pos, setPos] = useState<number | null>(null);
  const onState = useCallback((s: "playing" | "failed") => setLive(s === "playing"), []);
  const sync = src.sync_reference ? { label: "referință", cls: "bg-ok/15 text-ok" } : SYNC[src.sync_state];
  const down = src.capture_state !== "running" ? CAPTURE_DOWN[src.capture_state] : null;
  // sursa doar de sunet (mixul) n-are copie mică; după verificarea de pornire n-are lățime
  const audioOnly = PLAYABLE.has(src.capture_state) && !src.width;
  // modul exemplu n-are copii mici (fixtures/ n-are video)
  const url = !example && PLAYABLE.has(src.capture_state) && !audioOnly ? mediaUrl(src.proxy_url) : null;
  useEffect(() => { if (!url) setLive(false); }, [url]);
  // hls.js pune primul segment al listei la 0, deci cadrul arătat e la first + poziție;
  // fără imagine, sursa încheiată își arată ora ultimului cadru
  const frameT = span ? (live && pos !== null ? span.first + pos : src.capture_state === "ended" ? span.last : null) : null;
  const frameTime = startedAt && frameT !== null ? wallClock(startedAt, frameT) : null;
  const syncTitle = src.sync_reference
    ? "Referința: sunetul acestei surse e ceasul serii"
    : `Sincronizarea: ${sync.label}, decalaj ${signedSeconds(src.offset_s)}, raportul vârfului ${num(src.sync_confidence, 1)}`;

  return (
    <article data-testid={`monitor-${src.id}`} className="flex min-w-0 flex-col gap-1.5">
      <div className="relative aspect-video overflow-hidden rounded-sm bg-black ring-1 ring-rule">
        <HlsVideo src={url} onState={onState} onTime={setPos} className="absolute inset-0 size-full object-cover" />
        {!live && (
          <div data-overlay className="absolute inset-0 flex flex-col items-center justify-center gap-1 text-ink-muted">
            <VideoOff className="size-5" />
            <span className="text-sm">{audioOnly ? "Doar sunet" : down ? `Captură ${down}` : url ? "Se încarcă imaginea…" : "Fără imagine încă"}</span>
          </div>
        )}
        <span data-overlay className="absolute left-1.5 top-1.5 rounded-sm bg-black/70 px-1.5 py-0.5 text-xs font-semibold text-ink-soft">
          {ANGLE_LABEL[src.angle]}
        </span>
        {frameTime && (
          <span data-overlay data-testid="frame-time" title={live ? "Ora cadrului" : "Ora ultimului cadru"} className="tabular absolute bottom-1.5 right-1.5 rounded-sm bg-black/70 px-1.5 py-0.5 text-sm font-semibold text-ink">
            {frameTime}
          </span>
        )}
      </div>
      <div className="flex min-w-0 items-center gap-2">
        <span className="truncate font-semibold text-ink" title={src.name}>{src.name}</span>
        <span data-testid="sync-badge" title={syncTitle}
          className={cn("tabular ml-auto shrink-0 rounded-sm px-1.5 py-0.5 text-xs font-bold", sync.cls)}>
          {sync.label}{!src.sync_reference && src.sync_state === "locked" && ` ${signedSeconds(src.offset_s)}`}
        </span>
      </div>
      <div className="tabular flex min-w-0 items-center gap-2 text-sm text-ink-muted">
        <span data-testid="offset" title="Decalajul față de ceasul serii" className="shrink-0 text-ink-soft">{signedSeconds(src.offset_s)}</span>
        {!src.sync_reference && (
          <span className="shrink-0">· raport {src.sync_confidence > 0 ? num(src.sync_confidence, 1) : "–"}</span>
        )}
        <span title={src.rights === "organizer_preview" ? "Material organizator: doar previzualizare, fără descărcare" : undefined}
          className={cn("ml-auto truncate", src.rights === "organizer_preview" ? "text-warn" : "")}>
          {RIGHTS_SHORT[src.rights]}
        </span>
      </div>
      {src.message && <p className="text-sm text-warn">{src.message}</p>}
    </article>
  );
}

/** „Taie ultimele 20 s”: clipul la comandă; clipul nou trece în Program când apare în coadă. */
function CutButton() {
  const example = useGrefier((s) => s.state?.clock.mode === "example");
  const clips = useGrefier((s) => s.state?.clips);
  const selectClip = useGrefier((s) => s.selectClip);
  const [pending, setPending] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const arrived = !!pending && !!clips?.some((c) => c.id === pending);

  useEffect(() => {
    if (!arrived) return;
    setPending(null);
    setNote(null);
  }, [arrived]);

  const cut = async () => {
    if (example) { setNote("Doar pe serverul live"); return; }
    setNote(null);
    try {
      const r = await cutClip();
      setPending(r.clip_id);
      selectClip(r.clip_id);
      setNote(`Se randează ${r.clip_id}…`);
    } catch (e) {
      setNote((e as Error).message);
    }
  };

  return (
    <span className="flex min-w-0 items-center gap-2">
      {note && <span data-testid="cut-note" title={note} className="truncate text-warn">{note}</span>}
      <button type="button" data-testid="cut-last" onClick={() => void cut()} disabled={!!pending}
        title="Clip la comandă din ultimele 20 de secunde ale primei surse cu imagine"
        className="flex shrink-0 items-center gap-1.5 rounded bg-accent px-2 py-0.5 text-sm font-bold text-accent-ink hover:brightness-110 disabled:opacity-50">
        <Scissors className="size-3.5" />
        Taie ultimele 20 s
      </button>
    </span>
  );
}

export function SourcesPanel() {
  const sources = useGrefier((s) => s.state?.sources) ?? NO_SOURCES;
  const segments = useGrefier((s) => s.state?.segments) ?? NO_SEGMENTS;
  const startedAt = useGrefier((s) => s.state?.clock.started_at) ?? null;
  const example = useGrefier((s) => s.state?.clock.mode === "example");
  const spans = useMemo(() => new Map(sources.map((s) => [s.id, proxySpan(segments, s.id)])), [sources, segments]);
  const locked = sources.filter((s) => s.sync_state === "locked").length;

  return (
    <PanelFrame testId="panel-sources" title="Surse sincronizate"
      aside={<><span className="tabular shrink-0">{locked} din {sources.length} prinse</span><CutButton /></>}>
      {sources.length === 0 ? (
        <p className="p-4 text-ink-muted">Nicio sursă. Pornește o seară dintr-un preset.</p>
      ) : (
        <div className="grid gap-x-3 gap-y-4 p-3 [grid-template-columns:repeat(auto-fill,minmax(200px,1fr))]">
          {sources.map((s) => <Monitor key={s.id} src={s} span={spans.get(s.id) ?? null} startedAt={startedAt} example={example} />)}
        </div>
      )}
    </PanelFrame>
  );
}
