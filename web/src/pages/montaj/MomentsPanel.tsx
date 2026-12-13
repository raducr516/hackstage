import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, Sparkles } from "lucide-react";
import { useGreffier } from "@/store/state";
import { EmptyState } from "@/components/EmptyState";
import { PanelFrame } from "@/components/PanelFrame";
import { StatusBadge } from "@/components/StatusBadge";
import {
  activeMoment, KIND_LABEL, MOMENT_ORIGIN_LABEL, MOMENT_STATUS_LABEL, MOMENT_STATUS_TONE,
  momentTitle, partMax, SAFETY_FLAG_LABEL, SCORE_PARTS,
} from "@/lib/derive";
import { duration, elapsedLabel, momentElapsedSeconds, num, wallClock } from "@/lib/format";
import type { Moment, ShowClock } from "@/lib/contract";
import { cn } from "@/lib/utils";

function MomentCard({ moment, clock }: { moment: Moment; clock: ShowClock }) {
  const [tickMs, setTickMs] = useState(() => Date.now());

  useEffect(() => {
    if (clock.mode !== "live") return;
    const id = window.setInterval(() => setTickMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [clock.mode]);

  const title = momentTitle(moment);
  const kindLabel = KIND_LABEL[moment.kind] ?? moment.kind ?? "fază";
  const showSubject = !!moment.subject && moment.subject.toLowerCase() !== title.toLowerCase();
  const elapsedS = momentElapsedSeconds(moment.created_at ?? "", moment.peak_t, clock, tickMs);
  const scoreTotal = moment.score_total ?? 0;
  const confidence = moment.confidence ?? 0;
  const safetyFlags = moment.safety_flags ?? [];
  const statusTone = MOMENT_STATUS_TONE[moment.status] ?? "neutral";
  const statusLabel = MOMENT_STATUS_LABEL[moment.status] ?? moment.status ?? "detectată";
  const originLabel = MOMENT_ORIGIN_LABEL[moment.origin] ?? moment.origin ?? "local";

  return (
    <div data-testid="moment-card" data-moment-id={moment.id} className="flex min-h-0 flex-col gap-0.5 overflow-y-auto px-3 py-1 2xl:gap-1.5 2xl:py-2">
      <div className="flex items-start justify-between gap-2">
        <h3 className="min-w-0 truncate text-[16px] font-extrabold leading-tight text-ink" title={title}>
          {title}
        </h3>
        <StatusBadge testId="moment-card-status" tone={statusTone}>
          {statusLabel}
        </StatusBadge>
      </div>

      <div className="tabular flex min-w-0 items-center gap-x-1.5 whitespace-nowrap text-[14px] leading-tight text-ink-soft">
        <span className="shrink-0 font-semibold text-ink">{kindLabel}</span>
        <span
          className="min-w-0 truncate text-ink-soft"
          title={`${showSubject ? `${moment.subject} · ` : ""}${duration(moment.start_t)}–${duration(moment.end_t)} (vârf ${duration(moment.peak_t)})`}
        >
          {showSubject ? `· ${moment.subject} ` : ""}· {duration(moment.start_t)}–{duration(moment.end_t)} (vârf {duration(moment.peak_t)})
        </span>
        <span aria-hidden="true" className="shrink-0 text-ink-muted">·</span>
        <span data-testid="moment-card-origin" className="shrink-0 text-ink-soft">
          {originLabel}
        </span>
        <span aria-hidden="true" className="shrink-0 text-ink-muted">·</span>
        <span data-testid="moment-card-elapsed" className="shrink-0 text-ink-soft">
          {elapsedLabel(elapsedS)}
        </span>
      </div>

      <div className="grid grid-cols-[auto_minmax(0,1fr)] items-center gap-x-4 gap-y-1">
        <div className="flex flex-col items-start">
          <div data-testid="moment-card-score" className="tabular leading-none">
            <span className={cn("text-4xl font-extrabold tracking-tight", scoreTotal >= 70 ? "text-accent" : "text-ink")}>
              {Math.round(scoreTotal)}
            </span>
            <span className="ml-0.5 text-sm font-semibold text-ink-muted">/100</span>
          </div>
          <div data-testid="moment-card-confidence"
            className={cn("tabular mt-1.5 text-[14px] font-bold", confidence >= 0.6 ? "text-ink-soft" : "text-warn")}>
            {num(confidence, 2)} încredere
          </div>
        </div>

        <ul data-testid="moment-card-parts" className="flex flex-col gap-0.5">
          {SCORE_PARTS.map((p) => {
            const v = moment.score?.[p.key] ?? 0;
            const max = partMax(moment, p.key, p.max);
            return (
              <li key={p.key} className="grid grid-cols-[96px_minmax(0,1fr)_48px] items-center gap-x-2">
                <span className="truncate text-[14px] leading-none text-ink-soft 2xl:leading-tight">{p.shortLabel}</span>
                <div className="h-2 overflow-hidden rounded-full bg-panel-2">
                  <div
                    className={cn("h-full rounded-full", scoreTotal >= 70 ? "bg-accent/80" : "bg-ink-soft/65")}
                    style={{ width: `${max > 0 ? Math.min(100, (v / max) * 100) : 0}%` }}
                  />
                </div>
                <span className="tabular text-right text-[14px] font-semibold leading-none text-ink 2xl:leading-tight">
                  {max > 0 ? <>{num(v, 0)}<span className="text-ink-muted">/{num(max, 0)}</span></> : <span className="text-ink-muted">–</span>}
                </span>
              </li>
            );
          })}
        </ul>
      </div>

      {moment.reason && (
        <p data-testid="moment-card-reason" className="text-[14px] leading-tight text-ink-soft 2xl:leading-snug">
          {moment.reason}
        </p>
      )}

      {safetyFlags.length > 0 && (
        <div data-testid="moment-card-flags" className="flex flex-wrap items-center gap-1.5">
          {safetyFlags.map((flag) => (
            <StatusBadge key={flag} tone="warn" className="gap-1">
              <AlertTriangle className="size-3.5 shrink-0" />
              {SAFETY_FLAG_LABEL[flag] ?? flag}
            </StatusBadge>
          ))}
        </div>
      )}
    </div>
  );
}

/** Lista fazelor serii (cele mai noi sus) + Cartonașul fazei active (B5). */
export function MomentsPanel() {
  const [expanded, setExpanded] = useState(false);
  const rawMoments = useGreffier((s) => s.state?.moments);
  const clock = useGreffier((s) => s.state?.clock);
  const selectedMomentId = useGreffier((s) => s.selectedMomentId);
  const selectMoment = useGreffier((s) => s.selectMoment);

  const moments = useMemo(() => (rawMoments ? [...rawMoments].reverse() : []), [rawMoments]);
  const current = useMemo(
    () => activeMoment(rawMoments ? { moments: rawMoments } : null, selectedMomentId),
    [rawMoments, selectedMomentId],
  );
  const pendingCount = useMemo(
    () => moments.filter((m) => m.status === "pending" || m.status === "detected").length,
    [moments],
  );

  return (
    <PanelFrame testId="panel-moments" title="Fazele serii"
      aside={
        <>
          <button type="button" className="detailToggle" aria-expanded={expanded} onClick={() => setExpanded((v) => !v)}>
            {expanded ? "Lista fazelor" : "Detalii"}
          </button>
          <span className="tabular">
            {moments.length} {moments.length === 1 ? "fază" : "faze"}
            {pendingCount > 0 && ` · ${pendingCount} în așteptare`}
          </span>
        </>
      }>
      {moments.length === 0 || !clock ? (
        <EmptyState
          compact
          testId="moments-empty"
          icon={<Sparkles className="size-6" />}
          title="Nicio fază detectată încă"
          description="Când apare o fază nouă, se deschide singură aici cu scorul și motivul ei."
        />
      ) : (
        <div data-detail={expanded} className="phaseList grid h-full min-h-0 grid-cols-[minmax(165px,36%)_minmax(0,1fr)] divide-x divide-rule 2xl:grid-cols-[minmax(200px,35%)_minmax(0,1fr)]">
          <div data-testid="moments-list" className="min-h-0 overflow-y-auto divide-y divide-rule/80">
            {moments.map((m) => {
              const title = momentTitle(m);
              const active = current?.id === m.id;
              return (
                <div key={m.id} data-testid="moment-row" data-moment-id={m.id}
                  role="button" tabIndex={0} aria-selected={active}
                  onClick={() => selectMoment(m.id)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      selectMoment(m.id);
                    }
                  }}
                  className={cn(
                    "cursor-pointer px-3 py-2 outline-none transition-colors focus-visible:bg-panel-2",
                    active
                      ? "bg-accent/[0.16] shadow-[inset_4px_0_0_var(--color-accent)]"
                      : "even:bg-white/[0.02] hover:bg-panel-2",
                  )}>
                  <div className="flex items-center justify-between gap-2">
                    <span className="min-w-0 truncate text-[14px] font-bold text-ink" title={title}>{title}</span>
                    <span className={cn("tabular shrink-0 text-[15px] font-extrabold", (m.score_total ?? 0) >= 70 ? "text-accent" : "text-ink")}>
                      {Math.round(m.score_total ?? 0)}
                    </span>
                  </div>
                  <div className="tabular mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px]">
                    <span className="text-ink-soft">{m.created_at ? wallClock(m.created_at) : duration(m.start_t)}</span>
                    <span className="text-ink-muted">{MOMENT_ORIGIN_LABEL[m.origin] ?? m.origin ?? "local"}</span>
                    <StatusBadge tone={MOMENT_STATUS_TONE[m.status] ?? "neutral"} className="ml-auto">
                      {MOMENT_STATUS_LABEL[m.status] ?? m.status ?? "detectată"}
                    </StatusBadge>
                  </div>
                </div>
              );
            })}
          </div>

          {current && <MomentCard moment={current} clock={clock} />}
        </div>
      )}
    </PanelFrame>
  );
}
