// Pagina Cifre (B12): cifrele serii, câteva calculate aici din clipuri (cu n), ce nu se măsoară încă
// și graficul suprapunerii dintre fazele aplicației și harta „cele mai reluate momente”.
// Pagina e pentru juriu: textele vizibile nu folosesc nume interne (blocuri, câmpuri, fișiere din repo).
// Proveniența: exemplul se spune inventat; datele de la server și harta din fișier sunt „neverificate aici”.
// dataviz: două benzi pe aceeași axă a timpului (fără axă dublă), legendă, etichete doar pe primele 3
// vârfuri, indicator la trecerea cu mouse-ul, tabel cu aceleași date dedesubt.
import { useEffect, useLayoutEffect, useMemo, useState, type ChangeEvent } from "react";
import { FileUp, X } from "lucide-react";
import { StatusBadge, type Tone } from "@/components/StatusBadge";
import type { CostMode, Moment, State } from "@/lib/contract";
import { KIND_LABEL, MOMENT_STATUS_LABEL } from "@/lib/derive";
import {
  comparableMoments, derive, isExampleReplayed, NOT_MEASURED, parseReplayed, peakHits, type Replayed,
} from "@/lib/figures";
import { duration, num, usd } from "@/lib/format";
import { cn } from "@/lib/utils";
import { tickStep } from "@/pages/montaj/timeline/model";
import { useGreffier } from "@/store/state";

const BLUE = "#5aa2f0";
const ACCENT = "#f2d24b";
const STORE_KEY = "greffier.cifre.replayed";

type Origin = "none" | "example" | "live";
const ORIGIN: Record<Origin, { tone: Tone; text: string }> = {
  none: { tone: "bad", text: "Fără date: serverul nu a trimis starea serii" },
  example: { tone: "warn", text: "Seară de exemplu: cifre inventate, nu măsurate" },
  live: { tone: "neutral", text: "Seară live: cifrele vin de la server, neverificate aici" },
};
const COST_MODE: Record<CostMode, string> = {
  recorded: "răspunsuri înregistrate", local: "scor local, fără apeluri", live: "apeluri reale",
};

/** „1 clip”, „2 clipuri”, „20 de clipuri” (româna cere „de” de la 20 în sus). */
function clipsWord(n: number): string {
  if (n === 1) return "1 clip";
  const r = n % 100;
  return n >= 20 && (r === 0 || r >= 20) ? `${n} de clipuri` : `${n} clipuri`;
}

function secs(x: number | null | undefined, digits = 1): string | null {
  return x == null || !Number.isFinite(x) ? null : `${num(x, digits)} s`;
}

