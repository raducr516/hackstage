import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle, CheckCircle2, RotateCcw, ShieldCheck, Sliders, Sparkles, Wallet, XCircle,
} from "lucide-react";
import { useGreffier } from "@/store/state";
import { applyCostSettings, applyProfileSettings } from "@/lib/api";
import { JUDGE_VERDICT_LABEL, type Clip, type CostMode, type JudgeVerdict, type Profile, type ProfileRules, type ScoreParts } from "@/lib/contract";
import { CLIP_STATUS_LABEL, SCORE_PARTS } from "@/lib/derive";
import { num, usd, wallClock } from "@/lib/format";
import { StatusBadge, type Tone } from "@/components/StatusBadge";
import { EmptyState } from "@/components/EmptyState";
import { SourceHealthPanel } from "@/components/SourceHealthPanel";
import { AddAngleDialog } from "@/components/AddAngleDialog";
import { cn } from "@/lib/utils";

const COST_MODES: { value: CostMode; label: string; hint: string }[] = [
  {
    value: "local",
    label: "Scor local",
    hint: "Fără apeluri externe: detectarea, scorul și textele merg local, cu cost 0.",
  },
  {
    value: "recorded",
    label: "Răspunsuri înregistrate",
    hint: "Folosește răspunsuri salvate dinainte; dacă lipsește unul, intră scorul local.",
  },
  {
    value: "live",
    label: "Apeluri reale",
    hint: "Folosește modelul extern, în limita plafoanelor de cost de mai jos.",
  },
];

const COST_MODE_LABEL: Record<CostMode, string> = {
  local: "Scor local",
  recorded: "Răspunsuri înregistrate",
  live: "Apeluri reale",
};

const USE_LABEL: Record<string, string> = {
  editor: "redactor",
  vision: "viziune",
  judge: "judecător",
};

const JUDGE_TONE: Record<JudgeVerdict, Tone> = {
  good: "ok",
  redo: "warn",
  unchecked: "neutral",
};

function parseNumInput(raw: string): number {
  const trimmed = raw.trim();
  if (!trimmed) return Number.NaN;
  const n = Number(trimmed);
  return Number.isFinite(n) ? n : Number.NaN;
}

function numInputValue(n: number): number | "" {
  return Number.isFinite(n) ? n : "";
}

