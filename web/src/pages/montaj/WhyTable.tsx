import { useEffect, useState } from "react";
import { Film } from "lucide-react";
import { getProgramPlayback, subscribeProgramPlayback, useGreffier } from "@/store/state";
import { EmptyState } from "@/components/EmptyState";
import { PanelFrame } from "@/components/PanelFrame";
import { StatusBadge } from "@/components/StatusBadge";
import { ANGLE_LABEL, barAt, cutIndexAt, playbackOffsetS, programTarget, shotCountLabel } from "@/lib/derive";
import { duration, num, wallClock } from "@/lib/format";
import { cn } from "@/lib/utils";

/** „De ce așa”: cadrele montajului din Program (sau ale fazei în lucru), cu clic spre Program + Cronologie. */
export function WhyPanel() {
  const state = useGreffier((s) => s.state);
  const selectedId = useGreffier((s) => s.selectedClipId);
  const selectedMomentId = useGreffier((s) => s.selectedMomentId);
  const programSeek = useGreffier((s) => s.programSeek);
  const seekProgram = useGreffier((s) => s.seekProgram);
  const { clip, edit } = programTarget(state, selectedId, selectedMomentId);
  const [playbackCut, setPlaybackCut] = useState<number | null>(null);

  // Sincronizare inversă la redare și pauză (inclusiv la t === 0): urmărește poziția <video> fără buclă de seek.
  useEffect(() => {
    const sync = () => {
      const offsetS = playbackOffsetS(getProgramPlayback(), clip, edit);
      if (!edit || offsetS == null) {
        setPlaybackCut((cur) => (cur === null ? cur : null));
        return;
      }
      const idx = cutIndexAt(edit, offsetS);
      setPlaybackCut((cur) => (cur === idx ? cur : idx));
    };
    sync();
    return subscribeProgramPlayback(sync);
  }, [clip, edit]);

  const seekMatches = !!programSeek && !!edit && (
    programSeek.editId === edit.id || (!!clip && clip.edit_id === edit.id && programSeek.clipId === clip.id)
  );
  const seekCut = seekMatches ? programSeek.cutIndex : null;
  const activeCut = playbackCut ?? seekCut;
  const sources = state?.sources ?? [];
  const beats = edit ? state?.beats.find((b) => b.source_id === edit.audio_source_id) : undefined;
  const sourceName = (id: string) => sources.find((s) => s.id === id)?.name ?? id;
  // imaginea de umplutură (0.19.0) nu are oră pe ceasul serii: nu e „împrumutată” din alt moment al ei
  const isFill = (id: string) => sources.find((s) => s.id === id)?.fill === true;

  const jumpToCut = (index: number, startT: number) => {
    if (!edit) return;
    const offsetS = Math.max(0, startT - edit.clip_start_t);
    const clipForEdit = clip && clip.edit_id === edit.id
      ? clip
      : state?.clips.find((c) => c.edit_id === edit.id && c.status !== "rejected") ?? null;
    seekProgram(clipForEdit?.id ?? null, offsetS, index, { editId: edit.id, focusTimeline: true });
  };

  return (
    <PanelFrame testId="panel-why" title="De ce așa"
      aside={edit && (
        <span className="tabular">
          {edit.tempo_bpm ? `${num(edit.tempo_bpm, 0)} BPM` : "fără ritm"} · {shotCountLabel(edit)}
        </span>
      )}>
      {!edit ? (
        <EmptyState
          compact
          testId="why-empty"
          icon={<Film className="size-6" />}
          title={clip?.rehearsal ? "Clip de la repetiție" : clip ? "Clip tăiat dintr-o singură sursă" : "Niciun montaj selectat"}
          description={clip?.rehearsal
            ? "Cadrele și motivele lui au rămas în seara repetiției."
            : clip
            ? "Clipul din Program nu are tăieturi între unghiuri."
            : "Alege un clip din listă ca să vezi cadrele și motivul fiecărei tăieturi."}
        />
      ) : (
        <table data-testid="why-table" className="tabular w-full border-collapse text-[14px]">
          <thead className="sticky top-0 bg-panel text-left text-ink-muted">
            <tr className="border-b border-rule">
              <th className="whitespace-nowrap px-3 py-1 font-semibold">În clip</th>
              <th className="whitespace-nowrap px-2 py-1 font-semibold">Măsura</th>
              <th className="whitespace-nowrap px-2 py-1 font-semibold">Unghiul</th>
              <th className="whitespace-nowrap px-2 py-1 text-right font-semibold">Bătăi</th>
              <th className="whitespace-nowrap px-2 py-1 text-right font-semibold">Sec.</th>
              <th className="whitespace-nowrap w-full px-3 py-1 font-semibold">Motivul</th>
            </tr>
          </thead>
          <tbody>
            {edit.cuts.map((c, i) => {
              const bar = edit.tempo_bpm != null ? barAt(beats, c.start_t, edit.tempo_bpm) : null;
              const isActive = activeCut === i;
              return (
                <tr key={i} data-testid="why-row" data-cut-index={i} data-active={isActive ? "true" : undefined}
                  role="button" tabIndex={0} aria-pressed={isActive}
                  onClick={() => jumpToCut(i, c.start_t)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      jumpToCut(i, c.start_t);
                    }
                  }}
                  className={cn(
                    "group cursor-pointer border-b border-rule/80 align-middle outline-none transition-colors focus-visible:bg-panel-2 focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-accent",
                    isActive
                      ? "bg-accent/20 shadow-[inset_4px_0_0_var(--color-accent)]"
                      : "even:bg-white/[0.02] hover:bg-panel-2",
                  )}>
                  <td className={cn(
                    "whitespace-nowrap px-3 py-1 transition-colors",
                    isActive ? "font-semibold text-accent" : "text-ink-soft group-hover:text-accent",
                  )}>
                    <span aria-hidden="true" className={cn("mr-1 inline-block text-[13px]", isActive ? "text-accent" : "text-ink-muted/70 group-hover:text-accent")}>▸</span>
                    {duration(c.start_t - edit.clip_start_t)}
                  </td>
                  <td className="whitespace-nowrap px-2 py-1 text-ink">{bar ?? "–"}</td>
                  <td className="whitespace-nowrap px-2 py-1">
                    <span className="font-semibold text-ink">{ANGLE_LABEL[c.angle] ?? c.angle}</span>
                    <span className="ml-2 text-sm text-ink-soft">{sourceName(c.source_id)}</span>
                  </td>
                  <td className="whitespace-nowrap px-2 py-1 text-right text-ink">
                    {edit.tempo_bpm != null ? num(c.beats, c.beats % 1 ? 1 : 0) : "–"}
                  </td>
                  <td className="whitespace-nowrap px-2 py-1 text-right text-ink">{num(c.end_t - c.start_t, 2)}</td>
                  <td className="px-3 py-1 text-ink">
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                      <span>{c.reason}</span>
                      {isFill(c.source_id) ? (
                        <StatusBadge testId="fill-cut" tone="neutral">umplutură</StatusBadge>
                      ) : c.borrowed && state && (
                        <StatusBadge testId="borrowed" tone="warn">
                          împrumutat · {wallClock(state.clock.started_at, c.picture_start_t ?? c.start_t)}
                        </StatusBadge>
                      )}
                    </div>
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
