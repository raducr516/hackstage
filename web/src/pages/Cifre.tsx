// Pagina Cifre (B12): cifrele serii din contract, câteva calculate aici din clipuri (cu n), ce lipsește
// de la A13 și graficul suprapunerii dintre fazele aplicației și harta „cele mai reluate momente”.
// Fiecare bloc spune de unde vin datele: exemplu (fixtures, inventate), server live sau lipsă.
// dataviz: două benzi pe aceeași axă a timpului (fără axă dublă), legendă, etichete doar pe primele 3
// vârfuri, indicator la trecerea cu mouse-ul, tabel cu aceleași date dedesubt.
import { useLayoutEffect, useMemo, useState, type ChangeEvent } from "react";
import { FileUp, X } from "lucide-react";
import { StatusBadge, type Tone } from "@/components/StatusBadge";
import type { Moment, State } from "@/lib/contract";
import { KIND_LABEL, MOMENT_STATUS_LABEL } from "@/lib/derive";
import {
  A13_MISSING, derive, isExampleReplayed, parseReplayed, peakHits, type Replayed,
} from "@/lib/figures";
import { duration, num, usd } from "@/lib/format";
import { cn } from "@/lib/utils";
import { tickStep } from "@/pages/montaj/timeline/model";
import { useGrefier } from "@/store/state";

const BLUE = "#5aa2f0";
const ACCENT = "#f2d24b";
const STORE_KEY = "grefier.cifre.replayed";

type Origin = "none" | "example" | "live";
const ORIGIN: Record<Origin, { tone: Tone; text: string }> = {
  none: { tone: "bad", text: "Fără date: serverul nu a trimis starea" },
  example: { tone: "warn", text: "Exemple inventate (fixtures/), nu cifre măsurate" },
  live: { tone: "ok", text: "Date reale, de la serverul live" },
};

function secs(x: number | null | undefined, digits = 1): string | null {
  return x == null || !Number.isFinite(x) ? null : `${num(x, digits)} s`;
}

function Tile({ k, label, value, note, source }: {
  k: string; label: string; value: string | null; note?: string; source: "contract" | "derived";
}) {
  const missing = value == null;
  return (
    <div data-testid="fig-tile" data-key={k} data-source={missing ? "missing" : source}
      className="flex min-w-0 flex-col gap-1 rounded border border-rule bg-panel-2/60 px-3 py-2.5">
      <span className="text-sm text-ink-soft">{label}</span>
      <span className={cn("tabular text-2xl font-extrabold leading-tight 2xl:text-3xl", missing ? "text-ink-muted" : "text-ink")}>
        {missing ? "lipsește" : value}
      </span>
      {note && <span className="text-[13px] leading-snug text-ink-muted">{note}</span>}
    </div>
  );
}

function Section({ title, aside, children, testId, className }: {
  title: string; aside?: React.ReactNode; children: React.ReactNode; testId?: string; className?: string;
}) {
  return (
    <section data-testid={testId} className={cn("flex min-w-0 flex-col rounded border border-rule bg-panel", className)}>
      <header className="flex min-h-10 flex-wrap items-center gap-x-3 gap-y-1 border-b border-rule px-3 py-1.5">
        <h2 className="text-[15px] font-bold text-ink">{title}</h2>
        {aside && <div className="ml-auto flex flex-wrap items-center gap-2">{aside}</div>}
      </header>
      <div className="min-w-0 p-3">{children}</div>
    </section>
  );
}

