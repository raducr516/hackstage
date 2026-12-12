import { useEffect, useState } from "react";
import { getProgramPlayback, subscribeProgramPlayback, useGrefier } from "@/store/state";
import { PanelFrame } from "@/components/PanelFrame";
import { StatusBadge } from "@/components/StatusBadge";
import { activeEdit, ANGLE_LABEL, barAt, cutIndexAt, programClip } from "@/lib/derive";
import { duration, num, wallClock } from "@/lib/format";
import { cn } from "@/lib/utils";

/** „De ce așa”: cadrele montajului din Program (sau ale fazei în lucru), cu clic spre Program + Cronologie. */
export function WhyPanel() {
  const state = useGrefier((s) => s.state);
  const selectedId = useGrefier((s) => s.selectedClipId);
  const selectedMomentId = useGrefier((s) => s.selectedMomentId);
  const programSeek = useGrefier((s) => s.programSeek);
  const seekProgram = useGrefier((s) => s.seekProgram);
  const clip = programClip(state, selectedId);
  const edit = activeEdit(state, selectedId, selectedMomentId);
  const [playbackCut, setPlaybackCut] = useState<number | null>(null);

  // Sincronizare inversă la redare: urmărește poziția <video> fără să declanșeze un seek în buclă.
  useEffect(() => {
    const sync = () => {
      if (!edit || !clip) {
        setPlaybackCut((cur) => (cur === null ? cur : null));
        return;
      }
      const pb = getProgramPlayback();
      if (pb.clipId !== clip.id || pb.currentTime == null) {
        setPlaybackCut((cur) => (cur === null ? cur : null));
        return;
      }
      if (!pb.playing && pb.currentTime <= 0.01) {
        setPlaybackCut((cur) => (cur === null ? cur : null));
        return;
      }
      const idx = cutIndexAt(edit, pb.currentTime);
      setPlaybackCut((cur) => (cur === idx ? cur : idx));
    };
    sync();
    return subscribeProgramPlayback(sync);
  }, [clip, edit]);

  const seekMatches = !!programSeek && (
    (!!clip && programSeek.clipId === clip.id) || (!!edit && programSeek.editId === edit.id)
  );
  const seekCut = seekMatches ? programSeek.cutIndex : null;
  const activeCut = playbackCut ?? seekCut;
  const sources = state?.sources ?? [];
  const beats = edit ? state?.beats.find((b) => b.source_id === edit.audio_source_id) : undefined;
  const sourceName = (id: string) => sources.find((s) => s.id === id)?.name ?? id;

  const jumpToCut = (index: number, startT: number) => {
    if (!edit) return;
    const offsetS = Math.max(0, startT - edit.clip_start_t);
    const clipForEdit = clip && clip.edit_id === edit.id
      ? clip
      : state?.clips.find((c) => c.edit_id === edit.id) ?? null;
    seekProgram(clipForEdit?.id ?? null, offsetS, index, { editId: edit.id, focusTimeline: true });
  };

  return (
    <PanelFrame testId="panel-why" title="De ce așa"
      aside={edit && (
        <span className="tabular">
          {edit.tempo_bpm ? `${num(edit.tempo_bpm, 0)} BPM` : "fără ritm"} · {edit.cuts.length} cadre
        </span>
      )}>
      {!edit ? (
        <p className="p-4 text-ink-muted">
          {clip ? "Clipul din Program nu are montaj: e tăiat dintr-o singură sursă." : "Alege un clip ca să vezi de ce e montat așa."}
        </p>
      ) : (
        <table data-testid="why-table" className="tabular w-full border-collapse text-[14px]">
          <thead className="sticky top-0 bg-panel text-left text-ink-muted">
            <tr className="border-b border-rule">
              <th className="whitespace-nowrap px-3 py-1.5 font-semibold">În clip</th>
              <th className="whitespace-nowrap px-2 py-1.5 font-semibold">Măsura</th>
              <th className="whitespace-nowrap px-2 py-1.5 font-semibold">Unghiul</th>
              <th className="whitespace-nowrap px-2 py-1.5 text-right font-semibold">Bătăi</th>
              <th className="whitespace-nowrap px-2 py-1.5 text-right font-semibold">Sec.</th>
              <th className="whitespace-nowrap w-full px-3 py-1.5 font-semibold">Motivul</th>
            </tr>
          </thead>
          <tbody>
            {edit.cuts.map((c, i) => {
              const bar = barAt(beats, c.start_t, edit.tempo_bpm);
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
                    "cursor-pointer border-b border-rule/80 align-middle outline-none transition-colors focus-visible:bg-panel-2 focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-accent",
                    isActive
                      ? "bg-accent/[0.16] shadow-[inset_3px_0_0_var(--color-accent)]"
                      : "hover:bg-panel-2",
                  )}>
                  <td className="whitespace-nowrap px-3 py-1.5 text-ink-soft">{duration(c.start_t - edit.clip_start_t)}</td>
                  <td className="whitespace-nowrap px-2 py-1.5 text-ink">{bar ?? "–"}</td>
                  <td className="whitespace-nowrap px-2 py-1.5">
                    <span className="font-semibold text-ink">{ANGLE_LABEL[c.angle] ?? c.angle}</span>
                    <span className="ml-2 text-[13px] text-ink-muted">{sourceName(c.source_id)}</span>
                  </td>
                  <td className="whitespace-nowrap px-2 py-1.5 text-right text-ink">{num(c.beats, c.beats % 1 ? 1 : 0)}</td>
                  <td className="whitespace-nowrap px-2 py-1.5 text-right text-ink">{num(c.end_t - c.start_t, 2)}</td>
                  <td className="px-3 py-1.5 text-ink-soft">
                    {c.reason}
                    {c.borrowed && state && (
                      <StatusBadge testId="borrowed" tone="warn" className="ml-2">
                        împrumutat · {wallClock(state.clock.started_at, c.start_t)}
                      </StatusBadge>
                    )}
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
