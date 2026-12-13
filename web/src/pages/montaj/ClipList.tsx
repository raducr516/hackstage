import { Clapperboard } from "lucide-react";
import { useGreffier } from "@/store/state";
import { EmptyState } from "@/components/EmptyState";
import { PanelFrame } from "@/components/PanelFrame";
import { StatusBadge } from "@/components/StatusBadge";
import { CLIP_STATUS_LABEL, clipMoment, momentTitle, programTarget, RIGHTS_SHORT, STATUS_TONE } from "@/lib/derive";
import { num, wallClock } from "@/lib/format";
import { cn } from "@/lib/utils";

/** „Clipurile serii”: coada, cel mai nou sus; un clic îl pune în Program. */
export function ClipListPanel() {
  const state = useGreffier((s) => s.state);
  const selectedId = useGreffier((s) => s.selectedClipId);
  const selectedMomentId = useGreffier((s) => s.selectedMomentId);
  const select = useGreffier((s) => s.selectClip);
  const current = programTarget(state, selectedId, selectedMomentId).clip;
  const clips = [...(state?.clips ?? [])].reverse();
  const ready = clips.filter((c) => c.status === "ready").length;

  return (
    <PanelFrame testId="panel-clips" title="Clipurile serii"
      aside={<span className="tabular">{clips.length} clipuri · {ready} gata</span>}>
      {clips.length === 0 ? (
        <EmptyState
          compact
          testId="clips-empty"
          icon={<Clapperboard className="size-6" />}
          title="Niciun clip încă"
          description="Clipurile apar aici automat după ce trec verificarea."
        />
      ) : (
        <table data-testid="clip-table" className="tabular w-full border-collapse text-[14px]">
          <thead className="sticky top-0 bg-panel text-left text-ink-muted">
            <tr className="border-b border-rule">
              <th className="whitespace-nowrap px-3 py-2 font-semibold">Ora</th>
              <th className="whitespace-nowrap w-full px-2 py-2 font-semibold">Faza</th>
              <th className="whitespace-nowrap px-2 py-2 text-right font-semibold">Scor</th>
              <th className="whitespace-nowrap px-2 py-2 text-right font-semibold">Durata</th>
              <th className="whitespace-nowrap px-2 py-2 font-semibold">Starea</th>
              <th className="whitespace-nowrap px-3 py-2 font-semibold">Drepturi</th>
            </tr>
          </thead>
          <tbody>
            {clips.map((c) => {
              const m = clipMoment(state, c);
              const active = current?.id === c.id;
              return (
                <tr key={c.id} data-testid="clip-row" data-clip-id={c.id} aria-selected={active} tabIndex={0}
                  onClick={() => select(c.id)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); select(c.id); } }}
                  className={cn("cursor-pointer border-b border-rule/80 outline-none focus-visible:bg-panel-2",
                    active ? "bg-accent/[0.18] shadow-[inset_4px_0_0_var(--color-accent)]" : "even:bg-white/[0.02] hover:bg-panel-2")}>
                  <td className="whitespace-nowrap px-3 py-2 text-ink-soft">{wallClock(c.created_at)}</td>
                  <td className="max-w-0 truncate px-2 py-2 font-semibold text-ink" title={momentTitle(m, c)}>
                    {c.rehearsal && <StatusBadge testId="clip-row-rehearsal" tone="neutral" className="mr-1.5 align-middle">de la repetiție</StatusBadge>}
                    {momentTitle(m, c)}
                  </td>
                  <td className="whitespace-nowrap px-2 py-2 text-right text-ink">{m ? Math.round(m.score_total) : "–"}</td>
                  <td className="whitespace-nowrap px-2 py-2 text-right text-ink-soft">{num(c.duration_s, 1)} s</td>
                  <td className="whitespace-nowrap px-2 py-2">
                    <StatusBadge testId="clip-row-status" tone={STATUS_TONE[c.status]}>{CLIP_STATUS_LABEL[c.status]}</StatusBadge>
                  </td>
                  <td className={cn("whitespace-nowrap px-3 py-2", c.rights === "organizer_preview" ? "text-warn" : "text-ink-muted")}>
                    {RIGHTS_SHORT[c.rights]}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </PanelFrame>
  );
}
