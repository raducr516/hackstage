import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  ArrowDownUp, Film, Grid2x2, Grid3x3, LayoutGrid, Maximize2, Minimize2, WifiOff,
} from "lucide-react";
import { useGreffier } from "@/store/state";
import {
  buildWallItems, computeWallCounts, filterAndSortWallItems,
  WALL_FILTER_LABELS, WALL_FILTER_ORDER, WALL_SORT_LABELS,
  type WallDensity, type WallSortKey, type WallStatusFilter,
} from "@/lib/wall";
import { ClipTile } from "@/pages/perete/ClipTile";
import { ClipPreviewModal } from "@/pages/perete/ClipPreviewModal";
import { cn } from "@/lib/utils";

const GRID_DENSITY_CLASS: Record<WallDensity, string> = {
  compact: "grid-cols-3 sm:grid-cols-4 md:grid-cols-5 lg:grid-cols-6 xl:grid-cols-7 2xl:grid-cols-8 gap-3",
  standard: "grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 2xl:grid-cols-7 gap-3.5",
  large: "grid-cols-2 sm:grid-cols-3 md:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5 gap-4",
};

/** Stiluri izolate exclusiv pentru microanimațiile paginii /perete (fără atingerea stilurilor globale). */
const WALL_SCOPED_CSS = `
@keyframes wallTileIn {
  from { opacity: 0; transform: translateY(6px); }
  to { opacity: 1; transform: translateY(0); }
}
@keyframes wallModalIn {
  from { opacity: 0; }
  to { opacity: 1; }
}
@keyframes wallRenderSlide {
  0% { transform: translateX(-100%); }
  100% { transform: translateX(220%); }
}
.wall-tile-enter {
  animation: wallTileIn 180ms cubic-bezier(0.22, 1, 0.36, 1) both;
}
.wall-modal-enter {
  animation: wallModalIn 160ms ease-out both;
}
.wall-render-bar {
  animation: wallRenderSlide 1.4s ease-in-out infinite;
}
@media (prefers-reduced-motion: reduce) {
  .wall-tile-enter, .wall-modal-enter, .wall-render-bar {
    animation: none !important;
  }
}
`;