function ClipJudgePanel({ clips }: { clips: Clip[] }) {
  return (
    <section
      data-testid="settings-judge-panel"
      className="flex flex-col gap-3 rounded-lg border border-rule bg-panel p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <ShieldCheck className="size-4 text-accent" />
          <h2 className="text-base font-bold text-ink">Verdictul judecătorului pe clipuri</h2>
        </div>
        <span className="tabular text-sm text-ink-muted">
          {clips.filter((c) => c.judge).length} / {clips.length} verificate
        </span>
      </div>

      {clips.length === 0 ? (
        <p className="text-sm text-ink-muted">Niciun clip generat încă în seară.</p>
      ) : (
        <div className="grid grid-cols-1 gap-2.5 lg:grid-cols-2">
          {[...clips].reverse().map((clip) => {
            const j = clip.judge ?? null;
            const reasons = j?.reasons ?? [];
            const replaced = j?.replaced ?? [];
            return (
              <article
                key={clip.id}
                data-testid={`judge-clip-${clip.id}`}
                className="flex flex-col gap-2 rounded border border-rule bg-bg p-3 text-sm"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <span className="tabular font-bold text-ink">{clip.id}</span>
                    <span className="truncate text-ink-muted">
                      {clip.texts.top_text || CLIP_STATUS_LABEL[clip.status]}
                    </span>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    {j?.attempt === 2 && (
                      <StatusBadge testId={`judge-attempt-${clip.id}`} tone="accent">
                        refăcut (încercarea 2)
                      </StatusBadge>
                    )}
                    {j ? (
                      <StatusBadge testId={`judge-verdict-${clip.id}`} tone={JUDGE_TONE[j.verdict]}>
                        {JUDGE_VERDICT_LABEL[j.verdict]}
                      </StatusBadge>
                    ) : (
                      <StatusBadge testId={`judge-verdict-${clip.id}`} tone="neutral">
                        fără verdict
                      </StatusBadge>
                    )}
                  </div>
                </div>

                {j ? (
                  <>
                    <p className="text-ink-soft">{j.reason}</p>
                    {reasons.length > 0 && (
                      <ul className="list-disc space-y-0.5 pl-4 text-[13px] text-ink-muted">
                        {reasons.map((r, idx) => <li key={idx}>{r}</li>)}
                      </ul>
                    )}
                    {replaced.length > 0 && (
                      <div className="rounded border border-rule/70 bg-panel px-2.5 py-2 text-[13px] text-ink-soft">
                        <div className="font-semibold text-ink">
                          Cadre înlocuite la refacere ({replaced.length})
                          {j.first_verdict && ` · primul verdict: ${JUDGE_VERDICT_LABEL[j.first_verdict]}`}
                        </div>
                        <ul className="mt-1 list-disc space-y-0.5 pl-4 text-ink-muted">
                          {replaced.map((rc, idx) => (
                            <li key={idx}>
                              Cadrul {rc.index + 1}{rc.source_id ? ` (${rc.source_id})` : ""}: {rc.reason}
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                    <div className="tabular flex flex-wrap items-center gap-3 text-[13px] text-ink-muted">
                      <span>{wallClock(j.checked_at)}</span>
                      {j.elapsed_s != null && <span>{num(j.elapsed_s, 1)} s</span>}
                      {j.cost_usd != null && j.cost_usd > 0 && <span>{usd(j.cost_usd)}</span>}
                      {j.model && <span>{j.model}</span>}
                    </div>
                  </>
                ) : (
                  <p className="text-[13px] text-ink-muted">
                    {clip.rehearsal
                      ? "Clip păstrat de la repetiție, fără verdict păstrat."
                      : clip.moment_id
                      ? "Verdictul nu a sosit încă sau clipul nu a fost verificat."
                      : "Clip tăiat la cerere: nu trece prin judecătorul automat."}
                  </p>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}

const STYLE_CHOICES: { id: string; label: string; hint: string }[] = [
  { id: "plain", label: "De bază", hint: "Text curat, fără pachet grafic separat." },
  { id: "label-default", label: "Stil Label", hint: "Editorial, contrast calm, bandă discretă." },
  { id: "ugc-default", label: "Stil UGC", hint: "Direct, ritm alert, titlu mare în partea de sus." },
];

type Banner = { tone: "ok" | "warn" | "bad"; text: string } | null;

function weightsSum(w: ScoreParts): number {
  return Math.round((w.hook + w.strength + w.clarity + w.reaction + w.quality) * 100) / 100;
}

function rulesEqual(a: ProfileRules, b: ProfileRules): boolean {
  return (
    a.weights.hook === b.weights.hook
    && a.weights.strength === b.weights.strength
    && a.weights.clarity === b.weights.clarity
    && a.weights.reaction === b.weights.reaction
    && a.weights.quality === b.weights.quality
    && a.ready_min_score === b.ready_min_score
    && a.ready_min_confidence === b.ready_min_confidence
    && a.edit_min_score === b.edit_min_score
    && a.min_len_s === b.min_len_s
    && a.target_len_s === b.target_len_s
    && a.max_len_s === b.max_len_s
    && a.borrowed_shots === b.borrowed_shots
  );
}

function styleIdOfProfile(profile: Profile | null): string {
  if (!profile?.style || typeof profile.style !== "object") return "plain";
  const rec = profile.style as { id?: unknown };
  return typeof rec.id === "string" && rec.id ? rec.id : "plain";
}

/** Spațiul Setări (B11): profil și stil, plafon și moduri de cost, starea surselor și „Adaugă o cameră”. */
export function Setari() {
  const state = useGreffier((s) => s.state);
  const profiles = useMemo(() => state?.profiles ?? [], [state?.profiles]);
  const cost = state?.cost ?? null;

  // Profilul observat din seară (ultimul montaj sau clip, altfel primul profil).
  const observedProfileId = useMemo(() => {
    const edits = state?.edits ?? [];
    if (edits.length > 0) return edits[edits.length - 1].profile_id;
    const clips = state?.clips ?? [];
    if (clips.length > 0) return clips[clips.length - 1].profile_id;
    return profiles[0]?.id ?? null;
  }, [state?.edits, state?.clips, profiles]);

  const [selectedProfileId, setSelectedProfileId] = useState<string | null>(null);
  const effectiveProfileId = selectedProfileId && profiles.some((p) => p.id === selectedProfileId)
    ? selectedProfileId
    : observedProfileId;
  const serverProfile = useMemo(
    () => profiles.find((p) => p.id === effectiveProfileId) ?? profiles[0] ?? null,
    [profiles, effectiveProfileId],
  );

  // Ciornă profil (nu suprascrie niciodată starea din depozit fără confirmarea serverului)
  const [draftRules, setDraftRules] = useState<ProfileRules | null>(null);
  const [draftStyleId, setDraftStyleId] = useState<string>("plain");
  const [profileBusy, setProfileBusy] = useState(false);
  const [profileBanner, setProfileBanner] = useState<Banner>(null);
  const profileAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    if (!serverProfile) {
      setDraftRules(null);
      setDraftStyleId("plain");
      return;
    }
    setDraftRules({ ...serverProfile.rules, weights: { ...serverProfile.rules.weights } });
    setDraftStyleId(styleIdOfProfile(serverProfile));
    setProfileBanner(null);
  }, [serverProfile]);

  // Ciornă cost (nu suprascrie niciodată state.cost fără confirmarea serverului)
  const [draftMode, setDraftMode] = useState<CostMode>(cost?.mode ?? "local");
  const [draftCapTotal, setDraftCapTotal] = useState<number>(cost?.cap_total_usd ?? 60);
  const [draftCapHour, setDraftCapHour] = useState<number>(cost?.cap_hour_usd ?? 6);
  const [costBusy, setCostBusy] = useState(false);
  const [costBanner, setCostBanner] = useState<Banner>(null);
  const costAbortRef = useRef<AbortController | null>(null);

  const costMode = cost?.mode;
  const costCapTotal = cost?.cap_total_usd;
  const costCapHour = cost?.cap_hour_usd;

  useEffect(() => {
    if (costMode === undefined || costCapTotal === undefined || costCapHour === undefined) return;
    setDraftMode(costMode);
    setDraftCapTotal(costCapTotal);
    setDraftCapHour(costCapHour);
    setCostBanner(null);
  }, [costMode, costCapTotal, costCapHour]);

  useEffect(() => () => {
    profileAbortRef.current?.abort();
    costAbortRef.current?.abort();
  }, []);

  const [addAngleOpen, setAddAngleOpen] = useState(false);

  const profileDirty = useMemo(() => {
    if (!serverProfile || !draftRules) return false;
    return (
      !rulesEqual(draftRules, serverProfile.rules)
      || draftStyleId !== styleIdOfProfile(serverProfile)
      || (observedProfileId !== null && serverProfile.id !== observedProfileId)
    );
  }, [serverProfile, draftRules, draftStyleId, observedProfileId]);

  const wSum = draftRules ? weightsSum(draftRules.weights) : 0;
  const weightsFiniteInRange = draftRules
    ? SCORE_PARTS.every((p) => {
      const v = draftRules.weights[p.key];
      return Number.isFinite(v) && v >= 0 && v <= 100;
    })
    : false;
  const weightsValid = weightsFiniteInRange && Math.abs(wSum - 100) <= 0.05;
  const thresholdsValid = draftRules
    ? Number.isFinite(draftRules.ready_min_score)
      && draftRules.ready_min_score >= 0
      && draftRules.ready_min_score <= 100
      && Number.isFinite(draftRules.edit_min_score)
      && draftRules.edit_min_score >= 0
      && draftRules.edit_min_score <= 100
      && Number.isFinite(draftRules.ready_min_confidence)
      && draftRules.ready_min_confidence >= 0
      && draftRules.ready_min_confidence <= 1
    : false;
  const lengthsValid = draftRules
    ? Number.isFinite(draftRules.min_len_s)
      && Number.isFinite(draftRules.target_len_s)
      && Number.isFinite(draftRules.max_len_s)
      && draftRules.min_len_s >= 1
      && draftRules.max_len_s <= 120
      && draftRules.min_len_s <= draftRules.target_len_s
      && draftRules.target_len_s <= draftRules.max_len_s
    : false;
  const profileValid = !!draftRules && weightsValid && thresholdsValid && lengthsValid;

  const costDirty = !!cost && (
    draftMode !== cost.mode
    || draftCapTotal !== cost.cap_total_usd
    || draftCapHour !== cost.cap_hour_usd
  );
  const costValid = Number.isFinite(draftCapTotal) && draftCapTotal >= 0
    && Number.isFinite(draftCapHour) && draftCapHour >= 0;

  const handleApplyProfile = async () => {
    if (!serverProfile || !draftRules || !profileValid || profileBusy) return;
    profileAbortRef.current?.abort();
    const ctrl = new AbortController();
    profileAbortRef.current = ctrl;
    setProfileBusy(true);
    setProfileBanner(null);
    try {
      const res = await applyProfileSettings(
        serverProfile.id,
        { rules: draftRules, style_id: draftStyleId },
        ctrl.signal,
      );
      if (res.kind === "applied") {
        setProfileBanner({ tone: "ok", text: "Profilul a fost trimis la server." });
      } else {
        setProfileBanner({ tone: "warn", text: res.message });
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      setProfileBanner({
        tone: "bad",
        text: err instanceof Error ? err.message : "Nu am putut trimite profilul la server.",
      });
    } finally {
      if (profileAbortRef.current === ctrl) {
        profileAbortRef.current = null;
        setProfileBusy(false);
      }
    }
  };

  const handleResetProfile = () => {
    if (!serverProfile) return;
    setDraftRules({ ...serverProfile.rules, weights: { ...serverProfile.rules.weights } });
    setDraftStyleId(styleIdOfProfile(serverProfile));
    setProfileBanner(null);
  };

  const handleApplyCost = async () => {
    if (!cost || !costValid || costBusy) return;
    costAbortRef.current?.abort();
    const ctrl = new AbortController();
    costAbortRef.current = ctrl;
    setCostBusy(true);
    setCostBanner(null);
    try {
      const res = await applyCostSettings(
        { mode: draftMode, cap_total_usd: draftCapTotal, cap_hour_usd: draftCapHour },
        ctrl.signal,
      );
      if (res.kind === "applied") {
        setCostBanner({ tone: "ok", text: "Setările de cost au fost trimise la server." });
      } else {
        setCostBanner({ tone: "warn", text: res.message });
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      setCostBanner({
        tone: "bad",
        text: err instanceof Error ? err.message : "Nu am putut trimite setările de cost.",
      });
    } finally {
      if (costAbortRef.current === ctrl) {
        costAbortRef.current = null;
        setCostBusy(false);
      }
    }
  };

  const handleResetCost = () => {
    if (!cost) return;
    setDraftMode(cost.mode);
    setDraftCapTotal(cost.cap_total_usd);
    setDraftCapHour(cost.cap_hour_usd);
    setCostBanner(null);
  };

  const totalPct = cost && cost.cap_total_usd > 0
    ? Math.min(100, Math.round((cost.spent_usd / cost.cap_total_usd) * 100))
    : 0;
  const hourPct = cost && cost.cap_hour_usd > 0
    ? Math.min(100, Math.round((cost.spent_last_hour_usd / cost.cap_hour_usd) * 100))
    : 0;

  return (
    <main data-testid="space-Setari" className="min-h-0 flex-1 overflow-y-auto bg-bg p-4 2xl:p-6">
      <div className="mx-auto flex max-w-[1720px] flex-col gap-5">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-rule pb-3">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-xl font-extrabold tracking-tight text-ink">Setări</h1>
            {state?.clock.mode === "example" && (
              <StatusBadge testId="settings-example-badge" tone="warn">
                Date de exemplu
              </StatusBadge>
            )}
          </div>
          <span className="text-sm text-ink-muted">
            Valorile active vin de la server; modificările neacceptate nu sunt afișate ca aplicate.
          </span>
        </div>

        {/* Rândul 1: Profil & Stil (stânga) + Cost & Moduri (dreapta) */}
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)] 2xl:gap-5">
          {/* Profil și stil */}
          <section
            data-testid="settings-profile"
            className="flex flex-col gap-4 rounded-lg border border-rule bg-panel p-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Sliders className="size-4 text-accent" />
                <h2 className="text-base font-bold text-ink">Profil și stil</h2>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {profileDirty && (
                  <StatusBadge testId="profile-draft-badge" tone="warn">
                    Neaplicat pe server
                  </StatusBadge>
                )}
                <div className="flex items-center gap-1.5">
                  {profiles.map((p) => {
                    const active = serverProfile?.id === p.id;
                    const isObserved = observedProfileId === p.id;
                    return (
                      <button
                        key={p.id}
                        type="button"
                        data-testid={`profile-select-${p.id}`}
                        onClick={() => {
                          setSelectedProfileId(p.id);
                          setDraftRules({ ...p.rules, weights: { ...p.rules.weights } });
                          setDraftStyleId(styleIdOfProfile(p));
                          setProfileBanner(null);
                        }}
                        className={cn(
                          "rounded px-3 py-1.5 text-sm font-bold transition-colors",
                          active
                            ? "bg-accent text-accent-ink"
                            : "bg-bg text-ink-soft ring-1 ring-inset ring-rule hover:text-ink",
                        )}
                      >
                        {p.name}
                        {isObserved ? " · activ" : ""}
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>

            {!serverProfile || !draftRules ? (
              <EmptyState
                compact
                testId="setari-empty-profile"
                icon={<Sliders className="size-6" />}
                title="Niciun profil disponibil încă"
                description="Profilele apar imediat ce serverul trimite starea serii."
              />
            ) : (
              <>
                {/* Ponderi */}
                <div className="flex flex-col gap-2">
                  <div className="flex items-center justify-between">
                    <h3 className="text-sm font-semibold text-ink">Ponderile scorului</h3>
                    <span
                      data-testid="profile-weights-sum"
                      className={cn(
                        "tabular rounded px-2 py-0.5 text-[13px] font-bold",
                        weightsValid ? "bg-ok/15 text-ok" : "bg-bad/15 text-bad",
                      )}
                    >
                      Suma: {num(wSum, 0)} / 100
                    </span>
                  </div>
                  <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
                    {SCORE_PARTS.map((part) => (
                      <label
                        key={part.key}
                        className="flex flex-col gap-1 rounded border border-rule bg-bg px-2.5 py-2"
                      >
                        <span className="truncate text-[13px] text-ink-muted" title={part.label}>
                          {part.shortLabel}
                        </span>
                        <input
                          type="number"
                          min={0}
                          max={100}
                          step={5}
                          data-testid={`profile-weight-${part.key}`}
                          value={numInputValue(draftRules.weights[part.key])}
                          onChange={(e) => {
                            const val = parseNumInput(e.target.value);
                            setDraftRules((prev) => (prev ? {
                              ...prev,
                              weights: { ...prev.weights, [part.key]: val },
                            } : prev));
                          }}
                          className="tabular w-full rounded border border-rule bg-panel px-2 py-1 text-sm font-bold text-ink focus:border-accent focus:outline-none"
                        />
                      </label>
                    ))}
                  </div>
                </div>

                {/* Praguri + Lungimi */}
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div className="flex flex-col gap-2 rounded border border-rule bg-bg p-3">
                    <div className="flex items-center justify-between gap-2">
                      <h3 className="text-sm font-semibold text-ink">Praguri de selecție</h3>
                      {!thresholdsValid && (
                        <span data-testid="profile-thresholds-error" className="text-[13px] font-semibold text-bad">
                          scor 0–100 · încredere 0–1
                        </span>
                      )}
                    </div>
                    <div className="grid grid-cols-3 gap-2">
                      <label className="flex flex-col gap-1">
                        <span className="text-[13px] text-ink-muted">Gata (scor)</span>
                        <input
                          type="number"
                          min={0}
                          max={100}
                          data-testid="profile-ready-score"
                          value={numInputValue(draftRules.ready_min_score)}
                          onChange={(e) => setDraftRules((p) => (p ? { ...p, ready_min_score: parseNumInput(e.target.value) } : p))}
                          className="tabular rounded border border-rule bg-panel px-2 py-1 text-sm font-bold text-ink focus:border-accent focus:outline-none"
                        />
                      </label>
                      <label className="flex flex-col gap-1">
                        <span className="text-[13px] text-ink-muted">Încredere</span>
                        <input
                          type="number"
                          min={0}
                          max={1}
                          step={0.05}
                          data-testid="profile-ready-conf"
                          value={numInputValue(draftRules.ready_min_confidence)}
                          onChange={(e) => setDraftRules((p) => (p ? { ...p, ready_min_confidence: parseNumInput(e.target.value) } : p))}
                          className="tabular rounded border border-rule bg-panel px-2 py-1 text-sm font-bold text-ink focus:border-accent focus:outline-none"
                        />
                      </label>
                      <label className="flex flex-col gap-1">
                        <span className="text-[13px] text-ink-muted">Montaj min.</span>
                        <input
                          type="number"
                          min={0}
                          max={100}
                          data-testid="profile-edit-score"
                          value={numInputValue(draftRules.edit_min_score)}
                          onChange={(e) => setDraftRules((p) => (p ? { ...p, edit_min_score: parseNumInput(e.target.value) } : p))}
                          className="tabular rounded border border-rule bg-panel px-2 py-1 text-sm font-bold text-ink focus:border-accent focus:outline-none"
                        />
                      </label>
                    </div>
                  </div>

                  <div className="flex flex-col gap-2 rounded border border-rule bg-bg p-3">
                    <div className="flex items-center justify-between">
                      <h3 className="text-sm font-semibold text-ink">Lungimea clipului (s)</h3>
                      {!lengthsValid && (
                        <span className="text-[13px] font-semibold text-bad">1 ≤ minim ≤ țintă ≤ maxim ≤ 120</span>
                      )}
                    </div>
                    <div className="grid grid-cols-3 gap-2">
                      <label className="flex flex-col gap-1">
                        <span className="text-[13px] text-ink-muted">Minim</span>
                        <input
                          type="number"
                          min={1}
                          max={120}
                          data-testid="profile-len-min"
                          value={numInputValue(draftRules.min_len_s)}
                          onChange={(e) => setDraftRules((p) => (p ? { ...p, min_len_s: parseNumInput(e.target.value) } : p))}
                          className="tabular rounded border border-rule bg-panel px-2 py-1 text-sm font-bold text-ink focus:border-accent focus:outline-none"
                        />
                      </label>
                      <label className="flex flex-col gap-1">
                        <span className="text-[13px] text-ink-muted">Țintă</span>
                        <input
                          type="number"
                          min={1}
                          max={120}
                          data-testid="profile-len-target"
                          value={numInputValue(draftRules.target_len_s)}
                          onChange={(e) => setDraftRules((p) => (p ? { ...p, target_len_s: parseNumInput(e.target.value) } : p))}
                          className="tabular rounded border border-rule bg-panel px-2 py-1 text-sm font-bold text-ink focus:border-accent focus:outline-none"
                        />
                      </label>
                      <label className="flex flex-col gap-1">
                        <span className="text-[13px] text-ink-muted">Maxim</span>
                        <input
                          type="number"
                          min={1}
                          max={120}
                          data-testid="profile-len-max"
                          value={numInputValue(draftRules.max_len_s)}
                          onChange={(e) => setDraftRules((p) => (p ? { ...p, max_len_s: parseNumInput(e.target.value) } : p))}
                          className="tabular rounded border border-rule bg-panel px-2 py-1 text-sm font-bold text-ink focus:border-accent focus:outline-none"
                        />
                      </label>
                    </div>
                  </div>
                </div>

                {/* Cadre împrumutate + Stil */}
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <label className="flex cursor-pointer items-start gap-2.5 rounded border border-rule bg-bg p-3 text-sm">
                    <input
                      type="checkbox"
                      data-testid="profile-borrowed-shots"
                      checked={draftRules.borrowed_shots}
                      onChange={(e) => setDraftRules((p) => (p ? { ...p, borrowed_shots: e.target.checked } : p))}
                      className="mt-0.5 size-4 accent-[var(--color-accent)]"
                    />
                    <span className="flex flex-col">
                      <span className="font-semibold text-ink">Cadre împrumutate</span>
                      <span className="text-[13px] text-ink-muted">
                        Permite inserarea de cadre de public, largi sau aeriene din afara ferestrei fazei.
                      </span>
                    </span>
                  </label>

                  <div className="flex flex-col gap-1.5 rounded border border-rule bg-bg p-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex items-center gap-1.5 text-sm font-semibold text-ink">
                        <Sparkles className="size-3.5 text-accent" />
                        Stilul profilului
                      </span>
                      <span className="text-[13px] text-ink-muted">
                        {serverProfile.style ? "Configurat pe server" : "Stil de bază pe server"}
                      </span>
                    </div>
                    <select
                      data-testid="profile-style-select"
                      value={draftStyleId}
                      onChange={(e) => setDraftStyleId(e.target.value)}
                      className="rounded border border-rule bg-panel px-2.5 py-1.5 text-sm font-semibold text-ink focus:border-accent focus:outline-none"
                    >
                      {STYLE_CHOICES.map((st) => (
                        <option key={st.id} value={st.id}>
                          {st.label} — {st.hint}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                {profileBanner && (
                  <div
                    data-testid="profile-banner"
                    className={cn(
                      "flex items-start gap-2 rounded border px-3 py-2 text-sm",
                      profileBanner.tone === "ok"
                        ? "border-ok/40 bg-ok/10 text-ok"
                        : profileBanner.tone === "warn"
                          ? "border-warn/40 bg-warn/10 text-warn"
                          : "border-bad/40 bg-bad/10 text-bad",
                    )}
                  >
                    {profileBanner.tone === "ok" && <CheckCircle2 className="mt-0.5 size-4 shrink-0" />}
                    {profileBanner.tone === "warn" && <AlertTriangle className="mt-0.5 size-4 shrink-0" />}
                    {profileBanner.tone === "bad" && <XCircle className="mt-0.5 size-4 shrink-0" />}
                    <span>{profileBanner.text}</span>
                  </div>
                )}

                <div className="flex flex-wrap items-center justify-end gap-2">
                  {profileDirty && (
                    <button
                      type="button"
                      data-testid="profile-reset-btn"
                      onClick={handleResetProfile}
                      className="flex items-center gap-1.5 rounded border border-rule bg-panel-2 px-3 py-1.5 text-sm font-semibold text-ink-soft hover:text-ink"
                    >
                      <RotateCcw className="size-4" />
                      <span>Revino la valorile serverului</span>
                    </button>
                  )}
                  <button
                    type="button"
                    data-testid="profile-apply-btn"
                    disabled={!profileValid || profileBusy}
                    onClick={() => void handleApplyProfile()}
                    className="rounded bg-accent px-4 py-1.5 text-sm font-bold text-accent-ink hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-45"
                  >
                    {profileBusy ? "Se trimite…" : "Aplică profilul"}
                  </button>
                </div>
              </>
            )}
          </section>

          {/* Cost și moduri */}
          <section
            data-testid="settings-cost"
            className="flex flex-col gap-4 rounded-lg border border-rule bg-panel p-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Wallet className="size-4 text-accent" />
                <h2 className="text-base font-bold text-ink">Cost și mod de lucru</h2>
              </div>
              <div className="flex items-center gap-2">
                {costDirty && (
                  <StatusBadge testId="cost-draft-badge" tone="warn">
                    Neaplicat pe server
                  </StatusBadge>
                )}
                {cost && (
                  <StatusBadge testId="cost-active-mode" tone={cost.mode === "recorded" ? "accent" : "neutral"}>
                    Activ: {COST_MODE_LABEL[cost.mode]}
                  </StatusBadge>
                )}
              </div>
            </div>

            {!cost ? (
              <p className="text-sm text-ink-muted">Datele de cost nu au ajuns încă de la server.</p>
            ) : (
              <>
                {/* Rezumat consum live */}
                <div className="tabular grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                  <div className="rounded border border-rule bg-bg p-3">
                    <div className="flex items-center justify-between text-[13px] text-ink-muted">
                      <span>
                        Cheltuit pe proiect
                        {cost.requests_total != null && ` · ${cost.requests_total} cereri`}
                      </span>
                      <span>{totalPct}%</span>
                    </div>
                    <div data-testid="cost-total-spent" className="mt-1 text-base font-extrabold text-ink">
                      {usd(cost.spent_usd)} <span className="font-normal text-ink-muted">/ {usd(cost.cap_total_usd)}</span>
                    </div>
                    <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-panel-2">
                      <div className="h-full bg-accent" style={{ width: `${totalPct}%` }} />
                    </div>
                    {cost.evening_spent_usd != null && (
                      <div data-testid="cost-evening-breakdown" className="mt-2 text-[13px] text-ink-muted">
                        Seara curentă: <span className="font-semibold text-ink-soft">{usd(cost.evening_spent_usd)}</span>
                        {cost.evening_by_use && Object.keys(cost.evening_by_use).length > 0 && (
                          <>
                            {" "}({Object.entries(cost.evening_by_use)
                              .map(([k, v]) => `${USE_LABEL[k] ?? k} ${usd(v)}`)
                              .join(" · ")})
                          </>
                        )}
                      </div>
                    )}
                  </div>

                  <div className="rounded border border-rule bg-bg p-3">
                    <div className="flex items-center justify-between text-[13px] text-ink-muted">
                      <span>Ultima oră · {cost.calls} apeluri</span>
                      <span>{hourPct}%</span>
                    </div>
                    <div data-testid="cost-hour-spent" className="mt-1 text-base font-extrabold text-ink">
                      {usd(cost.spent_last_hour_usd)} <span className="font-normal text-ink-muted">/ {usd(cost.cap_hour_usd)}</span>
                    </div>
                    <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-panel-2">
                      <div className="h-full bg-accent" style={{ width: `${hourPct}%` }} />
                    </div>
                  </div>
                </div>

                {/* Moduri */}
                <fieldset className="flex flex-col gap-2">
                  <legend className="text-sm font-semibold text-ink">Modul Redactorului</legend>
                  {COST_MODES.map((m) => {
                    const checked = draftMode === m.value;
                    const isServer = cost.mode === m.value;
                    return (
                      <label
                        key={m.value}
                        data-testid={`cost-mode-${m.value}`}
                        className={cn(
                          "flex cursor-pointer items-start gap-2.5 rounded border px-3 py-2 text-sm transition-colors",
                          checked
                            ? "border-accent bg-accent/10 text-ink"
                            : "border-rule bg-bg text-ink-soft hover:border-ink-muted",
                        )}
                      >
                        <input
                          type="radio"
                          name="cost-mode"
                          value={m.value}
                          checked={checked}
                          onChange={() => setDraftMode(m.value)}
                          className="mt-1 accent-[var(--color-accent)]"
                        />
                        <span className="flex flex-col">
                          <span className="font-semibold text-ink">
                            {m.label}
                            {isServer && <span className="ml-2 text-[13px] font-normal text-ok">(activ pe server)</span>}
                          </span>
                          <span className="text-[13px] text-ink-muted">{m.hint}</span>
                        </span>
                      </label>
                    );
                  })}
                </fieldset>

                {/* Plafoane */}
                <div className="grid grid-cols-2 gap-3">
                  <label className="flex flex-col gap-1">
                    <span className="text-[13px] font-semibold text-ink-soft">Plafon total ($)</span>
                    <input
                      type="number"
                      min={0}
                      step={5}
                      data-testid="cost-cap-total"
                      value={numInputValue(draftCapTotal)}
                      onChange={(e) => setDraftCapTotal(parseNumInput(e.target.value))}
                      className="tabular rounded border border-rule bg-bg px-3 py-1.5 text-sm font-bold text-ink focus:border-accent focus:outline-none"
                    />
                  </label>
                  <label className="flex flex-col gap-1">
                    <span className="text-[13px] font-semibold text-ink-soft">Plafon pe oră ($)</span>
                    <input
                      type="number"
                      min={0}
                      step={1}
                      data-testid="cost-cap-hour"
                      value={numInputValue(draftCapHour)}
                      onChange={(e) => setDraftCapHour(parseNumInput(e.target.value))}
                      className="tabular rounded border border-rule bg-bg px-3 py-1.5 text-sm font-bold text-ink focus:border-accent focus:outline-none"
                    />
                  </label>
                </div>

                {costBanner && (
                  <div
                    data-testid="cost-banner"
                    className={cn(
                      "flex items-start gap-2 rounded border px-3 py-2 text-sm",
                      costBanner.tone === "ok"
                        ? "border-ok/40 bg-ok/10 text-ok"
                        : costBanner.tone === "warn"
                          ? "border-warn/40 bg-warn/10 text-warn"
                          : "border-bad/40 bg-bad/10 text-bad",
                    )}
                  >
                    {costBanner.tone === "ok" && <CheckCircle2 className="mt-0.5 size-4 shrink-0" />}
                    {costBanner.tone === "warn" && <AlertTriangle className="mt-0.5 size-4 shrink-0" />}
                    {costBanner.tone === "bad" && <XCircle className="mt-0.5 size-4 shrink-0" />}
                    <span>{costBanner.text}</span>
                  </div>
                )}

                <div className="flex flex-wrap items-center justify-end gap-2">
                  {costDirty && (
                    <button
                      type="button"
                      data-testid="cost-reset-btn"
                      onClick={handleResetCost}
                      className="flex items-center gap-1.5 rounded border border-rule bg-panel-2 px-3 py-1.5 text-sm font-semibold text-ink-soft hover:text-ink"
                    >
                      <RotateCcw className="size-4" />
                      <span>Revino la valorile serverului</span>
                    </button>
                  )}
                  <button
                    type="button"
                    data-testid="cost-apply-btn"
                    disabled={!costValid || costBusy}
                    onClick={() => void handleApplyCost()}
                    className="rounded bg-accent px-4 py-1.5 text-sm font-bold text-accent-ink hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-45"
                  >
                    {costBusy ? "Se trimite…" : "Aplică setările de cost"}
                  </button>
                </div>
              </>
            )}
          </section>
        </div>

        {/* Rândul 2: Verdictul judecătorului (0.14.0) */}
        <ClipJudgePanel clips={state?.clips ?? []} />

        {/* Rândul 3: Starea surselor (decalaj, derivă, goluri) + buton „Adaugă o cameră” */}
        <SourceHealthPanel onAddAngle={() => setAddAngleOpen(true)} />
      </div>

      <AddAngleDialog open={addAngleOpen} onClose={() => setAddAngleOpen(false)} />
    </main>
  );
}
