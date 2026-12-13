import { useState } from "react";
import { NavLink } from "react-router-dom";
import {
  AlertTriangle, AudioLines, Captions, ChartNoAxesColumn, Circle, Clapperboard, Keyboard, LayoutGrid, Maximize2, Minimize2, PanelsTopLeft, QrCode, Radio, RefreshCw, Send, Settings2, Wallet, X,
} from "lucide-react";
import { useGreffier } from "@/store/state";
import { PROCESS_LABEL, type ProcessState } from "@/lib/contract";
import { duration, usd, wallClock } from "@/lib/format";
import { WORKSPACE_TABS } from "@/lib/hotkeys";
import { reconnectNow } from "@/lib/live";
import { cn } from "@/lib/utils";
import { StatusBadge } from "@/components/StatusBadge";
import { PhoneQrDialog } from "@/components/PhoneQrDialog";

const PROC_COLOR: Record<ProcessState, string> = {
  running: "text-ok", idle: "text-ink-muted", stopped: "text-warn", failed: "text-bad",
};
const PROC_STATE: Record<ProcessState, string> = {
  running: "merge", idle: "în așteptare", stopped: "oprit", failed: "căzut",
};

const TAB_ICONS = [
  PanelsTopLeft, AudioLines, Captions, Send, LayoutGrid, Settings2, ChartNoAxesColumn,
];

