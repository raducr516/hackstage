import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Hls from "hls.js";
import {
  ArrowLeft, ArrowRight, Check, Columns2, Download, ExternalLink, Film,
  Loader2, Lock, X, XCircle,
} from "lucide-react";
import { approveClip, mediaUrl, rejectClip } from "@/lib/api";
import { RIGHTS_LABEL, type ScoreParts, type State } from "@/lib/contract";
import {
  CLIP_STATUS_LABEL, KIND_LABEL, SCORE_PARTS, STATUS_TONE,
} from "@/lib/derive";
import { canExportClip, ensureAiDisclosure } from "@/lib/delivery";
import { duration, num } from "@/lib/format";
import { resolveSourceCompare, type WallClipItem } from "@/lib/wall";
import { StatusBadge } from "@/components/StatusBadge";
import { cn } from "@/lib/utils";

interface ClipPreviewModalProps {
  items: WallClipItem[];
  activeClipId: string;
  state: State | null;
  onClose: () => void;
  onSelectClip: (clipId: string) => void;
  onOpenInMontaj: (clipId: string, momentId: string | null) => void;
  onLocalStatusChange: (clipId: string, status: "approved" | "rejected") => void;
}

/** Player HLS sincronizat cu redarea clipului vertical (folosește doar proxy_url existent). */
function SyncedSourceVideo({
  proxyUrl,
  offsetS,
  clipVideoRef,
}: {
  proxyUrl: string;
  offsetS: number;
  clipVideoRef: React.RefObject<HTMLVideoElement | null>;
}) {
  const srcRef = useRef<HTMLVideoElement>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const video = srcRef.current;
    if (!video) return;
    setFailed(false);
    let hls: Hls | null = null;

    if (Hls.isSupported()) {
      hls = new Hls({ manifestLoadingMaxRetry: 1 });
      hls.on(Hls.Events.ERROR, (_e, data) => {
        if (data.fatal) setFailed(true);
      });
      hls.loadSource(proxyUrl);
      hls.attachMedia(video);
      hls.on(Hls.Events.MANIFEST_PARSED, () => {
        const clipPos = clipVideoRef.current?.currentTime ?? 0;
        video.currentTime = offsetS + clipPos;
      });
    } else {
      video.src = proxyUrl;
      video.addEventListener("error", () => setFailed(true), { once: true });
      video.addEventListener("loadedmetadata", () => {
        const clipPos = clipVideoRef.current?.currentTime ?? 0;
        video.currentTime = offsetS + clipPos;
      }, { once: true });
    }

    return () => {
      if (hls) hls.destroy();
      else {
        video.pause();
        video.removeAttribute("src");
        video.load();
      }
    };
  }, [proxyUrl, offsetS, clipVideoRef]);

  useEffect(() => {
    const clipVid = clipVideoRef.current;
    const srcVid = srcRef.current;
    if (!clipVid || !srcVid) return;

    const syncSeek = () => {
      const target = offsetS + clipVid.currentTime;
      if (Math.abs(srcVid.currentTime - target) > 0.25) {
        try { srcVid.currentTime = target; } catch { /* încă neîncărcat */ }
      }
    };
    const onPlay = () => {
      syncSeek();
      srcVid.play().catch(() => {});
    };
    const onPause = () => {
      srcVid.pause();
      syncSeek();
    };
    if (!clipVid.paused) onPlay();
    clipVid.addEventListener("play", onPlay);
    clipVid.addEventListener("pause", onPause);
    clipVid.addEventListener("seeked", syncSeek);
    clipVid.addEventListener("timeupdate", syncSeek);
    return () => {
      clipVid.removeEventListener("play", onPlay);
      clipVid.removeEventListener("pause", onPause);
      clipVid.removeEventListener("seeked", syncSeek);
      clipVid.removeEventListener("timeupdate", syncSeek);
    };
  }, [clipVideoRef, offsetS]);

  if (failed) {
    return (
      <div className="flex aspect-video w-full items-center justify-center rounded border border-rule bg-bg px-4 text-center text-sm text-ink-muted">
        Fluxul sursei originale nu a putut fi încărcat.
      </div>
    );
  }
  return (
    <video
      ref={srcRef}
      muted
      playsInline
      className="aspect-video w-full rounded border border-rule bg-black object-contain"
    />
  );
}

