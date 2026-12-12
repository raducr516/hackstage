// Spațiul Detectare (B10): de ce a fost aleasă o fază.
// Stânga: semnalele ultimelor 2-5 minute, un grafic mic pe semnal, pe aceeași axă a timpului (dataviz:
// o singură axă pe grafic, nicio axă dublă). Dreapta: vârful ales cu linia de jurnal care îl explică,
// scorul fazei în timp (doar din actualizările primite) și jurnalul serii cu căutare.
import { useLayoutEffect, useMemo, useState } from "react";
import { Radio, Search } from "lucide-react";
import { PanelFrame } from "@/components/PanelFrame";
import { StatusBadge } from "@/components/StatusBadge";
import type { JournalKind, JournalLine, Moment, ShowClock, Source } from "@/lib/contract";
import {
  activeMoment, KIND_LABEL, MOMENT_STATUS_LABEL, MOMENT_STATUS_TONE, momentTitle, SCORE_PARTS,
} from "@/lib/derive";
import {
  buildRows, explainPeak, fold, formatValue, isVisiblePeak, JOURNAL_KIND_LABEL, localMax, momentAt, peakIn, searchJournal,
  valueAt, viewWindow, type Pt, type RowKey, type SignalRow,
} from "@/lib/detect";
import { duration, num } from "@/lib/format";
import { cn } from "@/lib/utils";
import { tickStep } from "@/pages/montaj/timeline/model";
import { useGreffier, type ScorePoint } from "@/store/state";

const SPANS = [120, 180, 300] as const;
/** Culoarea liniilor: o singură serie pe grafic, deci o singură culoare (identitatea o dă titlul rândului). */
const LINE = "#5aa2f0";
const ACCENT = "#f2d24b";
const LABEL_W = 210;
/** Ascuns vizual, dar citit de cititorul de ecran (fără overflow, ca verificarea de text tăiat să nu-l prindă). */
const HIDDEN = "absolute h-px w-px whitespace-nowrap [clip-path:inset(50%)]";

interface Pick { t: number; rowKey: RowKey | null; seq?: number }

/** Mărimea unui element; ref prin callback, ca să măsoare și când elementul apare mai târziu. */
function useWidth<T extends HTMLElement>(): [(el: T | null) => void, number, number] {
  const [el, setEl] = useState<T | null>(null);
  const [size, setSize] = useState<[number, number]>([0, 0]);
  useLayoutEffect(() => {
    if (!el) return;
    const ro = new ResizeObserver(() => setSize([el.clientWidth, el.clientHeight]));
    ro.observe(el);
    setSize([el.clientWidth, el.clientHeight]);
    return () => ro.disconnect();
  }, [el]);
  return [setEl, size[0], size[1]];
}

/** Linia unei serii, cu min/max pe fiecare coloană de pixeli (vârfurile nu se pierd) și ruptă la goluri. */
function linePath(points: Pt[], x: (t: number) => number, y: (v: number) => number): string {
  if (!points.length) return "";
  const gaps = points.slice(1).map((p, i) => p.t - points[i].t).sort((p, q) => p - q);
  const step = gaps[Math.floor(gaps.length / 2)] ?? 1;
  const out: string[] = [];
  let col = Number.NaN; let lo: Pt | null = null; let hi: Pt | null = null; let prevT = Number.NaN;
  const flush = (start: boolean) => {
    if (!lo || !hi) return;
    const pair = lo.t <= hi.t ? [lo, hi] : [hi, lo];
    pair.forEach((p, k) => out.push(`${start && k === 0 ? "M" : "L"}${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`));
  };
  let start = true;
  for (const p of points) {
    const c = Math.round(x(p.t));
    const gap = Number.isFinite(prevT) && p.t - prevT > step * 3;
    if (c !== col || gap) {
      flush(start);
      start = gap || out.length === 0;
      col = c; lo = p; hi = p;
    } else {
      if (p.v < lo!.v) lo = p;
      if (p.v > hi!.v) hi = p;
    }
    prevT = p.t;
  }
  flush(start);
  return out.join("");
}

