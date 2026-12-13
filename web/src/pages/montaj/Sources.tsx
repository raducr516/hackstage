import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Plus, Scissors, VideoOff } from "lucide-react";
import { useGreffier } from "@/store/state";
import { EmptyState } from "@/components/EmptyState";
import { PanelFrame } from "@/components/PanelFrame";
import { HlsVideo } from "@/components/HlsVideo";
import { StatusBadge, type Tone } from "@/components/StatusBadge";
import { AddAngleDialog } from "@/components/AddAngleDialog";
import { RemoveButton } from "@/components/RemoveButton";
import { cutClip, mediaUrl } from "@/lib/api";
import { ANGLE_LABEL, RIGHTS_SHORT } from "@/lib/derive";
import { num, wallClock } from "@/lib/format";
import type { Segment, Source, SyncState } from "@/lib/contract";
import { cn } from "@/lib/utils";

const NO_SOURCES: Source[] = [];

const PLAYLIST_ID = /^p(\d+)-/;

/** Seara cu listă de redare (0.17.0): sursele înregistrărilor încheiate rămân în stare (`p<k>-<id>`),
 *  pentru clipurile lor. Panoul arată înregistrarea de acum, plus sursele adăugate în timpul serii. */
function currentSources(all: Source[]): Source[] {
  let last = 0;
  for (const s of all) {
    const m = PLAYLIST_ID.exec(s.id);
    if (m) last = Math.max(last, Number(m[1]));
  }
  if (!last) return all;
  return all.filter((s) => {
    const m = PLAYLIST_ID.exec(s.id);
    return !m || Number(m[1]) === last;
  });
}
const NO_SEGMENTS: Segment[] = [];
/** stările în care lista HLS are ce reda: în curs sau încheiată (rămâne ultimul cadru) */
const PLAYABLE = new Set(["running", "ended"]);

const SYNC: Record<SyncState, { label: string; tone: Tone }> = {
  locked: { label: "prinsă", tone: "ok" },
  searching: { label: "caută", tone: "warn" },
  lost: { label: "pierdută", tone: "bad" },
};

const CAPTURE_DOWN: Record<string, string> = {
  idle: "nepornită", starting: "pornește", ended: "încheiată", failed: "căzută", refused: "refuzată",
};

