import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle, CheckCircle2, Copy, FileVideo, Loader2, ShieldCheck, Upload as UploadIcon, X, XCircle,
} from "lucide-react";
import { useGrefier } from "@/store/state";
import { createUpload, uploadFileBytes } from "@/lib/api";
import {
  RIGHTS_LABEL, UPLOAD_STATUS_LABEL,
  type Angle, type Rights, type Source, type Upload,
} from "@/lib/contract";
import { ANGLE_LABEL } from "@/lib/derive";
import { duration, num, timecode } from "@/lib/format";
import { signedSeconds } from "@/lib/sourceHealth";
import {
  defaultNameFromFile, formatBytes, sourceNameById,
  UPLOAD_ANGLE_OPTIONS, UPLOAD_RIGHTS_OPTIONS, UPLOAD_STATUS_TONE, uploadProgressPct,
} from "@/lib/uploads";
import { StatusBadge } from "@/components/StatusBadge";
import { cn } from "@/lib/utils";

function UploadCard({ upload, sources }: { upload: Upload; sources: Source[] }) {
  const pct = uploadProgressPct(upload);
  const sameName = sourceNameById(sources, upload.same_as_source_id);
  const addedName = sourceNameById(sources, upload.source_id);

  return (
    <div
      data-testid="upload-item"
      data-upload-id={upload.id}
      data-upload-status={upload.status}
      className={cn(
        "flex flex-col gap-2 rounded-lg border p-3 text-sm",
        upload.status === "added"
          ? "border-ok/40 bg-ok/5"
          : upload.status === "same_picture"
            ? "border-warn/45 bg-warn/10"
            : upload.status === "refused"
              ? "border-bad/45 bg-bad/10"
              : "border-rule bg-bg",
      )}
    >
      <div className="flex flex-wrap items-center gap-2">
        {upload.status === "added" && <CheckCircle2 className="size-4 shrink-0 text-ok" />}
        {upload.status === "same_picture" && <Copy className="size-4 shrink-0 text-warn" />}
        {upload.status === "refused" && <XCircle className="size-4 shrink-0 text-bad" />}
        {(upload.status === "uploading" || upload.status === "checking" || upload.status === "aligning") && (
          <Loader2 className="size-4 shrink-0 animate-spin text-accent" />
        )}
        {upload.status === "aligned" && <ShieldCheck className="size-4 shrink-0 text-ok" />}

        <span className="truncate font-bold text-ink">{upload.name || upload.file_name}</span>
        <StatusBadge testId="upload-status-badge" tone={UPLOAD_STATUS_TONE[upload.status]}>
          {UPLOAD_STATUS_LABEL[upload.status]}
        </StatusBadge>
        <span className="ml-auto text-[13px] text-ink-muted">
          {upload.origin === "phone" ? "De pe telefon" : "De pe calculator"} · {ANGLE_LABEL[upload.angle] ?? upload.angle}
        </span>
      </div>

      {/* Progres încărcare */}
      {upload.status === "uploading" && (
        <div className="flex flex-col gap-1">
          <div className="h-2 w-full overflow-hidden rounded-full bg-panel-2">
            <div
              data-testid="upload-progress-bar"
              className="h-full bg-accent transition-all"
              style={{ width: `${pct ?? 0}%` }}
            />
          </div>
          <div className="tabular flex items-center justify-between text-[13px] text-ink-soft">
            <span>{formatBytes(upload.bytes_received)} din {formatBytes(upload.bytes_total)}</span>
            {pct !== null && <span>{pct}%</span>}
          </div>
        </div>
      )}

      {/* Decalaj + încredere + interval când a fost aliniat / adăugat / dublură */}
      {(upload.offset_s != null || upload.confidence != null) && (
        <div data-testid="upload-alignment" className="tabular flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px] text-ink-soft">
          {upload.offset_s != null && (
            <span>
              Decalaj: <strong className="text-ink">{signedSeconds(upload.offset_s)}</strong>
            </span>
          )}
          {upload.confidence != null && (
            <span>
              Încredere: <strong className="text-ink">{num(upload.confidence, 1)}</strong>
            </span>
          )}
          {upload.start_t != null && upload.end_t != null && (
            <span>
              Interval în seară: <strong className="text-ink">{timecode(upload.start_t)}–{timecode(upload.end_t)}</strong>
            </span>
          )}
          {upload.duration_s != null && (
            <span>Durată: {duration(upload.duration_s)}</span>
          )}
        </div>
      )}

      {/* Avertizare dublură */}
      {upload.status === "same_picture" && (
        <div data-testid="upload-duplicate-detail" className="flex items-start gap-2 text-sm text-warn">
          <AlertTriangle className="mt-0.5 size-4 shrink-0" />
          <span>
            Aceeași imagine ca {sameName ? `„${sameName}”` : "o cameră deja prezentă"}
            {upload.similarity != null ? ` (asemănare ${num(upload.similarity, 2)})` : ""}. Nu intră ca unghi nou.
          </span>
        </div>
      )}

      {/* Confirmare adăugare */}
      {upload.status === "added" && (
        <div data-testid="upload-added-detail" className="text-sm text-ok">
          Confirmat ca sursă nouă{addedName ? `: „${addedName}”` : ""}. Montajele următoare o pot folosi.
        </div>
      )}

      {/* Mesajul de la server (română, direct) */}
      {upload.message && (
        <p data-testid="upload-message" className={cn("text-[13px] leading-snug", upload.status === "refused" ? "text-bad" : "text-ink-soft")}>
          {upload.message}
        </p>
      )}

      <div className="flex flex-wrap items-center gap-3 text-[13px] text-ink-muted">
        <span>Fișier: {upload.file_name}</span>
        <span>Drepturi: {RIGHTS_LABEL[upload.rights]}</span>
      </div>
    </div>
  );
}