function SignalPlot({
  row, a, b, width, height, moments, selectedMomentId, pick, hoverT, onHover, onClick,
}: {
  row: SignalRow; a: number; b: number; width: number; height: number; moments: Moment[];
  selectedMomentId: string | null; pick: Pick | null; hoverT: number | null;
  onHover: (t: number | null) => void; onClick: (t: number, row: SignalRow) => void;
}) {
  const pps = width / Math.max(1, b - a);
  const x = (t: number) => (t - a) * pps;
  const vals = row.points.map((p) => p.v);
  let lo = vals.length ? Math.min(...vals) : 0;
  let hi = vals.length ? Math.max(...vals) : 1;
  if (row.floor != null) { lo = Math.min(lo, row.floor); hi = Math.max(hi, row.floor + 0.25); }
  if (hi - lo < row.minSpread) { const mid = (hi + lo) / 2; lo = mid - row.minSpread; hi = mid + row.minSpread; }
  if (hi - lo < 1e-9) { lo -= 1; hi += 1; }
  const pad = (hi - lo) * 0.12;
  const top = 6; const bottom = 4;
  const y = (v: number) => top + (1 - (v - (lo - pad)) / (hi + pad - (lo - pad))) * (height - top - bottom);
  const d = row.dots ? "" : linePath(row.points, x, y);
  const area = d && row.points.length > 1
    ? `${d}L${x(row.points[row.points.length - 1].t).toFixed(1)},${height}L${x(row.points[0].t).toFixed(1)},${height}Z` : "";
  const evToT = (e: React.MouseEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    return a + (e.clientX - r.left) / pps;
  };
  return (
    <svg
      width={width} height={height} className="block cursor-crosshair"
      data-testid="signal-plot" data-row={row.key}
      onMouseMove={(e) => onHover(evToT(e))} onMouseLeave={() => onHover(null)}
      onClick={(e) => onClick(evToT(e), row)}
    >
      {moments.map((m) => {
        const sel = m.id === selectedMomentId;
        return (
          <g key={m.id}>
            <rect x={x(m.start_t)} y={0} width={Math.max(2, x(m.end_t) - x(m.start_t))} height={height}
              fill={sel ? ACCENT : "#ffffff"} fillOpacity={sel ? 0.1 : 0.045} />
            <line x1={x(m.peak_t)} x2={x(m.peak_t)} y1={0} y2={height} stroke={sel ? ACCENT : "#8d8b86"}
              strokeWidth={sel ? 2 : 1} strokeDasharray={sel ? undefined : "3 3"} />
          </g>
        );
      })}
      <line x1={0} x2={width} y1={height - 0.5} y2={height - 0.5} stroke="#3f3f44" />
      {area && <path d={area} fill={LINE} fillOpacity={0.12} />}
      {d && <path d={d} fill="none" stroke={LINE} strokeWidth={2} strokeLinejoin="round" />}
      {row.dots && row.points.map((p) => (
        <circle key={p.t} data-testid="dot" data-v={p.v} cx={x(p.t)} cy={y(p.v)} r={4.5} fill={LINE} stroke="#1a1a1c" strokeWidth={2} />
      ))}
      {moments.map((m) => {
        const pk = peakIn(row.points, m.start_t, m.end_t, row.minSpread);
        if (!isVisiblePeak(pk)) return null;
        return (
          <circle key={`pk-${m.id}`} data-testid="row-peak" data-moment-id={m.id} data-row={row.key}
            cx={x(pk!.t)} cy={y(pk!.v)} r={5.5} fill={m.id === selectedMomentId ? ACCENT : "#f0efec"}
            stroke="#1a1a1c" strokeWidth={2} />
        );
      })}
      {pick && pick.rowKey === row.key && (() => {
        const p = valueAt(row.points, pick.t, 0.6);
        return p ? <circle data-testid="pick-peak" cx={x(p.t)} cy={y(p.v)} r={6} fill={ACCENT} stroke="#1a1a1c" strokeWidth={2} /> : null;
      })()}
      {pick && (
        <line x1={x(pick.t)} x2={x(pick.t)} y1={0} y2={height} stroke={ACCENT} strokeWidth={1.5} strokeOpacity={0.8} />
      )}
      {hoverT != null && (
        <line x1={x(hoverT)} x2={x(hoverT)} y1={0} y2={height} stroke="#f0efec" strokeOpacity={0.55} strokeWidth={1} />
      )}
    </svg>
  );
}

function RowLabel({ row, hoverT }: { row: SignalRow; hoverT: number | null }) {
  const shown = hoverT != null ? valueAt(row.points, hoverT, row.dots ? 3 : 2.5) : row.points[row.points.length - 1] ?? null;
  return (
    <div className="flex h-full min-w-0 flex-col justify-center gap-0.5 border-r border-rule px-3" style={{ width: LABEL_W }}>
      <div className="truncate text-[15px] font-bold text-ink" title={row.label}>{row.label}</div>
      {row.missing ? (
        <div className="truncate text-[13px] text-ink-muted" title={row.missing}>lipsește</div>
      ) : (
        <>
          <div data-testid="row-value" className="tabular truncate text-[15px] font-semibold text-ink-soft">
            {shown ? `${formatValue(row, shown.v)}` : "—"}
            <span className="ml-1.5 text-[13px] font-normal text-ink-muted">
              {shown ? (hoverT != null ? `la ${duration(shown.t)}` : "ultima") : ""}
            </span>
          </div>
          <div className="truncate text-[13px] text-ink-muted" title={row.origin}>{row.origin}</div>
        </>
      )}
    </div>
  );
}