function ContractFigures({ state }: { state: State }) {
  const f = state.figures;
  const d = derive(state);
  return (
    <div className="flex flex-col gap-3">
      <div className="grid grid-cols-5 gap-2 2xl:grid-cols-10">
        <Tile k="sources" source="contract" label="Surse" value={String(f.sources)} />
        <Tile k="shots" source="contract" label="Secvențe" value={String(f.shots)} />
        <Tile k="journal_lines" source="contract" label="Linii de jurnal" value={String(f.journal_lines)} />
        <Tile k="moments" source="contract" label="Faze" value={String(f.moments)} />
        <Tile k="clips_ready" source="contract" label="Clipuri gata" value={String(f.clips_ready)} />
        <Tile k="clips_review" source="contract" label="De văzut" value={String(f.clips_review)} />
        <Tile k="clips_approved" source="contract" label="Aprobate" value={String(f.clips_approved)} />
        <Tile k="journal_lag_s" source="contract" label="Jurnalul în urmă" value={secs(f.journal_lag_s)} note="țintă ≤ 15 s" />
        <Tile k="median_clip_latency_s" source="contract" label="Latența, mediana" value={secs(f.median_clip_latency_s)} note="țintă ≤ 90 s, pe ceasul serii" />
        <Tile k="median_render_s" source="contract" label="Randarea, mediana" value={secs(f.median_render_s)} note="secunde reale" />
      </div>
      <div>
        <h3 className="mb-1.5 text-sm font-bold text-ink-soft">Calculate aici din contract (nu de A13)</h3>
        <div className="grid grid-cols-4 gap-2">
          <Tile k="clips_per_hour" source="derived" label="Clipuri ale fazelor pe oră"
            value={d.clipsPerHour == null ? null : num(d.clipsPerHour, 1)}
            note={d.clipsPerHour == null
              ? "seara are sub un minut"
              : `${d.momentClips} clipuri în ${duration(d.eveningS)} pe ceasul serii`} />
          <Tile k="latency_p90" source="derived" label="Latența, percentila 90" value={secs(d.latencyP90)}
            note={d.latencyN ? `din timings_s.latency, n = ${d.latencyN}${d.latencyN < 10 ? " (prea puține)" : ""}` : "niciun clip nu are latency"} />
          <Tile k="work_mean" source="derived" label="Lucru pe clip, media" value={secs(d.workMean)}
            note={d.workN ? `din timings_s.total, n = ${d.workN}` : "niciun clip nu are total"} />
          <Tile k="cost_hour" source="contract" label="Cost AI, ultima oră" value={usd(state.cost.spent_last_hour_usd)}
            note={`plafon ${usd(state.cost.cap_hour_usd)} / oră · ${state.cost.calls} apeluri reale · mod ${state.cost.mode}`} />
        </div>
      </div>
    </div>
  );
}

function useSize<T extends HTMLElement>(): [(el: T | null) => void, number] {
  const [el, setEl] = useState<T | null>(null);
  const [w, setW] = useState(0);
  useLayoutEffect(() => {
    if (!el) return;
    const ro = new ResizeObserver(() => setW(el.clientWidth));
    ro.observe(el);
    setW(el.clientWidth);
    return () => ro.disconnect();
  }, [el]);
  return [setEl, w];
}

interface Tip { x: number; y: number; text: string }