function signedSeconds(x: number): string {
  return `${x > 0 ? "+" : x < 0 ? "−" : ""}${num(Math.abs(x), 2)} s`;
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

function Monitor({ src, span, startedAt, example, single, selected, toggle, position }: {
  src: Source; span: { first: number; last: number } | null; startedAt: string | null; example: boolean;
  /** o singură coloană (≤ 3 surse): monitorul se micșorează ca toate trei să încapă pe înălțime */
  single: boolean; selected: boolean; toggle: () => void; position: number;
}) {
  const shots = useGreffier((s) => s.state?.shots);
  const preview = useMemo(() => {
    let angle = src.angle;
    let thumbnail: string | null = null;
    let angleAt = -Infinity, imageAt = -Infinity;
    for (const shot of shots ?? []) {
      if (shot.source_id !== src.id) continue;
      if (src.angle === "unknown" && shot.angle !== "unknown" && shot.end_t > angleAt) {
        angle = shot.angle;
        angleAt = shot.end_t;
      }
      if (src.capture_state === "ended" && shot.thumbnail && shot.end_t > imageAt) {
        thumbnail = mediaUrl(shot.thumbnail);
        imageAt = shot.end_t;
      }
    }
    return { angle, thumbnail };
  }, [shots, src.id, src.angle, src.capture_state]);
  const [brokenImage, setBrokenImage] = useState<string | null>(null);
  const image = preview.thumbnail !== brokenImage ? preview.thumbnail : null;
  const [live, setLive] = useState(false);
  const [pos, setPos] = useState<number | null>(null);
  const onState = useCallback((s: "playing" | "failed") => setLive(s === "playing"), []);
  const sync: { label: string; tone: Tone } = src.sync_reference ? { label: "referință", tone: "ok" }
    : src.fill ? { label: "umplutură", tone: "neutral" } : SYNC[src.sync_state];
  const down = src.capture_state !== "running" ? CAPTURE_DOWN[src.capture_state] : null;
  // sursa doar de sunet (mixul) n-are copie mică; după verificarea de pornire n-are lățime
  const audioOnly = PLAYABLE.has(src.capture_state) && !src.width && !src.proxy_url && !image;
  // modul exemplu n-are copii mici (fixtures/ n-are video)
  const url = !image && !example && PLAYABLE.has(src.capture_state) && !audioOnly ? mediaUrl(src.proxy_url) : null;
  // flux nou sau oprit (captura încheiată, căzută): imaginea veche nu mai e „vie”
  useEffect(() => { setLive(false); setPos(null); }, [url]);
  // hls.js pune primul segment al listei la 0, deci cadrul arătat e la first + poziție;
  // fără imagine, sursa încheiată își arată ora ultimului cadru
  const frameT = span && !image ? (live && pos !== null ? span.first + pos : src.capture_state === "ended" ? span.last : null) : null;
  const frameTime = startedAt && frameT !== null ? wallClock(startedAt, frameT) : null;
  const syncTitle = src.sync_reference
    ? "Referința: sunetul acestei surse e ceasul serii"
    : src.fill ? "Imagine de umplutură: nu are sunet comun cu seara, deci nu se aliniază pe sunet"
    : `Sincronizarea: ${sync.label}, decalaj ${signedSeconds(src.offset_s)}, raportul vârfului ${num(src.sync_confidence, 1)}`;

  const offsetInBadge = !src.sync_reference && !src.fill && src.sync_state === "locked";

  return (
    <article
      data-expanded={selected}
      className="flex min-w-0 flex-col gap-1.5"
      data-testid={`monitor-${src.id}`}
      onClick={toggle}
    >
      <div
        role="button"
        aria-label={src.name}
        aria-pressed={selected}
        tabIndex={0}
        title={selected ? "Arată toate sursele" : "Mărește sursa"}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            toggle();
          }
        }}
        className={cn("relative aspect-video overflow-hidden rounded-sm bg-black ring-1 ring-white/15", single && "mx-auto w-[min(100%,calc(((100cqh-64px)/3-62px)*16/9))]")}>
        <HlsVideo src={url} onState={onState} onTime={setPos} className="absolute inset-0 size-full object-cover" />
        {image && <img src={image} alt={src.name} onError={() => setBrokenImage(image)}
          className="absolute inset-0 size-full object-cover" />}
        {!image && !live && (
          <div data-overlay className="absolute inset-0 flex flex-col items-center justify-center gap-1 text-ink-muted">
            <VideoOff className="size-5" />
            <span className="text-sm">{audioOnly ? "Doar sunet" : down ? `Captură ${down}` : url ? "Se încarcă imaginea…" : "Fără imagine încă"}</span>
          </div>
        )}
        <span data-overlay className="absolute left-1.5 top-1.5 max-w-[90%] truncate rounded-sm bg-black/70 px-1.5 py-0.5 text-[13px] font-semibold text-ink-soft">
          {String(position).padStart(2, "0")} {preview.angle !== "unknown" && ANGLE_LABEL[preview.angle]}
        </span>
        {frameTime && (
          <span data-overlay data-testid="frame-time" title={live ? "Ora cadrului" : "Ora ultimului cadru"} className="tabular absolute bottom-1.5 right-1.5 rounded-sm bg-black/70 px-1.5 py-0.5 text-sm font-semibold text-ink">
            {frameTime}
          </span>
        )}
      </div>
      <div className="flex min-w-0 items-center gap-2">
        <span className="truncate font-semibold text-ink" title={src.name}>{src.name}</span>
        <StatusBadge testId="sync-badge" title={syncTitle} tone={sync.tone} className="ml-auto">
          {sync.label}{offsetInBadge && ` ${signedSeconds(src.offset_s)}`}
        </StatusBadge>
      </div>
      <div className="tabular flex min-w-0 items-center gap-2 text-sm text-ink-muted">
        {!offsetInBadge && !src.fill && (
          <span data-testid="offset" title="Decalajul față de ceasul serii" className="shrink-0 text-ink-soft">{signedSeconds(src.offset_s)}</span>
        )}
        {!src.sync_reference && !src.fill && (
          <span className="shrink-0">{!offsetInBadge ? "· " : ""}raport {src.sync_confidence > 0 ? num(src.sync_confidence, 1) : "–"}</span>
        )}
        <span data-testid="source-rights" title={src.rights === "organizer_preview" ? "Material organizator: doar previzualizare, fără descărcare" : undefined}
          className={cn("ml-auto truncate", src.rights === "organizer_preview" ? "text-warn" : "")}>
          {RIGHTS_SHORT[src.rights]}
        </span>
      </div>
      {selected && (
        <div onClick={(e) => e.stopPropagation()}>
          <RemoveButton source={src} />
        </div>
      )}
      {src.message && <p className="text-sm text-warn">{src.message}</p>}
    </article>
  );
}