function Axis({ a, b, width, nowT }: { a: number; b: number; width: number; nowT: number }) {
  const pps = width / Math.max(1, b - a);
  const step = tickStep(pps, 80);
  const ticks: number[] = [];
  for (let t = Math.ceil(a / step) * step; t <= b + 1e-6; t += step) ticks.push(t);
  return (
    <div className="relative h-7 border-t border-rule" style={{ width }}>
      {ticks.map((t) => {
        const left = (t - a) * pps;
        if (left < 18 || left > width - 22) return null;
        return (
          <span key={t} className="tabular absolute top-1 -translate-x-1/2 text-[13px] text-ink-muted" style={{ left }}>
            {duration(t)}
          </span>
        );
      })}
      {nowT >= a && nowT <= b && (
        <span className="absolute top-0 h-2 w-0.5 bg-ink-soft" style={{ left: (nowT - a) * pps }} title={`acum, ${duration(nowT)}`} />
      )}
    </div>
  );
}

function SignalsPanel({
  rows, a, b, nowT, moments, selectedMomentId, pick, onSelectMoment, onPick,
}: {
  rows: SignalRow[]; a: number; b: number; nowT: number; moments: Moment[]; selectedMomentId: string | null;
  pick: Pick | null; onSelectMoment: (m: Moment) => void; onPick: (p: Pick) => void;
}) {
  const [ref, width, height] = useWidth<HTMLDivElement>();
  const [hoverT, setHoverT] = useState<number | null>(null);
  const plotW = Math.max(0, width - LABEL_W);
  const rowH = Math.max(52, Math.floor((height - 28) / rows.length));
  const click = (t: number, row: SignalRow) => {
    const m = moments.find((x) => t >= x.start_t && t <= x.end_t);
    if (m) { onSelectMoment(m); return; }
    const radius = 14 / Math.max(1e-6, plotW / Math.max(1, b - a));
    const p = localMax(row.points, t, Math.max(radius, 1));
    if (p) onPick({ t: p.t, rowKey: row.key });
  };
  return (
    <div ref={ref} data-testid="signals" className="flex h-full min-h-0 flex-col overflow-y-auto overflow-x-hidden">
      {rows.map((row) => (
        <div key={row.key} data-testid="signal-row" data-row={row.key} data-missing={row.missing ? "1" : "0"}
          className="flex shrink-0 border-b border-rule/60" style={{ height: rowH }}>
          <RowLabel row={row} hoverT={hoverT} />
          <div className="relative min-w-0 flex-1">
            {plotW > 0 && (
              <SignalPlot row={row} a={a} b={b} width={plotW} height={rowH - 1} moments={moments}
                selectedMomentId={selectedMomentId} pick={pick} hoverT={hoverT} onHover={setHoverT} onClick={click} />
            )}
            {!row.missing && row.note && (
              <span data-testid="row-note" className="pointer-events-none absolute right-2 top-1 max-w-[70%] truncate rounded bg-panel/90 px-1.5 text-[13px] text-ink-muted" title={row.note}>
                {row.note}
              </span>
            )}
            {row.missing && (
              <div data-testid="row-missing" className="pointer-events-none absolute inset-0 flex items-center justify-center px-4">
                <span className="truncate rounded bg-panel px-2 text-[14px] text-ink-muted">{row.missing}</span>
              </div>
            )}
          </div>
        </div>
      ))}
      <div className="flex shrink-0">
        <div className="tabular flex items-center px-3 text-[13px] text-ink-muted" style={{ width: LABEL_W }}>
          {hoverT != null ? `cursor la ${duration(hoverT)}` : "timpul serii"}
        </div>
        {plotW > 0 && <Axis a={a} b={b} width={plotW} nowT={nowT} />}
      </div>
    </div>
  );
}

function JournalRef({ line, sources, testId, strong }: { line: JournalLine; sources: Source[]; testId?: string; strong?: boolean }) {
  const src = sources.find((s) => s.id === line.source_id)?.name;
  return (
    <div data-testid={testId} data-seq={line.seq}
      className={cn("flex min-w-0 items-baseline gap-2", strong && "border-l-2 border-accent pl-2")}>
      <span className="tabular shrink-0 text-[14px] font-semibold text-ink-soft">{duration(line.t)}</span>
      <span className="shrink-0 text-[13px] text-ink-muted">{JOURNAL_KIND_LABEL[line.kind]}</span>
      <span className={cn("min-w-0 flex-1", strong ? "text-[16px] font-semibold text-ink" : "truncate text-[14px] text-ink-soft")}
        title={line.text}>
        {line.text}
      </span>
      {src && <span className="max-w-[30%] shrink-0 truncate text-[13px] text-ink-muted" title={src}>{src}</span>}
    </div>
  );
}

