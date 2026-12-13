import { useCallback, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Check, Copy, Download, ExternalLink, Film, FileText, Lock, Package, QrCode, Smartphone, X,
} from "lucide-react";
import { useGreffier } from "@/store/state";
import { approveClip, isServerUrl, mediaUrl, rejectClip } from "@/lib/api";
import { RIGHTS_LABEL, type Clip, type ClipStatus } from "@/lib/contract";
import { CLIP_STATUS_LABEL, clipMoment, momentTitle, STATUS_TONE } from "@/lib/derive";
import {
  canExportClip, countClipsByStatus, DELIVERY_STATUS_ORDER, ensureAiDisclosure,
  formatKitTexts, isApprovedButBlocked, isKitEligible,
} from "@/lib/delivery";
import { duration, num, wallClock } from "@/lib/format";
import { StatusBadge } from "@/components/StatusBadge";
import { EmptyState } from "@/components/EmptyState";
import { PhoneQrDialog } from "@/components/PhoneQrDialog";
import { generateQr, qrSvgPath } from "@/lib/qr";
import {
  buildPhoneUrl, getActivePhoneKey, getOrCreatePhoneCode, getSavedPhoneOrigin,
  isLocalHostname, parsePhoneOrigin, subscribePhoneCode, subscribePhoneOrigin,
} from "@/lib/phoneLink";
import { cn } from "@/lib/utils";

type FilterStatus = "all" | ClipStatus;

const FILTER_LABELS: Record<FilterStatus, string> = {
  all: "Toate",
  approved: "Aprobate",
  ready: "Gata",
  review: "De văzut",
  rendering: "Se randează",
  sent: "Trimise",
  rejected: "Respinse",
};

function DeliveryQrCard({ onOpenDialog }: { onOpenDialog: () => void }) {
  const code = useSyncExternalStore(subscribePhoneCode, getOrCreatePhoneCode);
  const savedOrigin = useSyncExternalStore(subscribePhoneOrigin, getSavedPhoneOrigin);
  const currentOrigin = typeof window !== "undefined" ? window.location.origin : "http://127.0.0.1:5173";
  const effectiveOrigin = savedOrigin || currentOrigin;
  const parsed = useMemo(() => parsePhoneOrigin(effectiveOrigin), [effectiveOrigin]);
  const isLocal = parsed ? isLocalHostname(parsed.hostname) : true;

  const qr = useMemo(() => {
    if (!parsed || isLocal || !code) return null;
    try {
      const url = buildPhoneUrl({ origin: parsed.origin, code });
      const matrix = generateQr(url);
      return { url, svg: qrSvgPath(matrix, 4) };
    } catch {
      return null;
    }
  }, [parsed, isLocal, code]);

  const localRoute = buildPhoneUrl({ code });

  return (
    <section
      data-testid="delivery-qr-card"
      className="flex flex-col gap-3 rounded-lg border border-rule bg-panel p-4"
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Smartphone className="size-4 text-accent" />
          <h2 className="text-base font-bold text-ink">Telefonul producătorului</h2>
        </div>
        <span className="tabular rounded bg-panel-2 px-2 py-0.5 font-mono text-sm font-bold tracking-wider text-ink ring-1 ring-rule">
          {code}
        </span>
      </div>

      <div className="flex items-center gap-4">
        {qr ? (
          <div className="shrink-0 rounded bg-white p-2 ring-1 ring-black/15">
            <svg
              data-testid="delivery-qr-svg"
              viewBox={qr.svg.viewBox}
              shapeRendering="crispEdges"
              role="img"
              aria-label={`Cod QR pentru ${qr.url}`}
              className="block size-28"
            >
              <rect width="100%" height="100%" fill="#ffffff" />
              <path d={qr.svg.path} fill="#000000" />
            </svg>
          </div>
        ) : (
          <div className="flex size-28 shrink-0 flex-col items-center justify-center gap-1 rounded border border-dashed border-rule bg-bg p-2 text-center text-[13px] text-ink-muted">
            <QrCode className="size-7 text-ink-muted" />
            <span>Alege adresa de hotspot</span>
          </div>
        )}

        <div className="flex min-w-0 flex-1 flex-col gap-2">
          <p className="text-sm leading-snug text-ink-soft">
            {qr
              ? "Scanează codul pentru a aproba clipuri sau a trimite filmări direct de pe telefon."
              : "Deschide fereastra QR pentru a seta adresa de hotspot sau tunel securizat."}
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              data-testid="delivery-open-qr"
              onClick={onOpenDialog}
              className="flex items-center gap-1.5 rounded border border-rule bg-panel-2 px-3 py-1.5 text-sm font-semibold text-ink hover:border-accent/60 hover:text-accent"
            >
              <QrCode className="size-4" />
              <span>Cod QR și adresă</span>
            </button>
            <Link
              to={localRoute}
              data-testid="delivery-open-phone"
              className="flex items-center gap-1 rounded px-2 py-1.5 text-sm font-semibold text-accent hover:underline"
            >
              <ExternalLink className="size-4" />
              <span>Deschide</span>
            </Link>
          </div>
        </div>
      </div>
    </section>
  );
}