const CUT_FAILED = "Clipul la comandă nu a ieșit";
const CUT_TIMEOUT_MS = 60_000;

/** „Taie ultimele 20 s”: clipul la comandă; clipul nou trece în Program când apare în coadă.
 *  Cererea se încheie la `clip.created`, la linia de eșec din jurnal (randarea a căzut după 202)
 *  sau după 60 s; butonul nu rămâne blocat. */
function CutButton() {
  const example = useGreffier((s) => s.state?.clock.mode === "example");
  const clips = useGreffier((s) => s.state?.clips);
  const journal = useGreffier((s) => s.state?.journal);
  const startedAt = useGreffier((s) => s.state?.clock.started_at);
  const selectClip = useGreffier((s) => s.selectClip);
  // since: ultimul seq din jurnal la cerere; doar liniile de după privesc cererea asta
  const [pending, setPending] = useState<{ id: string | null; since: number } | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const sending = useRef(false);
  const arrived = !!pending?.id && !!clips?.some((c) => c.id === pending.id);
  const failure = pending
    ? journal?.find((j) => j.seq > pending.since && j.kind === "system" && j.text.startsWith(CUT_FAILED))
    : undefined;

  const finish = useCallback((msg: string | null) => {
    sending.current = false;
    setPending(null);
    setNote(msg);
  }, []);

  useEffect(() => { if (arrived) finish(null); }, [arrived, finish]);
  useEffect(() => { if (failure) finish(failure.text); }, [failure, finish]);
  useEffect(() => {
    if (!pending) return;
    const t = setTimeout(() => finish("Clipul nu a apărut în 60 s. Încearcă din nou."), CUT_TIMEOUT_MS);
    return () => clearTimeout(t);
  }, [pending, finish]);
  // seară nouă: cererea veche nu mai contează
  useEffect(() => finish(null), [startedAt, finish]);

  const cut = async () => {
    if (example) { setNote("Doar pe serverul live"); return; }
    // dublu-clic: al doilea clic nu mai trimite nimic (blocat înainte de await)
    if (sending.current) return;
    sending.current = true;
    const since = Math.max(-1, ...(journal ?? []).map((j) => j.seq));
    setPending({ id: null, since });
    setNote("Se randează clipul…");
    try {
      const r = await cutClip();
      setPending((p) => (p ? { ...p, id: r.clip_id } : p));
      selectClip(r.clip_id);
    } catch (e) {
      finish((e as Error).message);
    }
  };

  return (
    <span className="flex min-w-0 items-center gap-2">
      {note && <span data-testid="cut-note" title={note} className="truncate text-warn">{note}</span>}
      <button type="button" data-testid="cut-last" onClick={() => void cut()} disabled={!!pending}
        title="Clip la comandă din ultimele 20 de secunde ale primei surse cu imagine"
        className="flex shrink-0 items-center gap-1.5 rounded bg-panel-2 px-2 py-1 text-sm font-bold text-ink ring-1 ring-rule hover:text-accent hover:ring-accent/60 disabled:opacity-50 2xl:px-2.5">
        <Scissors className="size-4 shrink-0" />
        <span className="2xl:hidden">Taie 20 s</span>
        <span className="hidden 2xl:inline">Taie ultimele 20 s</span>
      </button>
    </span>
  );
}