function OverlapChart({ replayed, moments, offsetS, endT, hitRanks }: {
  replayed: Replayed | null; moments: Moment[]; offsetS: number; endT: number; hitRanks: Map<number, number>;
}) {
  const [ref, width] = useSize<HTMLDivElement>();
  const [tip, setTip] = useState<Tip | null>(null);
  const laneH = 92; const gap = 30; const axisH = 26; const top = 18;
  const height = top + laneH * 2 + gap + axisH;
  const span = Math.max(1, endT);
  const x = (t: number) => (Math.max(0, Math.min(span, t)) / span) * width;
  const step = tickStep(width / span);
  const ticks: number[] = [];
  for (let t = 0; t <= span + 1e-6; t += step) ticks.push(t);
  const lane2 = top + laneH + gap;
  const show = (e: React.MouseEvent, text: string) => {
    const box = ((e.currentTarget as Element).closest("svg") ?? (e.currentTarget as Element)).getBoundingClientRect();
    setTip({ x: e.clientX - box.left, y: e.clientY - box.top, text });
  };
  return (
    <div ref={ref} className="relative min-w-0" data-testid="overlap-chart">
      {width > 0 && (
        <svg width={width} height={height} className="block" role="img"
          aria-label="Momentele reluate de public și fazele aplicației pe ceasul serii" onMouseLeave={() => setTip(null)}>
          {ticks.map((t) => (
            <g key={t}>
              <line x1={x(t)} x2={x(t)} y1={top} y2={lane2 + laneH} stroke="#3f3f44" strokeOpacity={0.5} />
              <text x={Math.min(width - 22, Math.max(18, x(t)))} y={height - 6} textAnchor="middle" fontSize={13} fill="#b0aea8">
                {duration(t)}
              </text>
            </g>
          ))}
          {/* banda 1: harta publicului, înălțimea = intensitatea (0..1) */}
          <line x1={0} x2={width} y1={top + laneH} y2={top + laneH} stroke="#3f3f44" />
          {replayed?.intervals.map((iv, i) => {
            const a = x(iv.start_s + offsetS); const b = x(iv.end_s + offsetS);
            const h = Math.max(2, iv.intensity * (laneH - 4));
            const rank = hitRanks.get(i);
            return (
              <g key={i}>
                <rect data-testid="replayed-bar" data-rank={rank ?? ""} x={a + 1} y={top + laneH - h}
                  width={Math.max(1, b - a - 2)} height={h} rx={2} fill={BLUE} fillOpacity={rank ? 0.95 : 0.55}
                  onMouseMove={(e) => show(e, `Reluat ${duration(iv.start_s + offsetS)}–${duration(iv.end_s + offsetS)} · intensitatea ${num(iv.intensity, 2)}${rank ? ` · vârful ${rank}` : ""}`)} />
                {rank && (
                  <text x={(a + b) / 2} y={top + laneH - h - 4} textAnchor="middle" fontSize={13} fontWeight={700} fill="#f0efec">{rank}</text>
                )}
              </g>
            );
          })}
          {/* banda 2: fazele aplicației, de la început la sfârșit, cu vârful */}
          <line x1={0} x2={width} y1={lane2 + laneH} y2={lane2 + laneH} stroke="#3f3f44" />
          {moments.map((m) => (
            <g key={m.id} data-testid="moment-span" data-moment-id={m.id}
              onMouseMove={(e) => show(e, `${KIND_LABEL[m.kind] ?? m.kind} ${m.id} · ${duration(m.start_t)}–${duration(m.end_t)} · ${MOMENT_STATUS_LABEL[m.status]} · scor ${Math.round(m.score_total)}`)}>
              <rect x={x(m.start_t)} y={lane2 + 14} width={Math.max(3, x(m.end_t) - x(m.start_t))} height={laneH - 18}
                rx={2} fill={ACCENT} fillOpacity={0.35} stroke={ACCENT} strokeWidth={1.5} />
              <line x1={x(m.peak_t)} x2={x(m.peak_t)} y1={lane2 + 14} y2={lane2 + laneH - 4} stroke={ACCENT} strokeWidth={2} />
            </g>
          ))}
        </svg>
      )}
      {tip && (
        <div data-testid="overlap-tip" style={{ left: Math.min(tip.x + 12, Math.max(0, width - 300)), top: tip.y + 12 }}
          className="pointer-events-none absolute z-10 w-max max-w-[300px] rounded border border-rule bg-bg px-2.5 py-1.5 text-[13px] text-ink shadow-lg">
          {tip.text}
        </div>
      )}
    </div>
  );
}