/** Spațiul Livrare (B11): coada pe stări, drepturi, kitul serii (doar aprobate și permise + texte), QR. */
export function Livrare() {
  const state = useGreffier((s) => s.state);
  const apply = useGreffier((s) => s.apply);
  const selectClip = useGreffier((s) => s.selectClip);
  const navigate = useNavigate();

  const [filter, setFilter] = useState<FilterStatus>("all");
  const [qrOpen, setQrOpen] = useState(false);
  const [busyIds, setBusyIds] = useState<Record<string, boolean>>({});
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [kitCopied, setKitCopied] = useState(false);
  const inFlightRef = useRef<Set<string>>(new Set());

  const clips = useMemo(() => state?.clips ?? [], [state?.clips]);
  const counts = useMemo(() => countClipsByStatus(clips), [clips]);
  const kitClips = useMemo(() => clips.filter(isKitEligible), [clips]);
  const blockedApproved = useMemo(() => clips.filter(isApprovedButBlocked), [clips]);

  const orderedClips = useMemo(() => {
    const rank = new Map(DELIVERY_STATUS_ORDER.map((s, i) => [s, i]));
    const list = filter === "all" ? clips : clips.filter((c) => c.status === filter);
    return [...list].sort((a, b) => (rank.get(a.status) ?? 9) - (rank.get(b.status) ?? 9));
  }, [clips, filter]);

  const eveningName = state?.clock.name?.trim()
    || (state?.clock.mode === "example" ? "Seara de exemplu" : "Seara live");
  const isExample = state?.clock.mode === "example";

  const handleDecide = useCallback(async (clip: Clip, action: "approve" | "reject") => {
    if (!state) return;
    const target: ClipStatus = action === "approve" ? "approved" : "rejected";
    if (clip.status === target || clip.status === "sent" || clip.status === "rendering") return;
    if (inFlightRef.current.has(clip.id)) return;

    if (state.clock.mode === "example") {
      apply({ type: "clip.updated", seq: -1, t: state.clock.now_t, data: { ...clip, status: target } });
      setNotes((prev) => ({ ...prev, [clip.id]: "Mod exemplu: stare schimbată doar pe ecran." }));
      return;
    }

    inFlightRef.current.add(clip.id);
    setBusyIds((prev) => ({ ...prev, [clip.id]: true }));
    setNotes((prev) => {
      const next = { ...prev };
      delete next[clip.id];
      return next;
    });
    const startedAt = state.clock.started_at;
    try {
      const updated = await (action === "approve" ? approveClip(clip.id) : rejectClip(clip.id));
      const cur = useGreffier.getState().state;
      if (cur?.clock.started_at !== startedAt) return;
      apply({ type: "clip.updated", seq: -1, t: cur.clock.now_t, data: updated });
    } catch (err) {
      setNotes((prev) => ({
        ...prev,
        [clip.id]: err instanceof Error ? err.message : "Nu am putut salva decizia pe server.",
      }));
    } finally {
      inFlightRef.current.delete(clip.id);
      setBusyIds((prev) => {
        const next = { ...prev };
        delete next[clip.id];
        return next;
      });
    }
  }, [state, apply]);

  const handleDownloadClip = useCallback(async (clip: Clip) => {
    if (!canExportClip(clip)) return;
    const url = mediaUrl(clip.files.final);
    if (!url || isExample) {
      setNotes((prev) => ({
        ...prev,
        [clip.id]: isExample
          ? "Mod exemplu: fișierul video există doar pe serverul live."
          : "Fișierul video nu este încă disponibil pe server.",
      }));
      return;
    }
    try {
      const key = getActivePhoneKey();
      const headers = key && isServerUrl(url) ? { "X-Greffier-Key": key } : undefined;
      const res = await fetch(url, headers ? { headers } : undefined);
      if (!res.ok) throw new Error("Fișierul nu a putut fi descărcat de pe server.");
      const blob = await res.blob();
      const objUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = objUrl;
      a.download = `${clip.id}.mp4`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(objUrl), 1000);
    } catch (err) {
      setNotes((prev) => ({
        ...prev,
        [clip.id]: err instanceof Error ? err.message : "Descărcarea a eșuat.",
      }));
    }
  }, [isExample]);

  const handleCopyText = useCallback(async (clipId: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(clipId);
      window.setTimeout(() => setCopiedId((cur) => (cur === clipId ? null : cur)), 1800);
    } catch {
      setNotes((prev) => ({ ...prev, [clipId]: "Nu am putut copia automat textul." }));
    }
  }, []);

  const handleCopyAllKit = useCallback(async () => {
    const content = formatKitTexts(clips, state, eveningName);
    try {
      await navigator.clipboard.writeText(content);
      setKitCopied(true);
      window.setTimeout(() => setKitCopied(false), 1800);
    } catch {
      // ignore
    }
  }, [clips, state, eveningName]);

  const handleDownloadKitTexts = useCallback(() => {
    const content = formatKitTexts(clips, state, eveningName);
    const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
    const objUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = objUrl;
    a.download = "kit-serii-texte.txt";
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(objUrl), 1000);
  }, [clips, state, eveningName]);

  return (
    <main data-testid="space-Livrare" className="min-h-0 flex-1 overflow-y-auto bg-bg p-4 2xl:p-6">
      <div className="mx-auto flex max-w-[1720px] flex-col gap-4 2xl:gap-5">
        {/* Antet + filtre pe stări */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-rule pb-3">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-xl font-extrabold tracking-tight text-ink">Livrare</h1>
            {isExample && (
              <StatusBadge testId="delivery-example-badge" tone="warn">
                Date de exemplu · descărcarea merge în modul live
              </StatusBadge>
            )}
          </div>

          <div data-testid="delivery-status-filters" className="flex flex-wrap items-center gap-1.5">
            {(["all", ...DELIVERY_STATUS_ORDER] as FilterStatus[]).map((st) => {
              const count = st === "all" ? clips.length : counts[st];
              const active = filter === st;
              return (
                <button
                  key={st}
                  type="button"
                  data-testid={`delivery-filter-${st}`}
                  onClick={() => setFilter(st)}
                  className={cn(
                    "tabular flex items-center gap-1.5 rounded px-2.5 py-1.5 text-sm font-semibold transition-colors",
                    active
                      ? "bg-accent/15 text-accent ring-1 ring-inset ring-accent/50"
                      : "bg-panel text-ink-soft ring-1 ring-inset ring-rule hover:text-ink",
                  )}
                >
                  <span>{FILTER_LABELS[st]}</span>
                  <span className="rounded bg-bg/70 px-1.5 py-0.2 text-[13px] font-bold">{count}</span>
                </button>
              );
            })}
          </div>
        </div>

        {/* Două coloane: Coada pe stări (stânga) + Kitul serii & QR (dreapta) */}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_390px] 2xl:grid-cols-[minmax(0,1fr)_460px] 2xl:gap-5">
          {/* Coada pe stări */}
          <section data-testid="delivery-queue" className="flex min-w-0 flex-col gap-3">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-base font-bold text-ink">
                Coada de clipuri <span className="tabular font-normal text-ink-muted">({orderedClips.length})</span>
              </h2>
              <span className="text-sm text-ink-muted">
                Fiecare clip poartă marcajul „Montat automat cu AI”.
              </span>
            </div>

            {!state ? (
              <EmptyState
                testId="delivery-no-state"
                icon={<Package className="size-7" />}
                title="Se așteaptă datele serii"
                description="Nu există date primite de la server încă. Coada apare imediat ce se conectează motorul."
              />
            ) : orderedClips.length === 0 ? (
              <EmptyState
                testId="delivery-empty-queue"
                icon={<Film className="size-7" />}
                title="Niciun clip în această stare"
                description="Schimbă filtrul de sus sau așteaptă să se termine următorul clip."
              />
            ) : (
              <div className="flex flex-col gap-3">
                {orderedClips.map((clip) => {
                  const moment = clipMoment(state, clip);
                  const title = momentTitle(moment, clip);
                  const allowed = canExportClip(clip);
                  const poster = !isExample ? mediaUrl(clip.files.poster) : null;
                  const locked = clip.status === "sent" || clip.status === "rendering";
                  const busy = !!busyIds[clip.id];
                  const note = notes[clip.id];

                  return (
                    <article
                      key={clip.id}
                      data-testid="delivery-clip-card"
                      data-clip-id={clip.id}
                      data-status={clip.status}
                      data-rights={clip.rights}
                      className="flex flex-col gap-3 rounded-lg border border-rule bg-panel p-3.5 sm:flex-row sm:items-start"
                    >
                      {/* Miniatură 9:16 */}
                      <div className="relative h-28 w-16 shrink-0 overflow-hidden rounded bg-bg ring-1 ring-rule">
                        {poster ? (
                          <img src={poster} alt={title} className="size-full object-cover" />
                        ) : (
                          <div className="flex size-full flex-col items-center justify-center gap-1 text-ink-muted">
                            <Film className="size-5" />
                            <span className="tabular text-[13px]">{duration(clip.duration_s)}</span>
                          </div>
                        )}
                      </div>

                      {/* Detalii + drepturi + acțiuni */}
                      <div className="flex min-w-0 flex-1 flex-col gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="truncate text-base font-bold text-ink">{title}</h3>
                          <StatusBadge testId="delivery-clip-status" tone={STATUS_TONE[clip.status]}>
                            {CLIP_STATUS_LABEL[clip.status]}
                          </StatusBadge>
                          {clip.rehearsal && <StatusBadge testId="delivery-clip-rehearsal" tone="neutral">de la repetiție</StatusBadge>}
                          <StatusBadge
                            testId="delivery-clip-rights"
                            tone={allowed ? "neutral" : "warn"}
                            title={RIGHTS_LABEL[clip.rights]}
                          >
                            {!allowed && <Lock className="mr-1 inline size-3" />}
                            {RIGHTS_LABEL[clip.rights]}
                          </StatusBadge>
                          <span className="tabular ml-auto text-sm text-ink-muted">
                            {duration(clip.duration_s)} · {wallClock(clip.created_at)}
                          </span>
                        </div>

                        <div className="flex flex-wrap items-center gap-3 text-sm text-ink-soft">
                          {moment && (
                            <span className="tabular">
                              Scor <strong className="text-ink">{num(moment.score_total, 0)}</strong>/100 · încredere {num(moment.confidence, 2)}
                            </span>
                          )}
                          <span className="text-ink-muted">Montat automat cu AI</span>
                        </div>

                        {clip.texts.post_text && (
                          <p className="line-clamp-2 text-sm text-ink-soft">{ensureAiDisclosure(clip.texts.post_text)}</p>
                        )}

                        {!allowed && (
                          <p data-testid="delivery-rights-block" className="text-sm font-medium text-warn">
                            Doar previzualizare: descărcarea, partajarea și intrarea în kit sunt blocate.
                          </p>
                        )}

                        {note && (
                          <p data-testid="delivery-clip-note" className="text-sm text-warn">
                            {note}
                          </p>
                        )}

                        <div className="mt-1 flex flex-wrap items-center gap-2">
                          <button
                            type="button"
                            data-testid="delivery-approve-btn"
                            disabled={busy || locked || clip.status === "approved"}
                            onClick={() => void handleDecide(clip, "approve")}
                            className={cn(
                              "flex items-center gap-1.5 rounded px-3 py-1.5 text-sm font-bold transition-colors",
                              clip.status === "approved"
                                ? "bg-ok/20 text-ok ring-1 ring-inset ring-ok/50"
                                : "bg-accent text-accent-ink hover:brightness-105 disabled:opacity-45",
                            )}
                          >
                            <Check className="size-4" />
                            <span>{clip.status === "approved" ? "Aprobat" : "Aprobă"}</span>
                          </button>

                          <button
                            type="button"
                            data-testid="delivery-reject-btn"
                            disabled={busy || locked || clip.status === "rejected"}
                            onClick={() => void handleDecide(clip, "reject")}
                            className={cn(
                              "flex items-center gap-1.5 rounded px-3 py-1.5 text-sm font-semibold transition-colors",
                              clip.status === "rejected"
                                ? "bg-bad/20 text-bad ring-1 ring-inset ring-bad/50"
                                : "bg-panel-2 text-ink ring-1 ring-inset ring-rule hover:text-bad disabled:opacity-45",
                            )}
                          >
                            <X className="size-4" />
                            <span>{clip.status === "rejected" ? "Respins" : "Respinge"}</span>
                          </button>

                          {allowed && clip.status !== "rendering" && (
                            <button
                              type="button"
                              data-testid="delivery-download-btn"
                              onClick={() => void handleDownloadClip(clip)}
                              className="flex items-center gap-1.5 rounded border border-rule bg-panel-2 px-3 py-1.5 text-sm font-semibold text-ink hover:border-accent/60 hover:text-accent"
                            >
                              <Download className="size-4" />
                              <span>Descarcă video</span>
                            </button>
                          )}

                          <button
                            type="button"
                            data-testid="delivery-open-montaj"
                            onClick={() => {
                              selectClip(clip.id);
                              navigate("/montaj");
                            }}
                            className="ml-auto rounded px-2.5 py-1.5 text-sm font-semibold text-ink-soft hover:bg-panel-2 hover:text-ink"
                          >
                            Vezi în Montaj
                          </button>
                        </div>
                      </div>
                    </article>
                  );
                })}
              </div>
            )}
          </section>

          {/* Coloana dreaptă: Kitul serii + QR */}
          <aside className="flex min-w-0 flex-col gap-4">
            <section
              data-testid="delivery-kit"
              className="flex flex-col gap-3 rounded-lg border border-rule bg-panel p-4"
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Package className="size-4 text-accent" />
                  <h2 className="text-base font-bold text-ink">Kitul serii</h2>
                </div>
                <span data-testid="delivery-kit-count" className="tabular rounded bg-panel-2 px-2 py-0.5 text-sm font-bold text-ink ring-1 ring-rule">
                  {kitClips.length} {kitClips.length === 1 ? "clip" : "clipuri"}
                </span>
              </div>

              <p className="text-sm text-ink-soft">
                Include doar clipurile aprobate cu drepturi „al nostru” sau „cu acord scris”, împreună cu textele de postare.
              </p>

              {blockedApproved.length > 0 && (
                <div
                  data-testid="delivery-kit-blocked-note"
                  className="rounded border border-warn/40 bg-warn/10 px-3 py-2 text-sm text-warn"
                >
                  {blockedApproved.length === 1
                    ? "1 clip aprobat este exclus din kit: material organizator, doar previzualizare."
                    : `${blockedApproved.length} clipuri aprobate sunt excluse din kit: material organizator, doar previzualizare.`}
                </div>
              )}

              {kitClips.length === 0 ? (
                <div data-testid="delivery-kit-empty" className="rounded border border-dashed border-rule bg-bg p-4 text-sm text-ink-muted">
                  Niciun clip pregătit pentru kit încă. Aprobă un clip permis din coadă pentru a-l adăuga aici.
                </div>
              ) : (
                <>
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      data-testid="delivery-kit-copy-all"
                      onClick={() => void handleCopyAllKit()}
                      className="flex flex-1 items-center justify-center gap-1.5 rounded bg-accent px-3 py-2 text-sm font-bold text-accent-ink hover:brightness-105"
                    >
                      {kitCopied ? <Check className="size-4" /> : <Copy className="size-4" />}
                      <span>{kitCopied ? "Texte copiate" : "Copiază toate textele"}</span>
                    </button>
                    <button
                      type="button"
                      data-testid="delivery-kit-download-txt"
                      onClick={handleDownloadKitTexts}
                      className="flex items-center gap-1.5 rounded border border-rule bg-panel-2 px-3 py-2 text-sm font-semibold text-ink hover:border-accent/60 hover:text-accent"
                    >
                      <FileText className="size-4" />
                      <span>Texte (.txt)</span>
                    </button>
                  </div>

                  <div className="flex flex-col gap-2.5">
                    {kitClips.map((clip) => {
                      const moment = clipMoment(state, clip);
                      const title = momentTitle(moment, clip);
                      const postText = ensureAiDisclosure(clip.texts.post_text);
                      return (
                        <div
                          key={clip.id}
                          data-testid="delivery-kit-item"
                          data-clip-id={clip.id}
                          className="flex flex-col gap-1.5 rounded border border-rule bg-bg p-3"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="truncate font-semibold text-ink">{title}</span>
                            <span className="tabular shrink-0 text-[13px] text-ink-muted">
                              {duration(clip.duration_s)}
                            </span>
                          </div>
                          <div className="flex flex-wrap items-center gap-1.5 text-[13px] text-ink-muted">
                            <span>{RIGHTS_LABEL[clip.rights]}</span>
                            {clip.rehearsal && <span data-testid="delivery-kit-rehearsal" className="font-semibold text-ink-soft">· de la repetiție</span>}
                            {clip.texts.top_text.trim() && (
                              <span>· Titlu: {clip.texts.top_text.trim()}</span>
                            )}
                          </div>
                          <p data-testid="delivery-kit-post" className="text-sm text-ink-soft">
                            {postText}
                          </p>
                          <div className="mt-1 flex items-center gap-2">
                            <button
                              type="button"
                              data-testid="delivery-kit-copy-one"
                              onClick={() => void handleCopyText(clip.id, postText)}
                              className="flex items-center gap-1 rounded border border-rule bg-panel-2 px-2.5 py-1 text-[13px] font-semibold text-ink hover:text-accent"
                            >
                              {copiedId === clip.id ? <Check className="size-3.5 text-ok" /> : <Copy className="size-3.5" />}
                              <span>{copiedId === clip.id ? "Copiat" : "Copiază textul"}</span>
                            </button>
                            <button
                              type="button"
                              data-testid="delivery-kit-download-one"
                              onClick={() => void handleDownloadClip(clip)}
                              className="flex items-center gap-1 rounded border border-rule bg-panel-2 px-2.5 py-1 text-[13px] font-semibold text-ink hover:text-accent"
                            >
                              <Download className="size-3.5" />
                              <span>Video</span>
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </>
              )}
            </section>

            <DeliveryQrCard onOpenDialog={() => setQrOpen(true)} />
          </aside>
        </div>
      </div>

      <PhoneQrDialog open={qrOpen} onClose={() => setQrOpen(false)} />
    </main>
  );
}