export function Perete() {
  const navigate = useNavigate();
  const state = useGreffier((s) => s.state);
  const link = useGreffier((s) => s.link);
  const selectClip = useGreffier((s) => s.selectClip);

  const [statusFilter, setStatusFilter] = useState<WallStatusFilter>("all");
  const [sortKey, setSortKey] = useState<WallSortKey>("newest");
  const [density, setDensity] = useState<WallDensity>("standard");
  const [previewClipId, setPreviewClipId] = useState<string | null>(null);
  const [isFullscreen, setIsFullscreen] = useState(false);

  const wallRootRef = useRef<HTMLElement>(null);

  const isExample = state?.clock.mode === "example";
  const isLive = state?.clock.mode === "live";

  const allItems = useMemo(() => buildWallItems(state), [state]);
  const counts = useMemo(() => computeWallCounts(state?.clips ?? []), [state]);
  const rehearsalCount = useMemo(() => (state?.clips ?? []).filter((c) => c.rehearsal).length, [state]);
  const visibleItems = useMemo(
    () => filterAndSortWallItems(allItems, statusFilter, sortKey),
    [allItems, statusFilter, sortKey],
  );

  // Dacă clipul din previzualizare dispare (ex. seară nouă), închide previzualizarea
  useEffect(() => {
    if (previewClipId && !allItems.some((it) => it.clip.id === previewClipId)) {
      setPreviewClipId(null);
    }
  }, [previewClipId, allItems]);

  // Sincronizare cu Fullscreen API nativ (când utilizatorul iese cu Esc din browser)
  useEffect(() => {
    const onFsChange = () => {
      if (!document.fullscreenElement) {
        setIsFullscreen(false);
      }
    };
    document.addEventListener("fullscreenchange", onFsChange);
    return () => document.removeEventListener("fullscreenchange", onFsChange);
  }, []);

  const toggleFullscreen = useCallback(async () => {
    if (isFullscreen) {
      setIsFullscreen(false);
      if (document.fullscreenElement) {
        await document.exitFullscreen().catch(() => {});
      }
      return;
    }
    setIsFullscreen(true);
    const el = wallRootRef.current;
    if (el && typeof el.requestFullscreen === "function") {
      await el.requestFullscreen().catch(() => {
        // Fallback CSS (fixed inset-0) rămâne activ dacă browserul blochează Fullscreen API
      });
    }
  }, [isFullscreen]);

  // Tastă rapidă F pentru modul ecran complet (proiector), Esc iese din fallback CSS
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.tagName === "SELECT")) {
        return;
      }
      if (e.key === "f" || e.key === "F") {
        if (!previewClipId && !e.metaKey && !e.ctrlKey && !e.altKey) {
          e.preventDefault();
          void toggleFullscreen();
        }
      } else if (e.key === "Escape" && isFullscreen && !previewClipId) {
        e.preventDefault();
        void toggleFullscreen();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isFullscreen, previewClipId, toggleFullscreen]);

  const handleOpenInMontaj = useCallback(
    (clipId: string) => {
      selectClip(clipId);
      setPreviewClipId(null);
      if (isFullscreen && document.fullscreenElement) {
        void document.exitFullscreen().catch(() => {});
      }
      setIsFullscreen(false);
      navigate("/montaj");
    },
    [isFullscreen, navigate, selectClip],
  );

  const handleLocalStatusChange = useCallback((clipId: string, status: "approved" | "rejected") => {
    useGreffier.setState((cur) => {
      if (!cur.state) return cur;
      return {
        state: {
          ...cur.state,
          clips: cur.state.clips.map((c) => (c.id === clipId ? { ...c, status } : c)),
        },
      };
    });
  }, []);

  return (
    <main
      ref={wallRootRef}
      data-testid="perete-page"
      data-fullscreen={isFullscreen ? "true" : "false"}
      className={cn(
        "flex min-h-0 flex-1 flex-col bg-bg text-ink",
        isFullscreen && "fixed inset-0 z-40 h-screen w-screen",
      )}
    >
      <style>{WALL_SCOPED_CSS}</style>

      {/* Bara de control superioară — compactă, de producție, fără carduri decorative */}
      <section className="flex shrink-0 flex-wrap items-center justify-between gap-x-4 gap-y-2.5 border-b border-rule bg-panel px-4 py-3 2xl:px-6">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-lg font-extrabold tracking-tight text-ink">Peretele de clipuri</h1>

          {/* Proveniența datelor: separare clară demonstrativ vs. live */}
          {isExample && (
            <span
              data-testid="wall-provenance"
              data-origin="example"
              className="inline-flex items-center gap-1.5 rounded-sm bg-warn/15 px-2.5 py-1 text-[13px] font-bold text-warn ring-1 ring-inset ring-warn/40"
            >
              Date demonstrative · seară de exemplu
            </span>
          )}
          {isLive && (
            <span
              data-testid="wall-provenance"
              data-origin="live"
              className="inline-flex items-center gap-1.5 rounded-sm bg-ok/15 px-2.5 py-1 text-[13px] font-bold text-ok ring-1 ring-inset ring-ok/35"
            >
              <span className="size-2 rounded-full bg-ok" />
              Rezultate live
            </span>
          )}
          {rehearsalCount > 0 && (
            <span
              data-testid="wall-rehearsal-count"
              className="tabular inline-flex items-center rounded-sm bg-white/5 px-2.5 py-1 text-[13px] font-semibold text-ink-soft ring-1 ring-inset ring-white/20"
            >
              {rehearsalCount === 1 ? "1 clip de la repetiție" : `${rehearsalCount} clipuri de la repetiție`}
            </span>
          )}
          {!state && (
            <span
              data-testid="wall-provenance"
              data-origin="offline"
              className="inline-flex items-center gap-1.5 rounded-sm bg-white/5 px-2.5 py-1 text-[13px] font-semibold text-ink-muted ring-1 ring-inset ring-white/15"
            >
              Fără date de la server
            </span>
          )}

          {/* Contoare vizibile: generate și aprobate */}
          <div className="tabular flex items-center gap-3 border-l border-rule pl-3 text-sm">
            <span data-testid="wall-count-generated" className="flex items-baseline gap-1.5">
              <span className="text-base font-extrabold text-ink">{counts.generated}</span>
              <span className="text-ink-muted">generate</span>
            </span>
            <span aria-hidden className="text-rule">·</span>
            <span data-testid="wall-count-approved" className="flex items-baseline gap-1.5">
              <span className="text-base font-extrabold text-ok">{counts.approved}</span>
              <span className="text-ink-muted">aprobate</span>
            </span>
            {counts.byStatus.rendering > 0 && (
              <>
                <span aria-hidden className="text-rule">·</span>
                <span data-testid="wall-count-rendering" className="flex items-baseline gap-1.5">
                  <span className="text-base font-bold text-accent">{counts.byStatus.rendering}</span>
                  <span className="text-ink-muted">în randare</span>
                </span>
              </>
            )}
          </div>
        </div>

        {/* Controale dreapta: sortare, densitate, fullscreen proiector */}
        <div className="flex flex-wrap items-center gap-2">
          <label className="flex items-center gap-1.5 rounded border border-rule bg-panel-2 px-2.5 py-1.5 text-sm text-ink-soft">
            <ArrowDownUp className="size-4 shrink-0 text-ink-muted" />
            <select
              aria-label="Sortare clipuri"
              data-testid="wall-sort-select"
              value={sortKey}
              onChange={(e) => setSortKey(e.target.value as WallSortKey)}
              className="cursor-pointer bg-transparent font-semibold text-ink focus:outline-none"
            >
              {(Object.keys(WALL_SORT_LABELS) as WallSortKey[]).map((key) => (
                <option key={key} value={key} className="bg-panel text-ink">
                  {WALL_SORT_LABELS[key]}
                </option>
              ))}
            </select>
          </label>

          {/* Densitate grilă */}
          <div
            role="group"
            aria-label="Densitatea grilei"
            className="flex items-center rounded border border-rule bg-panel-2 p-0.5"
          >
            <button
              type="button"
              data-testid="wall-density-compact"
              onClick={() => setDensity("compact")}
              title="Grilă compactă"
              className={cn(
                "rounded-sm p-1.5 transition-colors",
                density === "compact" ? "bg-accent/20 text-accent" : "text-ink-muted hover:text-ink",
              )}
            >
              <Grid3x3 className="size-4" />
            </button>
            <button
              type="button"
              data-testid="wall-density-standard"
              onClick={() => setDensity("standard")}
              title="Grilă standard"
              className={cn(
                "rounded-sm p-1.5 transition-colors",
                density === "standard" ? "bg-accent/20 text-accent" : "text-ink-muted hover:text-ink",
              )}
            >
              <LayoutGrid className="size-4" />
            </button>
            <button
              type="button"
              data-testid="wall-density-large"
              onClick={() => setDensity("large")}
              title="Grilă mare"
              className={cn(
                "rounded-sm p-1.5 transition-colors",
                density === "large" ? "bg-accent/20 text-accent" : "text-ink-muted hover:text-ink",
              )}
            >
              <Grid2x2 className="size-4" />
            </button>
          </div>

          <button
            type="button"
            data-testid="wall-fullscreen-btn"
            onClick={() => void toggleFullscreen()}
            title={isFullscreen ? "Ieși din ecran complet (Esc)" : "Mod ecran complet pentru proiector (F)"}
            className={cn(
              "flex items-center gap-1.5 rounded border px-3 py-1.5 text-sm font-semibold transition-colors",
              isFullscreen
                ? "border-accent/60 bg-accent/15 text-accent"
                : "border-rule bg-panel-2 text-ink hover:border-accent/60 hover:text-accent",
            )}
          >
            {isFullscreen ? <Minimize2 className="size-4" /> : <Maximize2 className="size-4" />}
            <span>{isFullscreen ? "Ieși din ecran complet" : "Ecran complet"}</span>
          </button>
        </div>
      </section>

      {/* Rândul de filtre după starea clipului */}
      <section
        aria-label="Filtrare după stare"
        className="flex shrink-0 items-center justify-between gap-3 overflow-x-auto border-b border-rule/80 bg-bg px-4 py-2 2xl:px-6"
      >
        <div className="flex items-center gap-1.5">
          {WALL_FILTER_ORDER.map((key) => {
            const count = key === "all" ? counts.total : counts.byStatus[key];
            const active = statusFilter === key;
            return (
              <button
                key={key}
                type="button"
                data-testid={`wall-filter-${key}`}
                aria-pressed={active}
                onClick={() => setStatusFilter(key)}
                className={cn(
                  "tabular flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded px-2.5 py-1 text-sm font-semibold transition-colors",
                  active
                    ? "bg-accent/15 text-accent ring-1 ring-inset ring-accent/55"
                    : "text-ink-soft hover:bg-panel hover:text-ink",
                )}
              >
                <span>{WALL_FILTER_LABELS[key]}</span>
                <span
                  className={cn(
                    "rounded-sm px-1 text-[13px]",
                    active ? "bg-accent/20 text-accent" : "text-ink-muted",
                  )}
                >
                  {count}
                </span>
              </button>
            );
          })}
        </div>

        <span className="tabular shrink-0 text-[13px] text-ink-muted">
          {visibleItems.length} {visibleItems.length === 1 ? "clip afișat" : "clipuri afișate"}
        </span>
      </section>

      {/* Zona principală a grilei */}
      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4 2xl:px-6">
        {!state ? (
          <div
            data-testid="wall-offline-state"
            className="flex h-full min-h-[340px] flex-col items-center justify-center gap-3 rounded-lg border border-dashed border-rule bg-panel/40 px-6 text-center"
          >
            <WifiOff className="size-9 text-warn" />
            <h2 className="text-base font-bold text-ink">
              {link === "connecting" ? "Se conectează la serverul Greffier…" : "Serverul Greffier nu răspunde"}
            </h2>
            <p className="max-w-md text-sm text-ink-muted">
              Peretele de clipuri se actualizează automat imediat ce conexiunea revine.
            </p>
          </div>
        ) : allItems.length === 0 ? (
          <div
            data-testid="wall-empty-state"
            className="flex h-full min-h-[340px] flex-col items-center justify-center gap-3 rounded-lg border border-dashed border-rule bg-panel/40 px-6 text-center"
          >
            <Film className="size-9 text-ink-muted" />
            <h2 className="text-base font-bold text-ink">Nu există clipuri generate încă</h2>
            <p className="max-w-md text-sm text-ink-muted">
              Pe măsură ce Greffier detectează și montează momente din seară, fiecare clip vertical 9:16 va apărea aici în timp real.
            </p>
          </div>
        ) : visibleItems.length === 0 ? (
          <div
            data-testid="wall-filter-empty"
            className="flex h-full min-h-[300px] flex-col items-center justify-center gap-3 rounded-lg border border-dashed border-rule bg-panel/40 px-6 text-center"
          >
            <p className="text-base font-bold text-ink">
              Niciun clip în starea „{WALL_FILTER_LABELS[statusFilter]}”
            </p>
            <button
              type="button"
              onClick={() => setStatusFilter("all")}
              className="rounded border border-rule bg-panel-2 px-3 py-1.5 text-sm font-semibold text-ink transition-colors hover:border-accent/60 hover:text-accent"
            >
              Arată toate clipurile ({counts.total})
            </button>
          </div>
        ) : (
          <div
            data-testid="wall-grid"
            className={cn("grid", GRID_DENSITY_CLASS[density])}
          >
            {visibleItems.map((item, idx) => (
              <ClipTile
                key={item.clip.id}
                item={item}
                isExample={Boolean(isExample)}
                isSelected={previewClipId === item.clip.id}
                index={idx}
                onOpen={setPreviewClipId}
              />
            ))}
          </div>
        )}
      </div>

      {/* Modal de previzualizare (un singur <video> montat la un moment dat) */}
      {previewClipId && (
        <ClipPreviewModal
          items={visibleItems.some((it) => it.clip.id === previewClipId) ? visibleItems : allItems}
          activeClipId={previewClipId}
          state={state}
          onClose={() => setPreviewClipId(null)}
          onSelectClip={setPreviewClipId}
          onOpenInMontaj={handleOpenInMontaj}
          onLocalStatusChange={handleLocalStatusChange}
        />
      )}
    </main>
  );
}
