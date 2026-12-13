import { memo, useState } from "react";
import { Film, Loader2, Lock, Play, XCircle } from "lucide-react";
import { RIGHTS_LABEL } from "@/lib/contract";
import { CLIP_STATUS_LABEL, RIGHTS_SHORT, STATUS_TONE } from "@/lib/derive";
import { canExportClip } from "@/lib/delivery";
import { duration, num } from "@/lib/format";
import { mediaUrl } from "@/lib/api";
import { StatusBadge } from "@/components/StatusBadge";
import type { WallClipItem } from "@/lib/wall";
import { cn } from "@/lib/utils";

interface ClipTileProps {
  item: WallClipItem;
  isExample: boolean;
  isSelected: boolean;
  index: number;
  onOpen: (clipId: string) => void;
}

export const ClipTile = memo(function ClipTile({
  item,
  isExample,
  isSelected,
  index,
  onOpen,
}: ClipTileProps) {
  const { clip, title, score, timeLabel } = item;
  const [posterFailed, setPosterFailed] = useState(false);

  const isRendering = clip.status === "rendering";
  const isRejected = clip.status === "rejected";
  const isRestricted = !canExportClip(clip);

  // În modul exemplu, fișierele media nu există pe server; nu declanșăm erori 404 în rețea
  const posterSrc = !isExample && !isRendering && clip.files.poster
    ? mediaUrl(clip.files.poster)
    : null;
  const hasRealPoster = Boolean(posterSrc && !posterFailed);
  const hasFinalFile = Boolean(!isExample && !isRendering && clip.files.final);

  return (
    <button
      type="button"
      data-testid="wall-tile"
      data-clip-id={clip.id}
      data-clip-status={clip.status}
      data-clip-rights={clip.rights}
      onClick={() => onOpen(clip.id)}
      style={{
        animationDelay: `${Math.min(index, 8) * 15}ms`,
      }}
      className={cn(
        "wall-tile-enter group relative flex flex-col overflow-hidden rounded-md border bg-panel text-left transition-all duration-200 ease-out focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-bg",
        isSelected
          ? "border-accent ring-1 ring-accent/60"
          : "border-rule hover:border-ink-muted/80 hover:-translate-y-0.5 hover:shadow-[0_12px_28px_rgba(0,0,0,0.45)]",
        isRejected && "opacity-65 hover:opacity-95",
      )}
    >
      {/* Rama verticală 9:16 — elementul dominant */}
      <div className="relative aspect-[9/16] w-full overflow-hidden bg-[#060607]">
        {hasRealPoster ? (
          <img
            src={posterSrc!}
            alt={title}
            loading="lazy"
            decoding="async"
            onError={() => setPosterFailed(true)}
            className={cn(
              "h-full w-full object-cover transition-transform duration-300 ease-out group-hover:scale-[1.03]",
              isRejected && "grayscale-[55%]",
            )}
          />
        ) : (
          <div className="flex h-full w-full flex-col items-center justify-center gap-2.5 bg-gradient-to-b from-[#141416] via-[#0e0e10] to-[#08080a] px-4 text-center">
            {isRendering ? (
              <>
                <Loader2 className="size-7 animate-spin text-accent" />
                <span className="text-[13px] font-semibold text-ink">Se randează…</span>
                <span className="h-1 w-24 overflow-hidden rounded-full bg-panel-2">
                  <span className="wall-render-bar block h-full w-1/2 rounded-full bg-accent" />
                </span>
              </>
            ) : isRejected ? (
              <>
                <XCircle className="size-7 text-bad/80" />
                <span className="text-[13px] font-semibold text-ink-soft">Clip respins</span>
              </>
            ) : (
              <>
                <div className="flex size-11 items-center justify-center rounded-full border border-rule/80 bg-panel/80 text-ink-muted transition-colors group-hover:border-accent/60 group-hover:text-accent">
                  <Film className="size-5" />
                </div>
                <span className="text-[13px] font-medium text-ink-muted">
                  {isExample ? "Exemplu fără video" : "Fără previzualizare"}
                </span>
              </>
            )}
          </div>
        )}

        {/* Scrim discret sus pentru lizibilitatea scorului și stării */}
        <div
          aria-hidden
          className="pointer-events-none absolute inset-x-0 top-0 h-16 bg-gradient-to-b from-black/75 via-black/30 to-transparent"
        />

        {/* Rândul de sus: stare + scor */}
        <div className="absolute inset-x-2.5 top-2.5 flex items-start justify-between gap-1.5">
          <div className="flex min-w-0 flex-wrap items-center gap-1.5">
            <StatusBadge
              testId="wall-tile-status"
              tone={STATUS_TONE[clip.status]}
              className="backdrop-blur-[2px]"
            >
              {CLIP_STATUS_LABEL[clip.status]}
            </StatusBadge>
            {clip.rehearsal && (
              <StatusBadge testId="wall-tile-rehearsal" tone="neutral" className="bg-black/70 text-ink backdrop-blur-[2px]">
                de la repetiție
              </StatusBadge>
            )}
          </div>

          {score != null ? (
            <span
              data-testid="wall-tile-score"
              className={cn(
                "tabular rounded-sm px-1.5 py-0.5 text-sm font-extrabold leading-none ring-1 ring-inset backdrop-blur-[2px]",
                score >= 70
                  ? "bg-black/80 text-accent ring-accent/50"
                  : "bg-black/80 text-ink ring-white/20",
              )}
            >
              {num(score, 0)}
            </span>
          ) : (
            <span
              data-testid="wall-tile-score"
              className="tabular rounded-sm bg-black/70 px-1.5 py-0.5 text-[13px] font-semibold leading-none text-ink-muted ring-1 ring-inset ring-white/15"
            >
              –
            </span>
          )}
        </div>

        {/* Indicator discret de redare la hover */}
        {!isRendering && (
          <div
            aria-hidden
            className="pointer-events-none absolute inset-0 flex items-center justify-center bg-black/0 transition-colors duration-200 group-hover:bg-black/25"
          >
            <span className="flex size-11 scale-90 items-center justify-center rounded-full bg-black/75 text-ink opacity-0 ring-1 ring-white/25 transition-all duration-200 group-hover:scale-100 group-hover:opacity-100">
              <Play className="ml-0.5 size-5 fill-current" />
            </span>
          </div>
        )}

        {/* Durata + lipsă fișier jos pe imagine */}
        <div className="pointer-events-none absolute inset-x-2.5 bottom-2 flex items-center justify-between gap-1.5">
          {isRestricted ? (
            <span
              data-testid="wall-tile-rights-lock"
              title={RIGHTS_LABEL[clip.rights]}
              className="inline-flex items-center gap-1 rounded-sm bg-black/80 px-1.5 py-0.5 text-[13px] font-semibold text-warn ring-1 ring-inset ring-warn/40"
            >
              <Lock className="size-3 shrink-0" />
              <span>{RIGHTS_SHORT[clip.rights]}</span>
            </span>
          ) : (
            <span />
          )}

          <span
            data-testid="wall-tile-duration"
            className="tabular rounded-sm bg-black/80 px-1.5 py-0.5 text-[13px] font-semibold leading-none text-ink ring-1 ring-inset ring-white/15"
          >
            {duration(clip.duration_s)}
          </span>
        </div>
      </div>

      {/* Bandă de metadate curată sub cadru */}
      <div className="flex flex-1 flex-col justify-between gap-1 border-t border-rule/80 bg-panel px-2.5 py-2">
        <p
          data-testid="wall-tile-title"
          title={title}
          className="truncate text-sm font-semibold leading-snug text-ink"
        >
          {title}
        </p>

        <div className="tabular flex items-center justify-between gap-2 text-[13px] text-ink-muted">
          <span data-testid="wall-tile-time" className="truncate">
            {timeLabel}
          </span>
          <span
            title={RIGHTS_LABEL[clip.rights]}
            className={cn(
              "truncate text-right",
              isRestricted ? "text-warn" : hasFinalFile ? "text-ink-soft" : "text-ink-muted",
            )}
          >
            {RIGHTS_SHORT[clip.rights]}
          </span>
        </div>
      </div>
    </button>
  );
});