/** Dialog „Adaugă un unghi” (B11, contract 0.12.0 §10): alegere fișier, unghi, drepturi, progres, aliniere, dubluri, eșecuri. */
export function AddAngleDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const state = useGrefier((s) => s.state);
  const apply = useGrefier((s) => s.apply);
  const sources = useMemo(() => state?.sources ?? [], [state?.sources]);
  const uploads = useMemo(() => state?.uploads ?? [], [state?.uploads]);

  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [angle, setAngle] = useState<Angle>("unknown");
  const [rights, setRights] = useState<Rights | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [localProgress, setLocalProgress] = useState<{ loaded: number; total: number } | null>(null);
  const [activeUploadId, setActiveUploadId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  useEffect(() => () => {
    abortRef.current?.abort();
  }, []);

  if (!open) return null;

  const activeUpload = activeUploadId ? uploads.find((u) => u.id === activeUploadId) ?? null : null;
  const canSubmit = !!file && !!rights && !submitting;

  const handleFileChange = (picked: File | null) => {
    setFile(picked);
    setError(null);
    setActiveUploadId(null);
    setLocalProgress(null);
    if (picked && !name.trim()) {
      setName(defaultNameFromFile(picked.name));
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file || !rights || submitting) return;

    setSubmitting(true);
    setError(null);
    setLocalProgress({ loaded: 0, total: file.size });
    const ctrl = new AbortController();
    abortRef.current = ctrl;

    try {
      const accepted = await createUpload(
        {
          origin: "desktop",
          file_name: file.name,
          bytes_total: file.size,
          name: name.trim() || defaultNameFromFile(file.name) || file.name,
          angle,
          rights,
        },
        ctrl.signal,
      );
      if (file.size > accepted.max_bytes) {
        throw new Error(`Fișierul depășește limita de ${formatBytes(accepted.max_bytes)}.`);
      }
      setActiveUploadId(accepted.upload_id);
      const uploaded = await uploadFileBytes(
        accepted.put_url,
        file,
        (loaded, total) => setLocalProgress({ loaded, total }),
        ctrl.signal,
        accepted.upload_id,
      );
      // Aplicăm starea primită de la server (de obicei „se verifică”) până vin evenimentele următoare.
      const nowT = useGrefier.getState().state?.clock.now_t ?? 0;
      apply({ type: "upload.updated", seq: -1, t: nowT, data: uploaded });
      setLocalProgress(null);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      setError(err instanceof Error ? err.message : "Nu am putut trimite fișierul.");
      setLocalProgress(null);
    } finally {
      if (abortRef.current === ctrl) {
        abortRef.current = null;
        setSubmitting(false);
      }
    }
  };

  return (
    <div
      data-testid="add-angle-backdrop"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-xs"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="add-angle-title"
        data-testid="add-angle-dialog"
        className="flex max-h-[90vh] w-full max-w-2xl flex-col overflow-hidden rounded-lg border border-rule bg-panel text-ink shadow-2xl"
      >
        <div className="flex items-center justify-between gap-3 border-b border-rule px-5 py-3.5">
          <div className="flex items-center gap-2">
            <FileVideo className="size-5 text-accent" />
            <h2 id="add-angle-title" className="text-lg font-extrabold tracking-tight">
              Adaugă un unghi
            </h2>
          </div>
          <button
            type="button"
            data-testid="add-angle-close"
            onClick={onClose}
            aria-label="Închide"
            className="rounded p-1.5 text-ink-soft hover:bg-panel-2 hover:text-ink"
          >
            <X className="size-5" />
          </button>
        </div>

        <div className="flex flex-1 flex-col gap-5 overflow-y-auto p-5">
          <form onSubmit={(e) => void handleSubmit(e)} className="flex flex-col gap-4">
            {/* 1. Fișier */}
            <div>
              <label htmlFor="add-angle-file" className="block text-sm font-semibold text-ink">
                1. Alege filmarea
              </label>
              <div className="mt-1.5 flex flex-wrap items-center gap-3 rounded-lg border border-dashed border-rule bg-bg p-3">
                <input
                  id="add-angle-file"
                  data-testid="add-angle-file"
                  type="file"
                  accept="video/*"
                  onChange={(e) => handleFileChange(e.target.files?.[0] ?? null)}
                  className="block min-w-0 flex-1 text-sm text-ink-soft file:mr-3 file:rounded file:border-0 file:bg-panel-2 file:px-3 file:py-1.5 file:text-sm file:font-semibold file:text-ink hover:file:text-accent"
                />
                {file && (
                  <span data-testid="add-angle-file-meta" className="tabular text-sm font-semibold text-ink">
                    {formatBytes(file.size)}
                  </span>
                )}
              </div>
              <p className="mt-1 text-[13px] text-ink-muted">
                Filmarea trebuie să aibă sunet din sală pentru a fi aliniată pe ceasul serii.
              </p>
            </div>

            {/* 2. Nume și unghi */}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="add-angle-name" className="block text-sm font-semibold text-ink">
                  Nume afișat
                </label>
                <input
                  id="add-angle-name"
                  data-testid="add-angle-name"
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Ex. Balconul din stânga"
                  className="mt-1 w-full rounded border border-rule bg-bg px-3 py-2 text-sm text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none"
                />
              </div>

              <div>
                <label htmlFor="add-angle-select" className="block text-sm font-semibold text-ink">
                  Unghiul camerei
                </label>
                <select
                  id="add-angle-select"
                  data-testid="add-angle-select"
                  value={angle}
                  onChange={(e) => setAngle(e.target.value as Angle)}
                  className="mt-1 w-full rounded border border-rule bg-bg px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
                >
                  {UPLOAD_ANGLE_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {/* 3. Drepturi (obligatoriu de pe calculator) */}
            <fieldset>
              <legend className="text-sm font-semibold text-ink">
                2. Drepturile materialului <span className="text-accent">(obligatoriu)</span>
              </legend>
              <div className="mt-1.5 grid grid-cols-1 gap-2">
                {UPLOAD_RIGHTS_OPTIONS.map((opt) => {
                  const checked = rights === opt.value;
                  return (
                    <label
                      key={opt.value}
                      data-testid={`add-angle-rights-${opt.value}`}
                      className={cn(
                        "flex cursor-pointer items-start gap-2.5 rounded-lg border px-3 py-2.5 text-sm transition-colors",
                        checked
                          ? "border-accent bg-accent/10 text-ink"
                          : "border-rule bg-bg text-ink-soft hover:border-ink-muted",
                      )}
                    >
                      <input
                        type="radio"
                        name="angle-rights"
                        value={opt.value}
                        checked={checked}
                        onChange={() => {
                          setRights(opt.value);
                          setError(null);
                        }}
                        className="mt-1 accent-[var(--color-accent)]"
                      />
                      <span className="flex flex-col">
                        <span className="font-semibold text-ink">{opt.label}</span>
                        <span className="text-[13px] text-ink-muted">{opt.hint}</span>
                      </span>
                    </label>
                  );
                })}
              </div>
            </fieldset>

            {/* Progres trimitere locală înainte de actualizările serverului */}
            {submitting && localProgress && (
              <div data-testid="add-angle-uploading" className="flex flex-col gap-1 rounded border border-rule bg-bg p-3 text-sm">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-ink">Se trimite fișierul…</span>
                  <span className="tabular text-ink-soft">
                    {formatBytes(localProgress.loaded)} din {formatBytes(localProgress.total)}
                  </span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-panel-2">
                  <div
                    className="h-full bg-accent transition-all"
                    style={{
                      width: `${localProgress.total > 0 ? Math.min(100, Math.round((localProgress.loaded / localProgress.total) * 100)) : 0}%`,
                    }}
                  />
                </div>
              </div>
            )}

            {/* Eroare sinceră (fără succes fictiv) */}
            {error && (
              <div
                data-testid="add-angle-error"
                role="alert"
                className="flex items-start gap-2 rounded-lg border border-bad/45 bg-bad/10 px-3.5 py-2.5 text-sm text-bad"
              >
                <XCircle className="mt-0.5 size-4 shrink-0" />
                <span>{error}</span>
              </div>
            )}

            {/* Rezultatul încărcării curente */}
            {activeUpload && (
              <div data-testid="add-angle-active-result">
                <UploadCard upload={activeUpload} sources={sources} />
              </div>
            )}

            <div className="flex items-center justify-end gap-2 border-t border-rule pt-3">
              <button
                type="button"
                onClick={onClose}
                className="rounded border border-rule bg-panel-2 px-3.5 py-2 text-sm font-semibold text-ink-soft hover:text-ink"
              >
                Închide
              </button>
              <button
                type="submit"
                data-testid="add-angle-submit"
                disabled={!canSubmit}
                className="flex items-center gap-1.5 rounded bg-accent px-4 py-2 text-sm font-extrabold text-accent-ink hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-45"
              >
                {submitting ? <Loader2 className="size-4 animate-spin" /> : <UploadIcon className="size-4" />}
                <span>{submitting ? "Se trimite…" : "Trimite și aliniază"}</span>
              </button>
            </div>
          </form>

          {/* Încărcările serii (inclusiv de pe telefon și exemplele) */}
          {uploads.length > 0 && (
            <section data-testid="add-angle-history" className="flex flex-col gap-2.5 border-t border-rule pt-4">
              <h3 className="text-sm font-bold text-ink">
                Încărcările serii <span className="tabular font-normal text-ink-muted">({uploads.length})</span>
              </h3>
              <div className="flex flex-col gap-2.5">
                {uploads
                  .filter((u) => u.id !== activeUploadId)
                  .map((u) => (
                    <UploadCard key={u.id} upload={u} sources={sources} />
                  ))}
              </div>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