export function SourcesPanel() {
  const [addAngleOpen, setAddAngleOpen] = useState(false);
  const allSources = useGreffier((s) => s.state?.sources) ?? NO_SOURCES;
  const sources = useMemo(() => currentSources(allSources), [allSources]);
  const segments = useGreffier((s) => s.state?.segments) ?? NO_SEGMENTS;
  const startedAt = useGreffier((s) => s.state?.clock.started_at) ?? null;
  const example = useGreffier((s) => s.state?.clock.mode === "example");
  const spans = useMemo(() => new Map(sources.map((s) => [s.id, proxySpan(segments, s.id)])), [sources, segments]);
  // imaginea de umplutură nu se aliniază pe sunet: nu intră în numărătoarea surselor prinse
  const syncable = sources.filter((s) => !s.fill);
  const locked = syncable.filter((s) => s.sync_state === "locked").length;
  const single = sources.length <= 3;
  const [picked, setPicked] = useState("");
  const focus = sources.find((s) => s.id === picked);

  return (
    <PanelFrame testId="panel-sources" title="Surse"
      aside={
        <>
          <span className="tabular shrink-0" title={`${locked} din ${syncable.length} prinse`}>{locked}/{syncable.length}</span>
          <CutButton />
        </>
      }>
      <div className="flex h-full min-h-0 flex-col">
        {sources.length === 0 ? (
          <div className="flex min-h-0 flex-1 items-center justify-center">
            <EmptyState
              compact
              testId="sources-empty"
              icon={<VideoOff className="size-6" />}
              title="Nicio sursă activă"
              description="Pornește o seară dintr-un preset sau adaugă o cameră mai jos."
            />
          </div>
        ) : (
          <div className="min-h-0 flex-1 [container-type:size]">
            <div className={cn("cameras grid h-full gap-x-3 gap-y-4 overflow-x-hidden overflow-y-auto p-3 2xl:gap-y-5", single ? "grid-cols-1 content-start" : "[grid-template-columns:repeat(auto-fill,minmax(200px,1fr))]")}>
              {sources.map((s, i) => (
                <Monitor
                  selected={focus === s}
                  position={i + 1}
                  toggle={() => setPicked(focus === s ? "" : s.id)}
                  key={`${startedAt}:${s.id}`}
                  src={s}
                  span={spans.get(s.id) ?? null}
                  startedAt={startedAt}
                  example={example}
                  single={single}
                />
              ))}
            </div>
          </div>
        )}
        <div className="shrink-0 border-t border-rule px-3 py-2">
          <button
            type="button"
            data-testid="montaj-add-angle-btn"
            onClick={() => setAddAngleOpen(true)}
            className="flex w-full items-center justify-center gap-1.5 rounded border border-rule bg-panel-2 px-3 py-1.5 text-sm font-semibold text-ink hover:border-accent/60 hover:text-accent"
          >
            <Plus className="size-4 shrink-0" />
            <span>Adaugă o cameră</span>
          </button>
        </div>
      </div>
      <AddAngleDialog open={addAngleOpen} onClose={() => setAddAngleOpen(false)} />
    </PanelFrame>
  );
}