export function ClipPreviewModal({
  items,
  activeClipId,
  state,
  onClose,
  onSelectClip,
  onOpenInMontaj,
  onLocalStatusChange,
}: ClipPreviewModalProps) {
  const index = items.findIndex((it) => it.clip.id === activeClipId);
  const current = index >= 0 ? items[index] : items[0] ?? null;

  const [videoError, setVideoError] = useState(false);
  const [compareOn, setCompareOn] = useState(false);
  const [busyByClip, setBusyByClip] = useState<Record<string, "approve" | "reject">>({});
  const [noteByClip, setNoteByClip] = useState<Record<string, string>>({});
  const videoRef = useRef<HTMLVideoElement>(null);

  const prevItem = index > 0 ? items[index - 1] : null;
  const nextItem = index >= 0 && index < items.length - 1 ? items[index + 1] : null;

  useEffect(() => {
    setVideoError(false);
  }, [activeClipId]);

  const goPrev = useCallback(() => {
    if (prevItem) onSelectClip(prevItem.clip.id);
  }, [prevItem, onSelectClip]);

  const goNext = useCallback(() => {
    if (nextItem) onSelectClip(nextItem.clip.id);
  }, [nextItem, onSelectClip]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.tagName === "SELECT")) {
        return;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        goPrev();
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        goNext();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, goPrev, goNext]);

  const isExample = state?.clock.mode === "example";
  const clip = current?.clip ?? null;
  const moment = current?.moment ?? null;
  const edit = current?.edit ?? null;

  const compareInfo = useMemo(
    () => (clip ? resolveSourceCompare(state, clip, edit) : null),
    [state, clip, edit],
  );

  useEffect(() => {
    if (!compareInfo) setCompareOn(false);
  }, [compareInfo]);

  if (!current || !clip) return null;

  const isRendering = clip.status === "rendering";
  const canExport = canExportClip(clip);
  const finalSrc = !isExample && !isRendering && clip.files.final ? mediaUrl(clip.files.final) : null;
  const posterSrc = !isExample && !isRendering && clip.files.poster ? mediaUrl(clip.files.poster) : null;
  const proxySrc = compareInfo ? mediaUrl(compareInfo.proxyPath) : null;

  const busyAction = busyByClip[clip.id] ?? null;
  const actionNote = noteByClip[clip.id] ?? null;

  const handleDecision = async (decision: "approved" | "rejected") => {
    const targetId = clip.id;
    if (busyByClip[targetId] || clip.status === "sent") return;
    if (isExample) {
      onLocalStatusChange(targetId, decision);
      setNoteByClip((prev) => ({ ...prev, [targetId]: "Mod demonstrativ: schimbarea rămâne doar pe ecran." }));
      return;
    }
    setBusyByClip((prev) => ({ ...prev, [targetId]: decision === "approved" ? "approve" : "reject" }));
    setNoteByClip((prev) => {
      if (!(targetId in prev)) return prev;
      const next = { ...prev };
      delete next[targetId];
      return next;
    });
    try {
      if (decision === "approved") await approveClip(targetId);
      else await rejectClip(targetId);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Acțiunea nu a putut fi trimisă.";
      setNoteByClip((prev) => ({ ...prev, [targetId]: msg }));
    } finally {
      setBusyByClip((prev) => {
        if (!(targetId in prev)) return prev;
        const next = { ...prev };
        delete next[targetId];
        return next;
      });
    }
  };

  const scoreMax: ScoreParts | null = moment?.score_max ?? null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`Previzualizare clip: ${current.title}`}
      data-testid="wall-preview-modal"
      className="wall-modal-enter fixed inset-0 z-50 flex items-center justify-center bg-black/85 p-4 backdrop-blur-[3px] lg:p-6"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="flex max-h-[92vh] w-full max-w-[1280px] flex-col overflow-hidden rounded-lg border border-rule bg-panel shadow-[0_24px_64px_rgba(0,0,0,0.75)]">
        {/* Bara de sus a previzualizării */}
        <div className="flex shrink-0 items-center justify-between gap-3 border-b border-rule bg-panel px-4 py-3">
          <div className="flex min-w-0 items-center gap-3">
            <StatusBadge testId="preview-status" tone={STATUS_TONE[clip.status]}>
              {CLIP_STATUS_LABEL[clip.status]}
            </StatusBadge>
            {clip.rehearsal && <StatusBadge testId="preview-rehearsal" tone="neutral">de la repetiție</StatusBadge>}
            <h2 data-testid="preview-title" className="truncate text-base font-bold text-ink">
              {current.title}
            </h2>
            <span className="tabular shrink-0 text-sm text-ink-muted">
              {index + 1} / {items.length}
            </span>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            {compareInfo && proxySrc && (
              <button
                type="button"
                data-testid="preview-compare-btn"
                onClick={() => setCompareOn((v) => !v)}
                className={cn(
                  "flex items-center gap-1.5 rounded border px-2.5 py-1.5 text-sm font-semibold transition-colors",
                  compareOn
                    ? "border-accent/60 bg-accent/15 text-accent"
                    : "border-rule bg-panel-2 text-ink-soft hover:text-ink",
                )}
              >
                <Columns2 className="size-4" />
                <span>Compară cu sursa</span>
              </button>
            )}

            <button
              type="button"
              data-testid="preview-prev-btn"
              onClick={goPrev}
              disabled={!prevItem}
              title="Clipul anterior (←)"
              className="flex items-center gap-1 rounded border border-rule bg-panel-2 px-2.5 py-1.5 text-sm font-semibold text-ink transition-colors hover:border-ink-muted disabled:cursor-not-allowed disabled:opacity-40"
            >
              <ArrowLeft className="size-4" />
              <span className="hidden sm:inline">Anterior</span>
            </button>

            <button
              type="button"
              data-testid="preview-next-btn"
              onClick={goNext}
              disabled={!nextItem}
              title="Clipul următor (→)"
              className="flex items-center gap-1 rounded border border-rule bg-panel-2 px-2.5 py-1.5 text-sm font-semibold text-ink transition-colors hover:border-ink-muted disabled:cursor-not-allowed disabled:opacity-40"
            >
              <span className="hidden sm:inline">Următor</span>
              <ArrowRight className="size-4" />
            </button>

            <button
              type="button"
              data-testid="preview-close-btn"
              onClick={onClose}
              title="Închide (Esc)"
              className="flex size-9 items-center justify-center rounded border border-rule bg-panel-2 text-ink-soft transition-colors hover:border-ink-muted hover:text-ink"
            >
              <X className="size-4" />
            </button>
          </div>
        </div>

        {/* Corpul previzualizării: scenă video + inspector */}
        <div className="grid min-h-0 flex-1 grid-cols-1 overflow-y-auto lg:grid-cols-[minmax(0,1fr)_380px]">
          {/* Zona video */}
          <div className="flex min-h-[420px] flex-col items-center justify-center gap-4 bg-[#070708] p-5">
            <div
              className={cn(
                "flex w-full items-center justify-center gap-5",
                compareOn && compareInfo ? "flex-col xl:flex-row" : "",
              )}
            >
              {/* Comparație 16:9 cu sursa originală (doar când există proxy live) */}
              {compareOn && compareInfo && proxySrc && (
                <div data-testid="preview-source-compare" className="flex w-full max-w-[460px] flex-col gap-2">
                  <div className="flex items-center justify-between text-[13px] text-ink-muted">
                    <span className="font-semibold text-ink-soft">Sursa originală: {compareInfo.source.name}</span>
                    <span>16:9 sincronizat</span>
                  </div>
                  <SyncedSourceVideo
                    proxyUrl={proxySrc}
                    offsetS={compareInfo.proxyOffsetS}
                    clipVideoRef={videoRef}
                  />
                </div>
              )}

              {/* Monitorul 9:16 */}
              <div className="relative flex aspect-[9/16] h-[64vh] max-h-[680px] shrink-0 items-center justify-center overflow-hidden rounded-md bg-black ring-1 ring-white/15 shadow-[0_16px_44px_rgba(0,0,0,0.65)]">
                {isRendering ? (
                  <div className="flex flex-col items-center gap-3 px-6 text-center">
                    <Loader2 className="size-8 animate-spin text-accent" />
                    <p className="text-sm font-semibold text-ink">Clipul se randează…</p>
                    <p className="text-[13px] text-ink-muted">
                      Va deveni disponibil automat imediat ce verificarea se încheie.
                    </p>
                  </div>
                ) : finalSrc && !videoError ? (
                  <video
                    ref={videoRef}
                    key={clip.id}
                    data-testid="preview-video"
                    src={finalSrc}
                    poster={posterSrc ?? undefined}
                    controls
                    playsInline
                    controlsList={canExport ? undefined : "nodownload noplaybackrate"}
                    disablePictureInPicture={!canExport}
                    onContextMenu={canExport ? undefined : (e) => e.preventDefault()}
                    onError={() => setVideoError(true)}
                    className="h-full w-full object-contain"
                  />
                ) : (
                  <div data-testid="preview-unavailable" className="flex flex-col items-center gap-3 px-6 text-center">
                    <Film className="size-9 text-ink-muted" />
                    <p className="text-sm font-semibold text-ink">
                      {isExample
                        ? "Mod demonstrativ — fișierul video nu este încărcat"
                        : "Fișierul video nu este disponibil pe server"}
                    </p>
                    <p className="text-[13px] text-ink-muted">
                      {isExample
                        ? "Într-o seară live, clipul 1080 × 1920 se redă direct aici."
                        : "Verifică dacă serverul live este pornit și clipul nu a fost mutat."}
                    </p>
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Inspector dreapta */}
          <aside className="flex flex-col gap-4 overflow-y-auto border-t border-rule bg-panel p-5 lg:border-l lg:border-t-0">
            {/* Metadate cheie */}
            <div className="tabular grid grid-cols-2 gap-x-4 gap-y-2.5 border-b border-rule pb-4 text-sm">
              <div>
                <div className="text-[13px] text-ink-muted">Generat la</div>
                <div className="font-semibold text-ink">{current.timeLabel}</div>
              </div>
              <div>
                <div className="text-[13px] text-ink-muted">Durată</div>
                <div className="font-semibold text-ink">{duration(clip.duration_s)}</div>
              </div>
              <div>
                <div className="text-[13px] text-ink-muted">Format</div>
                <div className="font-semibold text-ink">{clip.width} × {clip.height}</div>
              </div>
              <div>
                <div className="text-[13px] text-ink-muted">Randare</div>
                <div className="font-semibold text-ink">
                  {clip.timings_s.total != null ? `${num(clip.timings_s.total, 1)} s` : "–"}
                </div>
              </div>
            </div>

            {/* Scor și descompunere */}
            <div className="border-b border-rule pb-4">
              {moment ? (
                <div className="flex flex-col gap-2.5">
                  <div className="flex items-baseline justify-between">
                    <span className="text-sm font-semibold text-ink-soft">
                      Scor ({KIND_LABEL[moment.kind] ?? moment.kind})
                    </span>
                    <div className="tabular flex items-baseline gap-2">
                      <span
                        className={cn(
                          "text-2xl font-extrabold leading-none",
                          moment.score_total >= 70 ? "text-accent" : "text-ink",
                        )}
                      >
                        {num(moment.score_total, 0)}
                      </span>
                      <span className="text-sm text-ink-muted">/ 100</span>
                    </div>
                  </div>

                  <div className="flex flex-col gap-1.5">
                    {SCORE_PARTS.map((part) => {
                      const val = moment.score[part.key];
                      const maxVal = scoreMax ? scoreMax[part.key] : part.max;
                      const pct = maxVal > 0 ? Math.min(100, (val / maxVal) * 100) : 0;
                      return (
                        <div key={part.key} className="tabular flex items-center gap-2 text-[13px]">
                          <span className="w-28 shrink-0 truncate text-ink-muted">{part.shortLabel}</span>
                          <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-panel-2">
                            <div
                              className="h-full rounded-full bg-accent/80"
                              style={{ width: `${pct}%` }}
                            />
                          </div>
                          <span className="w-12 shrink-0 text-right font-semibold text-ink-soft">
                            {maxVal > 0 ? `${num(val, 0)}/${num(maxVal, 0)}` : "–"}
                          </span>
                        </div>
                      );
                    })}
                  </div>

                  {moment.hall_measured === false && (
                    <p className="text-[13px] text-ink-muted">
                      Reacția sălii nemăsurată: punctele ei sunt redistribuite celorlalte criterii.
                    </p>
                  )}

                  {moment.reason && (
                    <p className="text-sm leading-relaxed text-ink-soft">{moment.reason}</p>
                  )}
                </div>
              ) : (
                <p className="text-sm text-ink-muted">{clip.rehearsal ? "Clip păstrat de la repetiție: faza și scorul lui sunt din seara aceea." : "Clip tăiat la comandă (fără scor automat)."}</p>
              )}
            </div>

            {/* Drepturi și transparență AI */}
            <div className="flex flex-col gap-2 border-b border-rule pb-4">
              <div className="flex items-center justify-between gap-2 text-sm">
                <span className="text-ink-muted">Drepturi</span>
                <span
                  data-testid="preview-rights"
                  className={cn("font-semibold", canExport ? "text-ink" : "text-warn")}
                >
                  {RIGHTS_LABEL[clip.rights]}
                </span>
              </div>
              {!canExport && (
                <div
                  data-testid="preview-rights-blocked"
                  className="flex items-start gap-2 rounded border border-warn/40 bg-warn/10 px-3 py-2 text-[13px] text-warn"
                >
                  <Lock className="mt-0.5 size-4 shrink-0" />
                  <span>Doar previzualizare: descărcarea și partajarea acestui clip sunt blocate.</span>
                </div>
              )}
              <p className="text-[13px] text-ink-muted">
                {ensureAiDisclosure(clip.texts.post_text)}
              </p>
            </div>

            {/* Acțiuni */}
            <div className="mt-auto flex flex-col gap-2.5">
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  data-testid="preview-approve-btn"
                  disabled={busyAction !== null || clip.status === "approved" || clip.status === "sent" || isRendering}
                  onClick={() => handleDecision("approved")}
                  className={cn(
                    "flex flex-1 items-center justify-center gap-1.5 rounded px-3 py-2 text-sm font-bold transition-colors disabled:cursor-not-allowed",
                    clip.status === "approved"
                      ? "bg-ok/20 text-ok ring-1 ring-ok/40"
                      : "bg-accent text-accent-ink hover:bg-accent/90 disabled:opacity-45",
                  )}
                >
                  <Check className="size-4" />
                  <span>{clip.status === "approved" ? "Aprobat" : "Aprobă"}</span>
                </button>

                <button
                  type="button"
                  data-testid="preview-reject-btn"
                  disabled={busyAction !== null || clip.status === "rejected" || clip.status === "sent" || isRendering}
                  onClick={() => handleDecision("rejected")}
                  className={cn(
                    "flex items-center justify-center gap-1.5 rounded border px-3 py-2 text-sm font-semibold transition-colors disabled:cursor-not-allowed",
                    clip.status === "rejected"
                      ? "border-bad/40 bg-bad/15 text-bad"
                      : "border-rule bg-panel-2 text-ink-soft hover:border-bad/60 hover:text-bad disabled:opacity-45",
                  )}
                >
                  <XCircle className="size-4" />
                  <span>{clip.status === "rejected" ? "Respins" : "Respinge"}</span>
                </button>
              </div>

              {actionNote && (
                <p data-testid="preview-action-note" className="text-[13px] text-warn">
                  {actionNote}
                </p>
              )}

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  data-testid="preview-open-montaj-btn"
                  onClick={() => onOpenInMontaj(clip.id, clip.moment_id ?? null)}
                  className="flex flex-1 items-center justify-center gap-1.5 rounded border border-rule bg-panel-2 px-3 py-2 text-sm font-semibold text-ink transition-colors hover:border-accent/60 hover:text-accent"
                >
                  <ExternalLink className="size-4" />
                  <span>Deschide în Montaj</span>
                </button>

                {canExport && finalSrc ? (
                  <a
                    data-testid="preview-download-btn"
                    href={finalSrc}
                    download={`${clip.id}.mp4`}
                    className="flex items-center justify-center gap-1.5 rounded border border-rule bg-panel-2 px-3 py-2 text-sm font-semibold text-ink transition-colors hover:border-ink-muted"
                  >
                    <Download className="size-4" />
                    <span>Descarcă</span>
                  </a>
                ) : (
                  <button
                    type="button"
                    data-testid="preview-download-disabled"
                    disabled
                    title={!canExport ? "Blocat de drepturile materialului" : "Fișierul nu este disponibil"}
                    className="flex cursor-not-allowed items-center justify-center gap-1.5 rounded border border-rule bg-panel-2 px-3 py-2 text-sm font-semibold text-ink-muted opacity-50"
                  >
                    {!canExport ? <Lock className="size-4" /> : <Download className="size-4" />}
                    <span>Descarcă</span>
                  </button>
                )}
              </div>
            </div>
          </aside>
        </div>
      </div>
    </div>
  );
}
