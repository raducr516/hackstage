import { NavLink } from "react-router-dom";
import { Circle, Clapperboard, QrCode, Radio, Wallet } from "lucide-react";
import { useGrefier } from "@/store/state";
import { PROCESS_LABEL, type ProcessState } from "@/lib/contract";
import { duration, usd, wallClock } from "@/lib/format";
import { cn } from "@/lib/utils";
import { StatusBadge } from "@/components/StatusBadge";

const TABS = [
  { to: "/montaj", label: "Montaj" },
  { to: "/detectare", label: "Detectare" },
  { to: "/subtitrari", label: "Subtitrări" },
  { to: "/livrare", label: "Livrare" },
];

const PROC_COLOR: Record<ProcessState, string> = {
  running: "text-ok", idle: "text-ink-muted", stopped: "text-warn", failed: "text-bad",
};
const PROC_STATE: Record<ProcessState, string> = {
  running: "merge", idle: "în așteptare", stopped: "oprit", failed: "căzut",
};

export function TopBar() {
  const state = useGrefier((s) => s.state);
  const link = useGrefier((s) => s.link);
  const clock = state?.clock;
  const clips = state?.clips ?? [];
  const cost = state?.cost;
  // live: punctul roșu doar cât merge captura; exemplu: cât e legătura deschisă
  const capturing = clock?.mode === "live"
    ? state?.processes.some((p) => p.name === "capture" && p.state === "running")
    : link === "open";
  const eveningName = clock ? (clock.mode === "example" ? "Seara de exemplu" : "Seara live") : "Grefier";

  return (
    <header data-testid="topbar" className="flex h-14 shrink-0 items-center gap-6 border-b border-rule bg-panel px-4 text-[15px]">
      <div className="flex items-center gap-3">
        <span className="text-lg font-extrabold tracking-tight text-accent">Grefier</span>
        <span aria-hidden className="h-4 w-px bg-rule" />
        <span data-testid="evening-name" className="font-semibold text-ink">{eveningName}</span>
      </div>

      <nav className="flex items-center gap-1">
        {TABS.map((t) => (
          <NavLink key={t.to} to={t.to}
            className={({ isActive }) => cn(
              "rounded px-3 py-1.5 font-semibold transition-colors",
              isActive ? "bg-accent/15 text-accent shadow-[inset_0_-2px_0_var(--color-accent)]" : "text-ink-soft hover:bg-panel-2 hover:text-ink",
            )}>
            {t.label}
          </NavLink>
        ))}
      </nav>

      <div className="ml-auto flex items-center gap-5 tabular">
        <span data-testid="recording" title="De cât timp se înregistrează fără întrerupere" className="flex items-center gap-1.5">
          {/* indicatorul de înregistrare: verde când merge (roșul rămâne doar pentru erori) */}
          {link === "open" && capturing
            ? <span data-testid="rec-dot" className="size-2.5 animate-pulse rounded-full bg-ok" />
            : <Radio className="size-4 text-ink-muted" />}
          <span className="font-semibold">{clock ? duration(clock.now_t) : "--:--"}</span>
          {clock && <span className="text-ink-muted">· {wallClock(clock.started_at, clock.now_t)}</span>}
          {clock && clock.speed !== 1 && <span className="rounded bg-panel-2 px-1.5 text-[13px] text-ink-soft">×{clock.speed}</span>}
        </span>

        <span data-testid="clips" title="Clipurile serii" className="flex items-center gap-1.5">
          <Clapperboard className="size-4 text-ink-muted" />
          <span className="font-semibold">{clips.length}</span>
          <span className="text-ink-muted">clipuri</span>
        </span>

        <span data-testid="cost" title="Costul AI față de plafon" className="flex items-center gap-1.5">
          <Wallet className="size-4 text-ink-muted" />
          <span className="font-semibold">{cost ? usd(cost.spent_usd) : "–"}</span>
          <span className="text-ink-muted">/ {cost ? usd(cost.cap_total_usd) : "–"}</span>
          {cost?.mode === "recorded" && (
            <StatusBadge testId="recorded-mode" tone="accent">răspunsuri înregistrate</StatusBadge>
          )}
          {cost?.mode === "local" && <span className="text-[13px] text-ink-muted">scor local</span>}
        </span>

        <span data-testid="processes" className="flex items-center gap-2">
          {(state?.processes ?? []).map((p) => (
            <span key={p.name} title={`${PROCESS_LABEL[p.name]}: ${PROC_STATE[p.state]}${p.message ? ` (${p.message})` : ""}`}
              className="flex items-center gap-1 text-sm text-ink-soft">
              <Circle className={cn("size-2.5 fill-current", PROC_COLOR[p.state])} />
              {PROCESS_LABEL[p.name]}
            </span>
          ))}
        </span>

        <NavLink to="/telefon" title="Telefonul producătorului (codul QR vine în B8)" className="text-ink-soft hover:text-accent">
          <QrCode className="size-6" />
        </NavLink>
      </div>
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