function Tile({ k, label, value, note, source }: {
  k: string; label: string; value: string | null; note?: string; source: "server" | "derived";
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

function EveningFigures({ state }: { state: State }) {
  const f = state.figures;
  const d = derive(state);
  return (
    <div className="flex flex-col gap-3">
      <div className="grid grid-cols-5 gap-2 2xl:grid-cols-10">
        <Tile k="sources" source="server" label="Surse" value={String(f.sources)} />
        <Tile k="shots" source="server" label="Secvențe" value={String(f.shots)} />
        <Tile k="journal_lines" source="server" label="Linii de jurnal" value={String(f.journal_lines)} />
        <Tile k="moments" source="server" label="Faze" value={String(f.moments)} />
        <Tile k="clips_ready" source="server" label="Clipuri gata" value={String(f.clips_ready)} />
        <Tile k="clips_review" source="server" label="De văzut" value={String(f.clips_review)} />
        <Tile k="clips_approved" source="server" label="Aprobate" value={String(f.clips_approved)} />
        <Tile k="journal_lag_s" source="server" label="Jurnalul în urmă" value={secs(f.journal_lag_s)} note="țintă ≤ 15 s" />
        <Tile k="median_clip_latency_s" source="server" label="Latența, mediana" value={secs(f.median_clip_latency_s)} note="țintă ≤ 90 s, pe ceasul serii" />
        <Tile k="median_render_s" source="server" label="Randarea, mediana" value={secs(f.median_render_s)} note="secunde reale" />
      </div>
      <div>
        <h3 className="mb-1.5 text-sm font-bold text-ink-soft">Calculate de pagină din clipurile serii</h3>
        <div className="grid grid-cols-4 gap-2">
          <Tile k="clips_per_hour" source="derived" label="Clipuri ale fazelor pe oră"
            value={d.clipsPerHour == null ? null : num(d.clipsPerHour, 1)}
            note={d.clipsPerHour == null
              ? "seara are sub un minut"
              : `${clipsWord(d.momentClips)} ${d.momentClips === 1 ? "terminat" : "terminate"} (fără cele care se randează) în ${duration(d.eveningS)} pe ceasul serii`} />
          <Tile k="latency_p90" source="derived" label="Latența, percentila 90" value={secs(d.latencyP90)}
            note={d.latencyN ? `din latența fiecărui clip, pe ${clipsWord(d.latencyN)}${d.latencyN < 10 ? " (prea puține)" : ""}` : "niciun clip nu are latența măsurată"} />
          <Tile k="work_mean" source="derived" label="Lucru pe clip, media" value={secs(d.workMean)}
            note={d.workN ? `din timpul total al fiecărui clip, pe ${clipsWord(d.workN)}` : "niciun clip nu are timpul măsurat"} />
          <Tile k="cost_hour" source="server" label="Cost AI, ultima oră" value={usd(state.cost.spent_last_hour_usd)}
            note={`plafon ${usd(state.cost.cap_hour_usd)} / oră · ${state.cost.calls} apeluri reale · ${COST_MODE[state.cost.mode]}`} />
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
interface RankedRun { rank: number; first: number; last: number; start_s: number; end_s: number; intensity: number }

function OverlapChart({ replayed, moments, offsetS, endT, ranked }: {
  replayed: Replayed | null; moments: Moment[]; offsetS: number; endT: number; ranked: RankedRun[];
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
  const rankOf = (i: number) => ranked.find((r) => i >= r.first && i <= r.last)?.rank;
  const show = (e: React.MouseEvent, text: string) => {
    const box = ((e.currentTarget as Element).closest("svg") ?? (e.currentTarget as Element)).getBoundingClientRect();
    setTip({ x: e.clientX - box.left, y: e.clientY - box.top, text });
  };
  const yTop = (v: number) => top + laneH - Math.max(2, v * (laneH - 4));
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
            const rank = rankOf(i);
            return (
              <rect key={i} data-testid="replayed-bar" data-rank={rank ?? ""} x={a + 1} y={yTop(iv.intensity)}
                width={Math.max(1, b - a - 2)} height={top + laneH - yTop(iv.intensity)} rx={2} fill={BLUE}
                fillOpacity={rank ? 0.95 : 0.55}
                onMouseMove={(e) => show(e, `Reluat ${duration(iv.start_s + offsetS)}–${duration(iv.end_s + offsetS)} · intensitatea ${num(iv.intensity, 2)}${rank ? ` · vârful ${rank}` : ""}`)} />
            );
          })}
          {/* eticheta vârfului: o dată pe platou, la mijlocul lui */}
          {replayed && ranked.map((r) => (
            <text key={`r${r.rank}`} data-testid="peak-label" x={(x(r.start_s + offsetS) + x(r.end_s + offsetS)) / 2}
              y={yTop(r.intensity) - 4} textAnchor="middle" fontSize={13} fontWeight={700} fill="#f0efec">{r.rank}</text>
          ))}
          {/* banda 2: fazele aplicației, de la început la sfârșit, cu vârful */}
          <line x1={0} x2={width} y1={lane2 + laneH} y2={lane2 + laneH} stroke="#3f3f44" />
          {moments.map((m) => (
            <g key={m.id} data-testid="moment-span" data-moment-id={m.id}
              onMouseMove={(e) => show(e, `${KIND_LABEL[m.kind] ?? m.kind} · ${duration(m.start_t)}–${duration(m.end_t)} · ${MOMENT_STATUS_LABEL[m.status]} · scor ${Math.round(m.score_total)}`)}>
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

/** Harta încărcată ține de o singură seară (modul și ora de pornire), cu decalajul ei. */
interface Stored { name: string; text: string; offsetS: number; evening: string }

function eveningKey(state: State): string {
  return `${state.clock.mode}|${state.clock.started_at}`;
}

function loadStored(): Stored | null {
  try {
    const raw = sessionStorage.getItem(STORE_KEY);
    const o = raw ? JSON.parse(raw) : null;
    return o && typeof o.text === "string" && typeof o.evening === "string"
      ? { name: String(o.name ?? ""), text: o.text, offsetS: Number.isFinite(o.offsetS) ? o.offsetS : 0, evening: o.evening }
      : null;
  } catch { return null; }
}

function saveStored(s: Stored | null) {
  try {
    if (s) sessionStorage.setItem(STORE_KEY, JSON.stringify(s));
    else sessionStorage.removeItem(STORE_KEY);
  } catch { /* fără memorie: harta rămâne doar cât e pagina deschisă */ }
}

function Overlap({ state }: { state: State }) {
  const evening = eveningKey(state);
  const [stored, setStoredRaw] = useState<Stored | null>(loadStored);
  const setStored = (s: Stored | null) => { saveStored(s); setStoredRaw(s); };
  // altă seară decât cea pentru care s-a încărcat harta: harta și decalajul se scot
  const active = stored && stored.evening === evening ? stored : null;
  useEffect(() => {
    if (stored && stored.evening !== evening) { saveStored(null); setStoredRaw(null); }
  }, [stored, evening]);

  const offsetS = active?.offsetS ?? 0;
  const parsed = useMemo(() => (active ? parseReplayed(active.text) : null), [active]);
  const replayed = parsed?.ok ? parsed.data : null;
  const exampleMap = replayed ? isExampleReplayed(replayed) : false;
  const exampleEvening = state.clock.mode === "example";
  const moments = useMemo(() => comparableMoments(state.moments), [state.moments]);
  const droppedN = state.moments.length - moments.length;
  const hits = useMemo(() => (replayed ? peakHits(replayed, state.moments, offsetS) : []), [replayed, state.moments, offsetS]);
  const ranked: RankedRun[] = hits.map((h) => ({ rank: h.rank, ...h.peak }));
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
    // fișier nou: decalajul începe de la 0
    setStored({ name: f.name, text: await f.text(), offsetS: 0, evening });
  };
  const setOffset = (v: number) => { if (active) setStored({ ...active, offsetS: v }); };

  const kind = !active ? "none" : !replayed ? "error" : exampleMap ? "example" : "file";
  const badge: Record<string, { tone: Tone; text: string }> = {
    none: { tone: "neutral", text: "Harta reluărilor lipsește" },
    error: { tone: "bad", text: "Fișier respins" },
    example: { tone: "warn", text: "Hartă de exemplu, inventată" },
    file: { tone: "warn", text: "Hartă din fișier: sursă neverificată" },
  };
  const caveat = exampleMap || exampleEvening
    ? `nu e un rezultat: ${[exampleMap && "harta e inventată", exampleEvening && "fazele sunt din seara de exemplu"].filter(Boolean).join(", ")}`
    : "sursa hărții și decalajul nu sunt verificate";

  return (
    <Section testId="overlap" title="Suprapunerea fazelor cu momentele reluate de public"
      aside={<StatusBadge testId="replayed-status" tone={badge[kind].tone} title={kind}>{badge[kind].text}</StatusBadge>}>
      <div data-replayed-kind={kind} data-testid="overlap-body" className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <label className="inline-flex cursor-pointer items-center gap-2 rounded px-3 py-1.5 text-sm font-semibold text-ink ring-1 ring-rule hover:bg-panel-2 focus-within:outline-2 focus-within:outline-accent">
            <FileUp className="size-4 shrink-0" />
            Încarcă harta momentelor reluate
            <input data-testid="replayed-input" type="file" accept=".json,application/json" onChange={onFile} className="sr-only" />
          </label>
          {active && (
            <button type="button" data-testid="replayed-clear" onClick={() => setStored(null)}
              className="inline-flex items-center gap-1.5 rounded px-2.5 py-1.5 text-sm text-ink-soft ring-1 ring-rule hover:text-ink">
              <X className="size-4 shrink-0" /> Scoate harta
            </button>
          )}
          <label className={cn("inline-flex items-center gap-2 text-sm", active ? "text-ink-soft" : "text-ink-muted")}>
            Decalajul filmării față de seară
            <input data-testid="replayed-offset" type="number" step={0.01} value={offsetS} disabled={!active}
              onChange={(e) => setOffset(Number.isFinite(e.target.valueAsNumber) ? e.target.valueAsNumber : 0)}
              className="tabular w-24 rounded bg-panel-2 px-2 py-1 text-ink ring-1 ring-rule disabled:opacity-60" />
            s
          </label>
          <span className="flex items-center gap-3 text-sm text-ink-soft" data-testid="overlap-legend">
            <span className="inline-flex items-center gap-1.5"><span className="size-3 rounded-sm" style={{ background: BLUE }} />reluat de public</span>
            <span className="inline-flex items-center gap-1.5"><span className="size-3 rounded-sm" style={{ background: ACCENT }} />faza aplicației</span>
          </span>
        </div>

        {exampleEvening && (
          <p data-testid="example-evening-warning" className="text-sm font-semibold text-warn">
            Aplicația arată seara de exemplu: fazele sunt inventate, deci comparația nu spune nimic despre aplicație.
          </p>
        )}
        {kind === "error" && parsed && !parsed.ok && (
          <p data-testid="replayed-error" className="text-sm text-bad">{active?.name}: {parsed.error}</p>
        )}
        {kind === "none" && (
          <p data-testid="replayed-missing" className="text-sm leading-relaxed text-ink-soft">
            Nu avem încă o hartă a momentelor reluate de public pentru filmările noastre. Fără ea nu există comparația cu
            publicul; graficul arată doar fazele găsite de aplicație.
          </p>
        )}
        {replayed && (
          <p data-testid="replayed-meta" className="text-[13px] leading-snug text-ink-muted">
            {active?.name} · filmarea {replayed.video || "nenumită"} · {duration(replayed.duration_s)} · sursa {replayed.url || "nespusă"}
            {replayed.accessed ? ` (accesată ${replayed.accessed})` : ""}{replayed.note ? ` · „${replayed.note}”` : ""}
          </p>
        )}
        {replayed && (
          <p className="text-[13px] text-ink-muted">
            Harta e citită așa cum e în fișier; nimeni nu a verificat de unde vine. Timpii ei sunt de la începutul filmării; pe
            ceasul serii li se adaugă decalajul de mai sus, pus de mână. Harta și decalajul rămân doar pentru seara aceasta.
          </p>
        )}

        <div className="flex gap-2">
          <div className="flex w-28 shrink-0 flex-col pt-[18px] text-sm text-ink-soft">
            <span className="flex h-[92px] items-end pb-1">Reluat de public</span>
            <span className="h-[30px]" />
            <span className="flex h-[92px] items-center">Fazele aplicației</span>
          </div>
          <div className="min-w-0 flex-1">
            <OverlapChart replayed={replayed} moments={moments} offsetS={offsetS} endT={endT} ranked={ranked} />
          </div>
        </div>
        {moments.length === 0 && (
          <p data-testid="moments-missing" className="text-sm text-ink-soft">Aplicația nu a găsit încă nicio fază în seara aceasta.</p>
        )}
        {droppedN > 0 && (
          <p data-testid="dropped-note" className="text-[13px] text-ink-muted">
            {droppedN === 1 ? "O fază lăsată de aplicație nu intră" : `${droppedN} faze lăsate de aplicație nu intră`} în grafic și în comparație.
          </p>
        )}

        {replayed && hits.length === 0 && (
          <p data-testid="no-peaks" className="text-base font-semibold text-ink-soft">
            Harta nu are vârfuri: nicio porțiune nu e mai reluată decât vecinele ei. Nu există ce compara.
          </p>
        )}
        {replayed && hits.length > 0 && (
          <div className="flex flex-col gap-2">
            <p data-testid="hits-summary" data-hits={hitCount} data-peaks={hits.length} className="text-lg font-bold text-ink">
              {hitCount} din {hits.length} {hits.length === 1 ? "vârf al hărții cade" : "vârfuri ale hărții cad"} într-o fază găsită de aplicație
              <span className="ml-2 text-sm font-semibold text-warn">({caveat})</span>
            </p>
            <p className="text-[13px] text-ink-muted">
              Un vârf e o porțiune a hărții mai reluată decât porțiunile de lângă ea (porțiunile lipite cu aceeași valoare
              contează ca una; o porțiune fără date contează ca zero; o hartă toată la fel nu are vârfuri). Se iau cel mult primele trei.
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
                        ? h.moments.map((m) => `${KIND_LABEL[m.kind] ?? m.kind} cu vârful la ${duration(m.peak_t)} (${MOMENT_STATUS_LABEL[m.status]})`).join(", ")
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
  const state = useGreffier((s) => s.state);
  const origin: Origin = !state ? "none" : state.clock.mode === "live" ? "live" : "example";
  return (
    <main data-testid="space-Cifre" className="min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto flex max-w-[1800px] flex-col gap-3 p-3 2xl:gap-4 2xl:p-4">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-2xl font-extrabold tracking-tight text-ink">Cifre</h1>
          <StatusBadge testId="figures-origin" tone={ORIGIN[origin].tone} title={origin}>{ORIGIN[origin].text}</StatusBadge>
          {state && <span className="tabular text-sm text-ink-muted">seara la {duration(state.clock.now_t)}</span>}
        </div>

        <Section testId="figures" title="Cifrele serii">
          {state
            ? <EveningFigures state={state} />
            : <p data-testid="figures-missing" className="text-base text-ink-soft">Se așteaptă starea serii de la server. Nicio cifră nu se arată până atunci.</p>}
        </Section>

        <div className="grid min-w-0 grid-cols-[minmax(0,1fr)_340px] gap-3 2xl:grid-cols-[minmax(0,1fr)_420px]">
          {state
            ? <Overlap state={state} />
            : <Section title="Suprapunerea fazelor cu momentele reluate de public"><p className="text-ink-soft">Fără starea serii nu există faze.</p></Section>}
          <Section testId="not-measured" title="Încă nemăsurate">
            <ul className="flex flex-col gap-2 text-sm">
              {NOT_MEASURED.map((m) => (
                <li key={m.label} data-testid="not-measured-item">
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