function loadStored(): { name: string; text: string } | null {
  try {
    const raw = sessionStorage.getItem(STORE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch { return null; }
}

function Overlap({ state }: { state: State }) {
  const [stored, setStored] = useState(loadStored);
  const [offsetS, setOffsetS] = useState(0);
  const parsed = useMemo(() => (stored ? parseReplayed(stored.text) : null), [stored]);
  const replayed = parsed?.ok ? parsed.data : null;
  const example = replayed ? isExampleReplayed(replayed) : false;
  const moments = state.moments;
  const hits = useMemo(() => (replayed ? peakHits(replayed, moments, offsetS) : []), [replayed, moments, offsetS]);
  const hitRanks = useMemo(() => {
    const m = new Map<number, number>();
    if (replayed) hits.forEach((h) => m.set(replayed.intervals.indexOf(h.peak), h.rank));
    return m;
  }, [hits, replayed]);
  const endT = Math.max(
    state.clock.now_t,
    ...moments.map((m) => m.end_t),
    replayed ? replayed.duration_s + offsetS : 0,
  );
  const hitCount = hits.filter((h) => h.moments.length > 0).length;

  const onFile = async (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (!f) return;
    const next = { name: f.name, text: await f.text() };
    try { sessionStorage.setItem(STORE_KEY, JSON.stringify(next)); } catch { /* fără memorie: rămâne doar în pagină */ }
    setStored(next);
  };
  const clear = () => { try { sessionStorage.removeItem(STORE_KEY); } catch { /* nimic */ } setStored(null); };

  const kind = !stored ? "none" : !replayed ? "error" : example ? "example" : "real";
  const badge: Record<string, { tone: Tone; text: string }> = {
    none: { tone: "neutral", text: "Harta reluărilor lipsește" },
    error: { tone: "bad", text: "Fișier respins" },
    example: { tone: "warn", text: "Hartă de exemplu, inventată" },
    real: { tone: "ok", text: "Hartă încărcată din fișier" },
  };

  return (
    <Section testId="overlap" title="Suprapunerea fazelor cu momentele reluate de public"
      aside={<StatusBadge testId="replayed-status" tone={badge[kind].tone} title={kind}>{badge[kind].text}</StatusBadge>}>
      <div data-replayed-kind={kind} data-testid="overlap-body" className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <label className="inline-flex cursor-pointer items-center gap-2 rounded px-3 py-1.5 text-sm font-semibold text-ink ring-1 ring-rule hover:bg-panel-2 focus-within:outline-2 focus-within:outline-accent">
            <FileUp className="size-4 shrink-0" />
            Încarcă harta (grefier-replayed/1)
            <input data-testid="replayed-input" type="file" accept=".json,application/json" onChange={onFile} className="sr-only" />
          </label>
          {stored && (
            <button type="button" data-testid="replayed-clear" onClick={clear}
              className="inline-flex items-center gap-1.5 rounded px-2.5 py-1.5 text-sm text-ink-soft ring-1 ring-rule hover:text-ink">
              <X className="size-4 shrink-0" /> Scoate fișierul
            </button>
          )}
          <label className="inline-flex items-center gap-2 text-sm text-ink-soft">
            Decalajul filmării față de seară
            <input data-testid="replayed-offset" type="number" step={0.01} value={offsetS}
              onChange={(e) => setOffsetS(Number.isFinite(e.target.valueAsNumber) ? e.target.valueAsNumber : 0)}
              className="tabular w-24 rounded bg-panel-2 px-2 py-1 text-ink ring-1 ring-rule" />
            s
          </label>
          <span className="flex items-center gap-3 text-sm text-ink-soft" data-testid="overlap-legend">
            <span className="inline-flex items-center gap-1.5"><span className="size-3 rounded-sm" style={{ background: BLUE }} />reluat de public</span>
            <span className="inline-flex items-center gap-1.5"><span className="size-3 rounded-sm" style={{ background: ACCENT }} />faza aplicației</span>
          </span>
        </div>

        {kind === "error" && parsed && !parsed.ok && (
          <p data-testid="replayed-error" className="text-sm text-bad">{stored?.name}: {parsed.error}</p>
        )}
        {kind === "none" && (
          <p data-testid="replayed-missing" className="text-sm leading-relaxed text-ink-soft">
            Nicio hartă „cele mai reluate momente” nu a venit odată cu filmările (docs/date.md). Fără ea nu există comparația
            cu publicul; graficul arată doar fazele. Formatul și un exemplu inventat: docs/adevar/exemplu.reluate.json.
          </p>
        )}
        {replayed && (
          <p data-testid="replayed-meta" className="text-[13px] leading-snug text-ink-muted">
            {stored?.name} · filmarea {replayed.video || "nenumită"} · {duration(replayed.duration_s)} · sursa {replayed.url || "nespusă"}
            {replayed.accessed ? ` (accesată ${replayed.accessed})` : ""}{replayed.note ? ` · „${replayed.note}”` : ""}
          </p>
        )}
        {replayed && (
          <p className="text-[13px] text-ink-muted">
            Timpii hărții sunt de la începutul filmării; pe ceasul serii li se adaugă decalajul de mai sus. Implicit 0: nu e verificat
            că filmarea și seara încep la fel.
          </p>
        )}

        <div className="flex gap-2">
          <div className="flex w-28 shrink-0 flex-col pt-[18px] text-sm text-ink-soft">
            <span className="flex h-[92px] items-end pb-1">Reluat de public</span>
            <span className="h-[30px]" />
            <span className="flex h-[92px] items-center">Fazele aplicației</span>
          </div>
          <div className="min-w-0 flex-1">
            <OverlapChart replayed={replayed} moments={moments} offsetS={offsetS} endT={endT} hitRanks={hitRanks} />
          </div>
        </div>
        {moments.length === 0 && (
          <p data-testid="moments-missing" className="text-sm text-ink-soft">Aplicația nu a găsit încă nicio fază în seara aceasta.</p>
        )}

        {replayed && (
          <div className="flex flex-col gap-2">
            <p data-testid="hits-summary" data-hits={hitCount} className="text-lg font-bold text-ink">
              {hitCount} din {hits.length} vârfuri ale hărții cad într-o fază găsită de aplicație
              {example && <span className="ml-2 text-sm font-semibold text-warn">(pe o hartă inventată: nu e un rezultat)</span>}
            </p>
            <table className="w-full text-left text-sm" data-testid="hits-table">
              <thead className="text-ink-muted">
                <tr><th className="py-1 pr-3 font-semibold">Vârful</th><th className="pr-3 font-semibold">Pe ceasul serii</th>
                  <th className="pr-3 font-semibold">Intensitatea</th><th className="font-semibold">Faza care îl acoperă</th></tr>
              </thead>
              <tbody className="tabular">
                {hits.map((h) => (
                  <tr key={h.rank} data-testid="peak-hit-row" data-hit={h.moments.length ? "1" : "0"} className="border-t border-rule">
                    <td className="py-1.5 pr-3 font-bold">{h.rank}</td>
                    <td className="pr-3">{duration(h.start_t)}–{duration(h.end_t)}</td>
                    <td className="pr-3">{num(h.peak.intensity, 2)}</td>
                    <td className={h.moments.length ? "text-ink" : "text-ink-muted"}>
                      {h.moments.length
                        ? h.moments.map((m) => `${KIND_LABEL[m.kind] ?? m.kind} ${m.id} (${MOMENT_STATUS_LABEL[m.status]})`).join(", ")
                        : "nicio fază"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </Section>
  );
}

export function Cifre() {
  const state = useGrefier((s) => s.state);
  const origin: Origin = !state ? "none" : state.clock.mode === "live" ? "live" : "example";
  return (
    <main data-testid="space-Cifre" className="min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto flex max-w-[1800px] flex-col gap-3 p-3 2xl:gap-4 2xl:p-4">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-2xl font-extrabold tracking-tight text-ink">Cifre</h1>
          <StatusBadge testId="figures-origin" tone={ORIGIN[origin].tone} title={origin}>{ORIGIN[origin].text}</StatusBadge>
          {state && <span className="tabular text-sm text-ink-muted">contract {state.contract_version} · seara la {duration(state.clock.now_t)}</span>}
        </div>

        <Section testId="figures" title="Cifrele serii">
          {state
            ? <ContractFigures state={state} />
            : <p data-testid="figures-missing" className="text-base text-ink-soft">Se așteaptă starea serii de la server. Nicio cifră nu se arată până atunci.</p>}
        </Section>

        <div className="grid min-w-0 grid-cols-[minmax(0,1fr)_340px] gap-3 2xl:grid-cols-[minmax(0,1fr)_420px]">
          {state
            ? <Overlap state={state} />
            : <Section title="Suprapunerea fazelor cu momentele reluate de public"><p className="text-ink-soft">Fără stare, fără faze.</p></Section>}
          <Section testId="a13-missing" title="Încă lipsesc de la A13">
            <ul className="flex flex-col gap-2 text-sm">
              {A13_MISSING.map((m) => (
                <li key={m.label} data-testid="a13-item">
                  <span className="font-semibold text-ink">{m.label}</span>
                  <span className="block text-[13px] leading-snug text-ink-muted">{m.why}</span>
                </li>
              ))}
            </ul>
          </Section>
        </div>
      </div>
    </main>
  );
}
