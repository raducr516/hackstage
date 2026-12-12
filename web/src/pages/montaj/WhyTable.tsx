import { useGrefier } from "@/store/state";
import { PanelFrame } from "@/components/PanelFrame";
import { ANGLE_LABEL, barAt, clipEdit, programClip } from "@/lib/derive";
import { duration, num, wallClock } from "@/lib/format";

/** „De ce așa”: cadrele montajului din Program, cu măsura, unghiul, durata și motivul. */
export function WhyPanel() {
  const state = useGrefier((s) => s.state);
  const selectedId = useGrefier((s) => s.selectedClipId);
  const clip = programClip(state, selectedId);
  const edit = clipEdit(state, clip);
  const sources = state?.sources ?? [];
  const beats = edit ? state?.beats.find((b) => b.source_id === edit.audio_source_id) ?? state?.beats[0] : undefined;
  const sourceName = (id: string) => sources.find((s) => s.id === id)?.name ?? id;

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
              return (
                <tr key={i} data-testid="why-row" className="border-b border-rule/60 align-top hover:bg-panel-2">
                  <td className="whitespace-nowrap px-3 py-1.5 text-ink-soft">{duration(c.start_t - edit.clip_start_t)}</td>
                  <td className="whitespace-nowrap px-2 py-1.5 text-ink">{bar ?? "–"}</td>
                  <td className="whitespace-nowrap px-2 py-1.5">
                    <span className="font-semibold text-ink">{ANGLE_LABEL[c.angle] ?? c.angle}</span>
                    <span className="block text-xs text-ink-muted">{sourceName(c.source_id)}</span>
                  </td>
                  <td className="whitespace-nowrap px-2 py-1.5 text-right text-ink">{num(c.beats, c.beats % 1 ? 1 : 0)}</td>
                  <td className="whitespace-nowrap px-2 py-1.5 text-right text-ink">{num(c.end_t - c.start_t, 2)}</td>
                  <td className="px-3 py-1.5 text-ink-soft">
                    {c.reason}
                    {c.borrowed && state && (
                      <span data-testid="borrowed" className="ml-2 whitespace-nowrap rounded-sm bg-warn/15 px-1.5 text-xs font-bold text-warn">
                        împrumutat · {wallClock(state.clock.started_at, c.start_t)}
                      </span>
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