export function TopBar({
  isFullscreen = false,
  onToggleFullscreen,
  onOpenShortcuts,
}: {
  isFullscreen?: boolean;
  onToggleFullscreen?: () => void;
  onOpenShortcuts?: () => void;
}) {
  const [qrOpen, setQrOpen] = useState(false);
  const state = useGreffier((s) => s.state);
  const link = useGreffier((s) => s.link);
  const clock = state?.clock;
  const clips = state?.clips ?? [];
  const cost = state?.cost;
  // live: punctul roșu doar cât merge captura; exemplu: cât e legătura deschisă
  const capturing = clock?.mode === "live"
    ? state?.processes.some((p) => p.name === "capture" && p.state === "running")
    : link === "open";
  const eveningName = clock?.name?.trim()
    || (clock ? (clock.mode === "example" ? "Seara de exemplu" : "Seara live") : "Greffier");

  const procs = state?.processes ?? [];
  const runningProcs = procs.filter((p) => p.state === "running").length;
  const worstProcState: ProcessState = procs.some((p) => p.state === "failed")
    ? "failed"
    : procs.some((p) => p.state === "stopped")
      ? "stopped"
      : runningProcs > 0
        ? "running"
        : "idle";
  const procsSummaryTitle = procs
    .map((p) => `${PROCESS_LABEL[p.name]}: ${PROC_STATE[p.state]}${p.message ? ` (${p.message})` : ""}`)
    .join(" · ");

  return (
    <>
    <header data-testid="topbar" className="mast flex h-14 shrink-0 items-center gap-3 border-b border-rule bg-panel px-3 text-[15px] 2xl:gap-6 2xl:px-4">
      <div className="flex min-w-0 shrink items-center gap-2.5 2xl:gap-3">
        <img src="/greffier.svg" width="26" height="21" alt="" className="shrink-0" />
        <span className="brand whitespace-nowrap text-lg font-extrabold tracking-tight text-accent">Greffier</span>
        <span aria-hidden className="h-4 w-px shrink-0 bg-rule" />
        <span
          data-testid="evening-name"
          title={eveningName}
          className="max-w-[180px] truncate whitespace-nowrap font-semibold text-ink 2xl:max-w-[300px]"
        >
          {eveningName}
        </span>
      </div>

      <nav className="flex shrink-0 items-center gap-0.5 2xl:gap-1">
        {WORKSPACE_TABS.map((t, i) => {
          const Icon = TAB_ICONS[i];
          return (
            <NavLink key={t.to} to={t.to} title={`${t.label} (tasta ${t.key})`}
              className={({ isActive }) => cn(
                "whitespace-nowrap rounded px-2 py-1.5 font-semibold transition-colors 2xl:px-3",
                isActive ? "bg-accent/15 text-accent shadow-[inset_0_-2px_0_var(--color-accent)]" : "text-ink-soft hover:bg-panel-2 hover:text-ink",
              )}>
              {Icon && <Icon size={16} />}
              {t.label}
            </NavLink>
          );
        })}
      </nav>

      <div className="ml-auto flex shrink-0 items-center gap-2.5 tabular 2xl:gap-4">
        <span data-testid="recording" title="De cât timp se înregistrează fără întrerupere" className="flex shrink-0 items-center gap-1.5 whitespace-nowrap">
          {/* indicatorul de înregistrare: verde când merge (roșul rămâne doar pentru erori) */}
          {link === "open" && capturing
            ? <span data-testid="rec-dot" className="size-2.5 shrink-0 animate-pulse rounded-full bg-ok" />
            : <Radio className="size-4 shrink-0 text-ink-muted" />}
          <span className="font-semibold">{clock ? duration(clock.now_t) : "--:--"}</span>
          {clock && <span className="text-ink-muted">· {wallClock(clock.started_at, clock.now_t)}</span>}
          {clock && clock.speed !== 1 && <span className="rounded bg-panel-2 px-1.5 text-[13px] text-ink-soft 2xl:text-sm">×{clock.speed}</span>}
        </span>

        <div className="flex shrink-0 items-center gap-1.5">
          <button
            type="button"
            data-testid="topbar-qr-btn"
            onClick={() => setQrOpen(true)}
            title="Telefonul producătorului (cod QR)"
            className="flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded border border-rule bg-panel-2 px-2.5 py-1.5 text-sm font-semibold text-ink transition-colors hover:border-accent/60 hover:text-accent"
          >
            <QrCode className="size-4 shrink-0" />
            <span>Telefon</span>
          </button>

          {onOpenShortcuts && (
            <button
              type="button"
              data-testid="topbar-shortcuts-btn"
              onClick={onOpenShortcuts}
              title="Taste rapide (?)"
              aria-label="Taste rapide"
              className="flex shrink-0 items-center justify-center rounded border border-rule bg-panel-2 p-1.5 text-ink-soft transition-colors hover:border-accent/60 hover:text-accent"
            >
              <Keyboard className="size-4 shrink-0" />
            </button>
          )}

          {onToggleFullscreen && (
            <button
              type="button"
              data-testid="topbar-fullscreen-btn"
              onClick={onToggleFullscreen}
              title={isFullscreen ? "Ieși din ecran complet (Esc)" : "Ecran complet (F)"}
              aria-label={isFullscreen ? "Ieși din ecran complet" : "Ecran complet"}
              aria-pressed={isFullscreen}
              className={cn(
                "flex shrink-0 items-center justify-center rounded border p-1.5 transition-colors",
                isFullscreen
                  ? "border-accent/60 bg-accent/15 text-accent"
                  : "border-rule bg-panel-2 text-ink-soft hover:border-accent/60 hover:text-accent",
              )}
            >
              {isFullscreen ? <Minimize2 className="size-4 shrink-0" /> : <Maximize2 className="size-4 shrink-0" />}
            </button>
          )}
        </div>
      </div>
    </header>
    <footer className="systemLine">
      <span data-testid="clips" title="Clipurile serii" className="flex shrink-0 items-center gap-1.5 whitespace-nowrap">
        <Clapperboard className="size-4 shrink-0 text-ink-muted" />
        <span className="font-semibold">{clips.length}</span>
        <span className="text-ink-muted">clipuri</span>
      </span>

      <span data-testid="cost" title="Costul AI față de plafon" className="flex shrink-0 items-center gap-1.5 whitespace-nowrap">
        <Wallet className="size-4 shrink-0 text-ink-muted" />
        <span className="font-semibold">{cost ? usd(cost.spent_usd) : "–"}</span>
        <span className="text-ink-muted">/ {cost ? usd(cost.cap_total_usd) : "–"}</span>
        {cost?.offline ? (
          <StatusBadge testId="offline-mode" tone="warn" title={cost.offline_reason ?? "Seara merge fără Claude"}>fără internet</StatusBadge>
        ) : cost?.mode === "recorded" && (
          <StatusBadge testId="recorded-mode" tone="accent">răspunsuri înregistrate</StatusBadge>
        )}
        {cost?.mode === "local" && <span className="text-[13px] text-ink-muted 2xl:text-sm">scor local</span>}
      </span>

      {/* Pe laptop (< 1536 px) rezumat compact ca bara să nu se rupă; pe proiector (2xl) toate 5 procesele */}
      {procs.length > 0 && (
        <span data-testid="processes-compact" title={procsSummaryTitle}
          className="flex shrink-0 items-center gap-1.5 whitespace-nowrap text-sm text-ink-soft 2xl:hidden">
          <Circle className={cn("size-2.5 shrink-0 fill-current", PROC_COLOR[worstProcState])} />
          <span>{runningProcs}/{procs.length} procese</span>
        </span>
      )}
      <span data-testid="processes" className="hidden shrink-0 items-center gap-2 whitespace-nowrap 2xl:flex">
        {procs.map((p) => (
          <span key={p.name} title={`${PROCESS_LABEL[p.name]}: ${PROC_STATE[p.state]}${p.message ? ` (${p.message})` : ""}`}
            className="flex items-center gap-1 text-sm text-ink-soft">
            <Circle className={cn("size-2.5 fill-current", PROC_COLOR[p.state])} />
            {PROCESS_LABEL[p.name]}
          </span>
        ))}
      </span>
    </footer>
    <PhoneQrDialog open={qrOpen} onClose={() => setQrOpen(false)} />
    </>
  );
}

