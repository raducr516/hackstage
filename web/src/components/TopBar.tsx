import { useState } from "react";
import { NavLink } from "react-router-dom";
import { Circle, Clapperboard, QrCode, Radio, Wallet } from "lucide-react";
import { useGrefier } from "@/store/state";
import { PROCESS_LABEL, type ProcessState } from "@/lib/contract";
import { duration, usd, wallClock } from "@/lib/format";
import { cn } from "@/lib/utils";
import { StatusBadge } from "@/components/StatusBadge";
import { PhoneQrDialog } from "@/components/PhoneQrDialog";

const TABS = [
  { to: "/montaj", label: "Montaj" },
  { to: "/detectare", label: "Detectare" },
  { to: "/subtitrari", label: "Subtitrări" },
  { to: "/livrare", label: "Livrare" },
  { to: "/perete", label: "Perete" },
  { to: "/setari", label: "Setări" },
  { to: "/cifre", label: "Cifre" },
];

const PROC_COLOR: Record<ProcessState, string> = {
  running: "text-ok", idle: "text-ink-muted", stopped: "text-warn", failed: "text-bad",
};
const PROC_STATE: Record<ProcessState, string> = {
  running: "merge", idle: "în așteptare", stopped: "oprit", failed: "căzut",
};

export function TopBar() {
  const [qrOpen, setQrOpen] = useState(false);
  const state = useGrefier((s) => s.state);
  const link = useGrefier((s) => s.link);
  const clock = state?.clock;
  const clips = state?.clips ?? [];
  const cost = state?.cost;
  // live: punctul roșu doar cât merge captura; exemplu: cât e legătura deschisă
  const capturing = clock?.mode === "live"
    ? state?.processes.some((p) => p.name === "capture" && p.state === "running")
    : link === "open";
  const eveningName = clock?.name?.trim()
    || (clock ? (clock.mode === "example" ? "Seara de exemplu" : "Seara live") : "Grefier");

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
    <header data-testid="topbar" className="flex h-14 shrink-0 items-center gap-3 border-b border-rule bg-panel px-3 text-[15px] 2xl:gap-6 2xl:px-4">
      <div className="flex min-w-0 shrink items-center gap-2.5 2xl:gap-3">
        <span className="whitespace-nowrap text-lg font-extrabold tracking-tight text-accent">Grefier</span>
        <span aria-hidden className="h-4 w-px shrink-0 bg-rule" />
        <span
          data-testid="evening-name"
          title={eveningName}
          className="max-w-[180px] truncate whitespace-nowrap font-semibold text-ink 2xl:max-w-[300px]"
        >
          {eveningName}
        </span>
      </div>

      <nav className="flex shrink-0 items-center gap-1">
        {TABS.map((t) => (
          <NavLink key={t.to} to={t.to}
            className={({ isActive }) => cn(
              "whitespace-nowrap rounded px-2.5 py-1.5 font-semibold transition-colors 2xl:px-3",
              isActive ? "bg-accent/15 text-accent shadow-[inset_0_-2px_0_var(--color-accent)]" : "text-ink-soft hover:bg-panel-2 hover:text-ink",
            )}>
            {t.label}
          </NavLink>
        ))}
      </nav>

      <div className="ml-auto flex shrink-0 items-center gap-3.5 tabular 2xl:gap-5">
        <span data-testid="recording" title="De cât timp se înregistrează fără întrerupere" className="flex shrink-0 items-center gap-1.5 whitespace-nowrap">
          {/* indicatorul de înregistrare: verde când merge (roșul rămâne doar pentru erori) */}
          {link === "open" && capturing
            ? <span data-testid="rec-dot" className="size-2.5 shrink-0 animate-pulse rounded-full bg-ok" />
            : <Radio className="size-4 shrink-0 text-ink-muted" />}
          <span className="font-semibold">{clock ? duration(clock.now_t) : "--:--"}</span>
          {clock && <span className="text-ink-muted">· {wallClock(clock.started_at, clock.now_t)}</span>}
          {clock && clock.speed !== 1 && <span className="rounded bg-panel-2 px-1.5 text-[13px] text-ink-soft 2xl:text-sm">×{clock.speed}</span>}
        </span>

        <span data-testid="clips" title="Clipurile serii" className="flex shrink-0 items-center gap-1.5 whitespace-nowrap">
          <Clapperboard className="size-4 shrink-0 text-ink-muted" />
          <span className="font-semibold">{clips.length}</span>
          <span className="text-ink-muted">clipuri</span>
        </span>

        <span data-testid="cost" title="Costul AI față de plafon" className="flex shrink-0 items-center gap-1.5 whitespace-nowrap">
          <Wallet className="size-4 shrink-0 text-ink-muted" />
          <span className="font-semibold">{cost ? usd(cost.spent_usd) : "–"}</span>
          <span className="text-ink-muted">/ {cost ? usd(cost.cap_total_usd) : "–"}</span>
          {cost?.mode === "recorded" && (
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
      </div>
      <PhoneQrDialog open={qrOpen} onClose={() => setQrOpen(false)} />
    </header>
  );
}

export function LinkBanner() {
  const link = useGrefier((s) => s.link);
  const err = useGrefier((s) => s.lastError);
  if (link === "open" && !err) return null;
  return (
    <div data-testid="link-banner" className="shrink-0 bg-panel-2 px-4 py-1 text-sm text-warn">
      {link === "connecting" ? "Mă conectez la server…" : err}
    </div>
  );
}