function PeakCard({
  moment, pick, rows, journal, sources, moments, onSelectMoment,
}: {
  moment: Moment | null; pick: Pick | null; rows: SignalRow[]; journal: JournalLine[]; sources: Source[];
  moments: Moment[]; onSelectMoment: (m: Moment) => void;
}) {
  const t = pick ? pick.t : moment?.peak_t ?? null;
  const chosenSeq = pick?.seq ?? null;
  const exp = useMemo(() => (t == null ? null : explainPeak(journal, t, chosenSeq)), [journal, t, chosenSeq]);
  if (t == null || !exp) {
    return (
      <div data-testid="peak-empty" className="p-4 text-[15px] leading-relaxed text-ink-soft">
        Nicio fază încă. Apasă pe un vârf din grafic ca să vezi ce spune jurnalul în acea clipă.
      </div>
    );
  }
  const pickRow = pick?.rowKey ? rows.find((r) => r.key === pick.rowKey) ?? null : null;
  const pickVal = pickRow ? valueAt(pickRow.points, pick!.t, 0.6) : null;
  const pickMoment = pick ? momentAt(moments, pick.t) : null;
  const chosenLine = chosenSeq != null && exp.main?.seq === chosenSeq;
  const peaks = !pick && moment
    ? rows.map((r) => ({ r, pk: peakIn(r.points, moment.start_t, moment.end_t, r.minSpread) })).filter((x) => isVisiblePeak(x.pk))
    : [];
  return (
    <div data-testid="peak-card" data-moment-id={pick ? "" : moment?.id ?? ""} data-in-moment={pickMoment?.id ?? ""}
      className="flex flex-col gap-3 p-3">
      {pick ? (
        <div className="flex flex-col gap-1">
          <div className="flex items-start justify-between gap-2">
            <h3 className="min-w-0 truncate text-[18px] font-extrabold text-ink">
              {pickRow ? `Vârf: ${pickRow.label.toLowerCase()}` : "Linia aleasă din jurnal"}
            </h3>
            {pickMoment ? (
              <button type="button" data-testid="pick-moment" onClick={() => onSelectMoment(pickMoment)}
                className="tabular shrink-0 whitespace-nowrap rounded-sm px-2 py-1 text-[13px] font-bold leading-none text-ink-soft ring-1 ring-inset ring-rule hover:text-accent">
                în faza {duration(pickMoment.peak_t)} {KIND_LABEL[pickMoment.kind] ?? pickMoment.kind}
              </button>
            ) : (
              <StatusBadge testId="pick-no-moment" tone="neutral">în afara fazelor</StatusBadge>
            )}
          </div>
          <div className="tabular text-[15px] text-ink-soft">
            la {duration(pick.t)}{pickRow && pickVal ? ` · ${formatValue(pickRow, pickVal.v)}` : ""}
          </div>
        </div>
      ) : moment && (
        <div className="flex flex-col gap-1">
          <div className="flex items-start justify-between gap-2">
            <h3 className="min-w-0 truncate text-[18px] font-extrabold text-ink" title={momentTitle(moment)}>{momentTitle(moment)}</h3>
            <StatusBadge tone={MOMENT_STATUS_TONE[moment.status] ?? "neutral"}>{MOMENT_STATUS_LABEL[moment.status] ?? moment.status}</StatusBadge>
          </div>
          <div className="tabular flex flex-wrap items-baseline gap-x-2 text-[15px] text-ink-soft">
            <span className="font-semibold text-ink">{KIND_LABEL[moment.kind] ?? moment.kind}</span>
            <span>vârf la {duration(moment.peak_t)}</span>
            <span className="text-ink-muted">fereastra {duration(moment.start_t)}–{duration(moment.end_t)}</span>
          </div>
          <div className="tabular flex items-baseline gap-3">
            <span className={cn("text-3xl font-extrabold", moment.score_total >= 70 ? "text-accent" : "text-ink")}>
              {Math.round(moment.score_total)}<span className="ml-0.5 text-sm font-semibold text-ink-muted">/100</span>
            </span>
            <span className={cn("text-[14px] font-bold", moment.confidence >= 0.6 ? "text-ink-soft" : "text-warn")}>
              {num(moment.confidence, 2)} încredere
            </span>
          </div>
          {moment.reason && (
            <p className="text-[14px] leading-snug text-ink-soft">
              <span className="font-semibold text-ink-muted">Motivul motorului: </span>{moment.reason}
            </p>
          )}
        </div>
      )}

      <div className="flex flex-col gap-1.5">
        <h4 className="text-[13px] font-bold uppercase tracking-wide text-ink-muted">
          {chosenLine ? "Linia aleasă" : "Linia de jurnal de lângă vârf"}
        </h4>
        {exp.main ? (
          <>
            <JournalRef line={exp.main} sources={sources} testId="peak-journal-line" strong />
            <p data-testid="peak-journal-relation" className="tabular text-[13px] text-ink-muted">
              {chosenLine
                ? pickMoment
                  ? `În fereastra fazei, la ${signedS(exp.main.t - pickMoment.peak_t)} de vârful ei.`
                  : "În afara ferestrelor de fază."
                : `La ${signedS(exp.main.t - t)} de vârf: apropiere în timp, nu cauză dovedită.`}
              {pickRow ? ` Jurnalul nu spune că linia a produs vârful de ${pickRow.label.toLowerCase()}.` : ""}
            </p>
          </>
        ) : (
          <p data-testid="peak-journal-missing" className="text-[14px] text-warn">
            Nicio linie despre sunet, muzică sau scenă între 8 s înainte și 4 s după vârf.
          </p>
        )}
      </div>

      {!pick && moment && (
        <div className="flex flex-col gap-1">
          <h4 className="text-[13px] font-bold uppercase tracking-wide text-ink-muted">Semnalele cu vârf în fereastra fazei</h4>
          {peaks.length ? (
            <ul data-testid="peak-signals" className="flex flex-col gap-0.5">
              {peaks.map(({ r, pk }) => (
                <li key={r.key} className="tabular flex min-w-0 gap-2 text-[14px] text-ink-soft">
                  <span className="shrink-0 font-semibold text-ink">{r.label}</span>
                  <span className="truncate">
                    {formatValue(r, pk!.v)} la {duration(pk!.t)}, peste {Math.floor(pk!.rank * 100)} % din fereastră
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p data-testid="peak-signals-missing" className="text-[14px] text-ink-muted">
              Niciun semnal nu are un vârf clar în fereastra fazei (sau fereastra nu e în grafic).
            </p>
          )}
        </div>
      )}

      {exp.around.length > 0 && (
        <div className="flex flex-col gap-1">
          <h4 className="text-[13px] font-bold uppercase tracking-wide text-ink-muted">În jur</h4>
          {exp.around.map((j) => <JournalRef key={j.seq} line={j} sources={sources} />)}
        </div>
      )}
    </div>
  );
}

/** „−1,2 s” / „+0,4 s” / „0 s”. */
function signedS(d: number): string {
  if (Math.abs(d) < 0.05) return "0 s";
  return `${d > 0 ? "+" : "−"}${num(Math.abs(d), 1)} s`;
}

function ScoreHistory({ moment, points, nowT, clock }: { moment: Moment | null; points: ScorePoint[]; nowT: number; clock: ShowClock }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  if (!moment) {
    return <p data-testid="score-empty" className="p-3 text-[14px] text-ink-muted">Alege o fază ca să vezi cum a urcat scorul.</p>;
  }
  const unmeasured = moment.hall_measured === false;
  const reactionMax = moment.score_max?.reaction ?? SCORE_PARTS.find((p) => p.key === "reaction")!.max;
  const note = unmeasured || reactionMax === 0 ? "Reacția sălii: nemăsurată, punctele ei trec la celelalte părți." : null;
  if (points.length < 2) {
    const p = points[0];
    return (
      <div data-testid="score-single" className="flex flex-col gap-1 p-3 text-[14px] leading-snug text-ink-soft">
        <p>
          {p ? `Scorul a venit o singură dată: ${Math.round(p.score)} la ${duration(p.t)}.` : `Scorul de acum: ${Math.round(moment.score_total)}.`}
          {" "}Graficul apare când motorul trimite o actualizare a fazei.
        </p>
        {clock.mode === "live" ? null : <p className="text-ink-muted">În modul exemplu fazele se actualizează rar.</p>}
        {note && <p className="text-ink-muted">{note}</p>}
      </div>
    );
  }
  const H = 104;
  const t0 = points[0].t;
  const t1 = Math.max(points[points.length - 1].t, Math.min(nowT, points[points.length - 1].t + 60), t0 + 1);
  const W = Math.max(0, width - 64);
  const x = (t: number) => 34 + ((t - t0) / (t1 - t0)) * W;
  // marginea de sus lasă loc etichetei „100” (textul SVG trece de linia lui în sus)
  const y = (v: number) => 14 + (1 - v / 100) * (H - 22);
  let d = "";
  points.forEach((p, i) => {
    d += i === 0 ? `M${x(p.t)},${y(p.score)}` : `H${x(p.t)}V${y(p.score)}`;
  });
  d += `H${x(t1)}`;
  const first = points[0]; const last = points[points.length - 1];
  const changed = points.some((p) => p.score !== first.score);
  const statuses = points.map((p) => MOMENT_STATUS_LABEL[p.status] ?? p.status)
    .filter((s, i, arr) => i === 0 || s !== arr[i - 1]);
  return (
    <div data-testid="score-history" data-points={points.length} className="flex flex-col gap-1 p-3">
      <div ref={ref} className="w-full">
        {width > 0 && (
          <svg width={width} height={H} className="block" role="img"
            aria-label={`Scorul fazei de la ${duration(t0)} la ${duration(last.t)}: ${points.map((p) => Math.round(p.score)).join(", ")}`}>
            {[0, 70, 100].map((v) => (
              <g key={v}>
                <line x1={34} x2={34 + W} y1={y(v)} y2={y(v)} stroke={v === 70 ? "#8d8b86" : "#3f3f44"} strokeDasharray={v === 70 ? "4 4" : undefined} />
                <text x={28} y={y(v) + 4} textAnchor="end" fontSize={13} fill="#b0aea8">{v}</text>
              </g>
            ))}
            <path d={d} fill="none" stroke={ACCENT} strokeWidth={2} />
            {points.map((p, i) => (
              <circle key={i} cx={x(p.t)} cy={y(p.score)} r={4.5} fill={ACCENT} stroke="#1a1a1c" strokeWidth={2}>
                <title>{`${duration(p.t)}: ${Math.round(p.score)}, ${num(p.confidence, 2)} încredere, ${MOMENT_STATUS_LABEL[p.status] ?? p.status}`}</title>
              </circle>
            ))}
          </svg>
        )}
      </div>
      <p className="tabular text-[14px] leading-snug text-ink-soft">
        {changed
          ? `De la ${Math.round(first.score)} la ${Math.round(last.score)} între ${duration(first.t)} și ${duration(last.t)}.`
          : `Scorul a rămas ${Math.round(first.score)} între ${duration(first.t)} și ${duration(last.t)}.`}
        {statuses.length > 1 ? ` Starea: ${statuses.join(" → ")}.` : ""}
      </p>
      {note && <p className="text-[13px] text-ink-muted">{note}</p>}
    </div>
  );
}

function highlight(text: string, query: string) {
  const words = fold(query).split(/\s+/).filter(Boolean);
  if (!words.length) return text;
  const folded = fold(text);
  // fold păstrează lungimea pentru literele românești (o literă + semn combinat → o literă)
  if (folded.length !== text.length) return text;
  const marks = new Array<boolean>(text.length).fill(false);
  for (const w of words) {
    for (let i = folded.indexOf(w); i >= 0; i = folded.indexOf(w, i + 1)) for (let k = i; k < i + w.length; k++) marks[k] = true;
  }
  const out: React.ReactNode[] = [];
  let i = 0;
  while (i < text.length) {
    let j = i;
    while (j < text.length && marks[j] === marks[i]) j++;
    out.push(marks[i] ? <mark key={i} className="rounded-sm bg-accent/25 text-ink">{text.slice(i, j)}</mark> : text.slice(i, j));
    i = j;
  }
  return out;
}

const KIND_FILTERS: (JournalKind | "all")[] = ["all", "sound", "music", "scene", "speech", "marker", "system"];

function JournalPanel({
  journal, sources, selectedSeq, onPickLine,
}: { journal: JournalLine[]; sources: Source[]; selectedSeq: number | null; onPickLine: (j: JournalLine) => void }) {
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState<JournalKind | "all">("all");
  const sourceName = (id?: string | null) => sources.find((s) => s.id === id)?.name ?? "";
  const lines = useMemo(() => searchJournal(journal, query, kind, sourceName), [journal, query, kind, sources]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex shrink-0 items-center gap-2 border-b border-rule p-2">
        <label className="relative min-w-0 flex-1">
          <span className={HIDDEN}>Caută în jurnal</span>
          <Search aria-hidden className="pointer-events-none absolute left-2 top-1/2 size-4 -translate-y-1/2 text-ink-muted" />
          <input data-testid="journal-search" type="search" value={query} onChange={(e) => setQuery(e.target.value)}
            placeholder="Caută: drop, sala, 1:32…"
            className="h-9 w-full rounded bg-panel-2 pl-8 pr-2 text-[15px] text-ink placeholder:text-ink-muted ring-1 ring-rule focus-visible:outline-2 focus-visible:outline-accent" />
        </label>
        <select data-testid="journal-kind" value={kind} onChange={(e) => setKind(e.target.value as JournalKind | "all")}
          aria-label="Tipul liniilor"
          className="h-9 shrink-0 rounded bg-panel-2 px-2 text-[15px] text-ink ring-1 ring-rule focus-visible:outline-2 focus-visible:outline-accent">
          {KIND_FILTERS.map((k) => <option key={k} value={k}>{k === "all" ? "toate" : JOURNAL_KIND_LABEL[k]}</option>)}
        </select>
      </div>
      <div className="tabular shrink-0 px-3 py-1 text-[13px] text-ink-muted" data-testid="journal-count">
        {lines.length} din {journal.length} linii
      </div>
      <ul data-testid="journal-list" className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden">
        {journal.length === 0 && <li className="p-3 text-[14px] text-ink-muted">Jurnalul e gol: seara nu a scris încă nimic.</li>}
        {journal.length > 0 && lines.length === 0 && (
          <li data-testid="journal-none" className="p-3 text-[14px] text-ink-muted">Nicio linie nu se potrivește.</li>
        )}
        {lines.map((j) => {
          const src = sourceName(j.source_id);
          return (
            <li key={j.seq}>
              <button type="button" data-testid="journal-line" data-seq={j.seq} onClick={() => onPickLine(j)}
                className={cn("flex w-full min-w-0 items-baseline gap-2 border-b border-rule/50 px-3 py-1.5 text-left hover:bg-white/5 focus-visible:outline-2 focus-visible:outline-accent",
                  selectedSeq === j.seq && "bg-accent/10")}>
                <span className="tabular w-11 shrink-0 text-[14px] font-semibold text-ink-soft">{duration(j.t)}</span>
                <span className="w-14 shrink-0 text-[13px] text-ink-muted">{JOURNAL_KIND_LABEL[j.kind]}</span>
                <span className="min-w-0 flex-1 text-[14px] leading-snug text-ink">{highlight(j.text, query)}</span>
                {src && <span className="max-w-[28%] shrink-0 truncate text-[13px] text-ink-muted" title={src}>{src}</span>}
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export function Detectare() {
  const state = useGreffier((s) => s.state);
  const selectedMomentId = useGreffier((s) => s.selectedMomentId);
  const selectMoment = useGreffier((s) => s.selectMoment);
  const momentScores = useGreffier((s) => s.momentScores);
  const [span, setSpan] = useState<number>(180);
  const [center, setCenter] = useState<number | null>(null);
  const [pick, setPick] = useState<Pick | null>(null);

  const nowT = state?.clock.now_t ?? 0;
  const [a, b] = viewWindow(nowT, span, center);
  const moments = useMemo(() => (state?.moments ?? []).filter((m) => m.status !== "dropped"), [state?.moments]);
  const rows = useMemo(
    () => (state ? buildRows(state.signals, state.sources, state.journal, state.moments, a, b) : []),
    [state, a, b],
  );

  if (!state) {
    return (
      <main className="flex flex-1 items-center justify-center p-8">
        <h1 className={HIDDEN}>Detectare</h1>
        <p data-testid="detect-waiting" className="text-lg text-ink-soft">Se așteaptă starea serii de la server…</p>
      </main>
    );
  }

  const moment = pick ? null : activeMoment({ moments }, selectedMomentId);
  const inView = moments.filter((m) => m.end_t >= a && m.start_t <= b);
  const follow = center == null;
  const liveWindow = viewWindow(nowT, span, null);
  const focus = (t: number) => setCenter(t >= liveWindow[0] + 5 && t <= liveWindow[1] ? null : t);
  const chooseMoment = (m: Moment) => { setPick(null); selectMoment(m.id); focus(m.peak_t); };
  const choosePick = (p: Pick) => { setPick(p); focus(p.t); };
  const noSignals = rows.every((r) => r.missing);
  const recentMoments = moments.slice(-6);

  return (
    <main data-testid="space-Detectare" className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_minmax(380px,31%)] gap-px bg-rule">
      <h1 className={HIDDEN}>Detectare</h1>
      <PanelFrame
        testId="detect-signals"
        title={`Semnalele, ${duration(a)}–${duration(b)}`}
        aside={(
          <>
            <div role="group" aria-label="Fereastra" className="flex overflow-hidden rounded ring-1 ring-rule">
              {SPANS.map((s) => (
                <button key={s} type="button" data-testid={`span-${s / 60}`} onClick={() => setSpan(s)} aria-pressed={span === s}
                  className={cn("px-2.5 py-0.5 text-[14px] font-semibold", span === s ? "bg-panel-2 text-accent" : "text-ink-soft hover:text-ink")}>
                  {s / 60} min
                </button>
              ))}
            </div>
            {follow ? (
              <StatusBadge testId="detect-live" tone={state.clock.mode === "live" ? "ok" : "neutral"}>
                <Radio aria-hidden className="mr-1 size-3.5" />{state.clock.mode === "live" ? "live" : "exemplu"} · urmărește
              </StatusBadge>
            ) : (
              <button type="button" data-testid="detect-back-live" onClick={() => setCenter(null)}
                className="rounded px-2.5 py-0.5 text-[14px] font-semibold text-ink-soft ring-1 ring-rule hover:text-accent">
                Înapoi la acum
              </button>
            )}
          </>
        )}
      >
        <div className="flex h-full min-h-0 flex-col">
          <div className="flex shrink-0 items-center gap-2 border-b border-rule px-3 py-1.5" data-testid="moment-chips">
            <span className="shrink-0 text-[14px] font-semibold text-ink-muted">Fazele</span>
            {recentMoments.length === 0 && <span className="text-[14px] text-ink-muted">niciuna încă</span>}
            {recentMoments.map((m) => {
              const sel = !pick && moment?.id === m.id;
              return (
                <button key={m.id} type="button" data-testid="moment-chip" data-moment-id={m.id} onClick={() => chooseMoment(m)}
                  aria-pressed={sel}
                  className={cn("tabular shrink-0 whitespace-nowrap rounded px-2 py-0.5 text-[14px] ring-1 ring-inset",
                    sel ? "bg-accent/15 font-bold text-accent ring-accent/50" : "text-ink-soft ring-rule hover:text-ink")}>
                  {duration(m.peak_t)} {KIND_LABEL[m.kind] ?? m.kind} · {Math.round(m.score_total)}
                </button>
              );
            })}
            {moments.length > recentMoments.length && (
              <select data-testid="moment-select" aria-label="Toate fazele serii"
                value={!pick && moment && !recentMoments.includes(moment) ? moment.id : ""}
                onChange={(e) => { const m = moments.find((x) => x.id === e.target.value); if (m) chooseMoment(m); }}
                className="ml-auto h-7 min-w-0 shrink rounded bg-panel-2 px-2 text-[14px] text-ink ring-1 ring-rule focus-visible:outline-2 focus-visible:outline-accent">
                <option value="">toate fazele ({moments.length})</option>
                {moments.map((m) => (
                  <option key={m.id} value={m.id}>
                    {duration(m.peak_t)} {KIND_LABEL[m.kind] ?? m.kind} · {Math.round(m.score_total)}
                  </option>
                ))}
              </select>
            )}
          </div>
          {noSignals && (
            <p data-testid="detect-no-signals" className="shrink-0 border-b border-rule bg-warn/10 px-3 py-1.5 text-[14px] text-warn">
              Motorul nu a trimis încă semnale. Graficele apar când pornește analiza.
            </p>
          )}
          <div className="min-h-0 flex-1">
            <SignalsPanel rows={rows} a={a} b={b} nowT={nowT} moments={inView}
              selectedMomentId={moment?.id ?? null} pick={pick} onSelectMoment={chooseMoment} onPick={choosePick} />
          </div>
        </div>
      </PanelFrame>
      <div className="grid min-h-0 grid-rows-[minmax(0,1.25fr)_auto_minmax(0,1fr)] gap-px">
        <PanelFrame testId="detect-peak" title="Vârful ales">
          <PeakCard moment={moment} pick={pick} rows={rows} journal={state.journal} sources={state.sources}
            moments={moments} onSelectMoment={chooseMoment} />
        </PanelFrame>
        <section data-testid="detect-score" className="bg-panel">
          <header className="flex h-9 items-center border-b border-rule px-3">
            <h2 className="truncate text-[15px] font-bold text-ink">Scorul fazei în timp</h2>
          </header>
          <ScoreHistory moment={moment} points={moment ? momentScores[moment.id] ?? [] : []} nowT={nowT} clock={state.clock} />
        </section>
        <PanelFrame testId="detect-journal" title="Jurnalul serii">
          <JournalPanel journal={state.journal} sources={state.sources} selectedSeq={pick?.seq ?? null}
            onPickLine={(j) => choosePick({ t: j.t, rowKey: null, seq: j.seq })} />
        </PanelFrame>
      </div>
    </main>
  );
}