export function LinkBanner({
  fullscreenPrompt = false,
  fullscreenError = null,
  onEnterFullscreen,
  onDismissFullscreenPrompt,
  onClearFullscreenError,
}: {
  fullscreenPrompt?: boolean;
  fullscreenError?: string | null;
  onEnterFullscreen?: () => void;
  onDismissFullscreenPrompt?: () => void;
  onClearFullscreenError?: () => void;
} = {}) {
  const link = useGreffier((s) => s.link);
  const err = useGreffier((s) => s.lastError);
  const processes = useGreffier((s) => s.state?.processes);
  const failedProcs = processes?.filter((p) => p.state === "failed");

  const showLink = link !== "open" || Boolean(err);
  const showFailedProcs = link === "open" && Boolean(failedProcs && failedProcs.length > 0);
  const showFsPrompt = fullscreenPrompt && Boolean(onEnterFullscreen);
  const showFsError = Boolean(fullscreenError);

  if (!showLink && !showFailedProcs && !showFsPrompt && !showFsError) return null;

  return (
    <div className="shrink-0 divide-y divide-rule/70 border-b border-rule">
      {showLink && (
        <div
          data-testid="link-banner"
          role={link === "closed" ? "alert" : "status"}
          className={cn(
            "flex items-center justify-between gap-3 px-4 py-1.5 text-sm",
            link === "closed" ? "bg-bad/15 text-bad" : "bg-panel-2 text-warn",
          )}
        >
          <span className="flex min-w-0 items-center gap-2 font-medium">
            {link === "closed"
              ? <AlertTriangle className="size-4 shrink-0" />
              : <Radio className="size-4 shrink-0 animate-pulse" />}
            <span className="truncate">
              {link === "connecting" ? "Mă conectez la server…" : err || "Legătura cu serverul s-a întrerupt."}
            </span>
          </span>
          {link === "closed" && (
            <button
              type="button"
              data-testid="link-retry-btn"
              onClick={() => reconnectNow()}
              className="flex shrink-0 items-center gap-1.5 rounded border border-bad/50 bg-panel px-2.5 py-0.5 text-sm font-semibold text-ink transition-colors hover:border-accent/60 hover:text-accent"
            >
              <RefreshCw className="size-3.5 shrink-0" />
              <span>Reîncearcă acum</span>
            </button>
          )}
        </div>
      )}

      {showFailedProcs && failedProcs && (
        <div
          data-testid="process-error-banner"
          role="alert"
          className="flex items-center gap-2 bg-bad/15 px-4 py-1.5 text-sm text-bad"
        >
          <AlertTriangle className="size-4 shrink-0" />
          <span className="truncate font-medium">
            {failedProcs.length === 1 ? "Proces căzut: " : "Procese căzute: "}
            {failedProcs.map((p) => `${PROCESS_LABEL[p.name]}${p.message ? ` (${p.message})` : ""}`).join(" · ")}
          </span>
        </div>
      )}

      {showFsPrompt && (
        <div
          data-testid="fullscreen-start-prompt"
          className="flex items-center justify-between gap-3 bg-accent/10 px-4 py-1.5 text-sm text-ink"
        >
          <span className="flex min-w-0 items-center gap-2">
            <Maximize2 className="size-4 shrink-0 text-accent" />
            <span className="truncate font-medium">
              Mod proiector: apasă butonul sau tasta F pentru a intra pe tot ecranul.
            </span>
          </span>
          <div className="flex shrink-0 items-center gap-2">
            <button
              type="button"
              data-testid="fullscreen-start-btn"
              onClick={onEnterFullscreen}
              className="rounded border border-accent/60 bg-panel px-2.5 py-0.5 text-sm font-semibold text-accent transition-colors hover:bg-accent/15"
            >
              Intră pe tot ecranul
            </button>
            {onDismissFullscreenPrompt && (
              <button
                type="button"
                data-testid="fullscreen-start-dismiss"
                onClick={onDismissFullscreenPrompt}
                aria-label="Ascunde mesajul de ecran complet"
                className="rounded p-1 text-ink-soft hover:bg-panel-2 hover:text-ink"
              >
                <X className="size-4" />
              </button>
            )}
          </div>
        </div>
      )}

      {showFsError && (
        <div
          data-testid="fullscreen-error-banner"
          role="status"
          className="flex items-center justify-between gap-3 bg-panel-2 px-4 py-1.5 text-sm text-warn"
        >
          <span className="truncate">{fullscreenError}</span>
          {onClearFullscreenError && (
            <button
              type="button"
              onClick={onClearFullscreenError}
              aria-label="Închide mesajul"
              className="rounded p-1 text-ink-soft hover:bg-panel hover:text-ink"
            >
              <X className="size-4" />
            </button>
          )}
        </div>
      )}
    </div>
  );
}
