import { useMemo, useState } from "react";
import {
  AlertTriangle, CheckCircle2, Copy, Loader2, ShieldCheck, Upload as UploadIcon, Video, X, XCircle,
} from "lucide-react";
import { RemoveButton } from "@/components/RemoveButton";
import { useGreffier } from "@/store/state";
import { useUpload } from "@/lib/useUpload";
import { UPLOAD_STATUS_LABEL, type Upload } from "@/lib/contract";
import { duration, num, timecode } from "@/lib/format";
import { signedSeconds } from "@/lib/sourceHealth";
import {
  defaultNameFromFile, formatBytes, sourceNameById, UPLOAD_STATUS_TONE, uploadProgressPct,
} from "@/lib/uploads";
import { StatusBadge } from "@/components/StatusBadge";
import { cn } from "@/lib/utils";

/** Sertar „Trimite o filmare” pe pagina de telefon (B11, contract 0.12.0 §10).
 *  Drepturile trimise sunt „al nostru”. */
export function PhoneUploadDrawer({ open, onClose }: { open: boolean; onClose: () => void }) {
  const state = useGreffier((s) => s.state);
  const sources = useMemo(() => state?.sources ?? [], [state?.sources]);
  const uploads = useMemo(() => state?.uploads ?? [], [state?.uploads]);
  const phoneUploads = useMemo(() => uploads.filter((u) => u.origin === "phone"), [uploads]);

  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const { activeId, progress, submitting, error, send, reset } = useUpload("phone");

  if (!open) return null;

  const activeUpload: Upload | null = activeId ? uploads.find((u) => u.id === activeId) ?? null : null;
  const canSend = !!file && !submitting;

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (file) void send(file, name);
  };

  const renderUploadItem = (u: Upload, highlight = false) => {
    const pct = uploadProgressPct(u);
    const sameName = sourceNameById(sources, u.same_as_source_id);
    const addedName = sourceNameById(sources, u.source_id);

    return (
      <div
        key={u.id}
        data-testid={highlight ? "phone-upload-active" : "phone-upload-item"}
        data-upload-id={u.id}
        data-upload-status={u.status}
        className={cn(
          "flex flex-col gap-1.5 rounded-xl border p-3 text-sm",
          u.status === "added"
            ? "border-ok/45 bg-ok/10"
            : u.status === "same_picture"
              ? "border-warn/45 bg-warn/10"
              : u.status === "refused"
                ? "border-bad/45 bg-bad/10"
                : "border-rule bg-bg",
        )}
      >
        <div className="flex items-center gap-2">
          {u.status === "added" && <CheckCircle2 className="size-4 shrink-0 text-ok" />}
          {u.status === "same_picture" && <Copy className="size-4 shrink-0 text-warn" />}
          {u.status === "refused" && <XCircle className="size-4 shrink-0 text-bad" />}
          {(u.status === "uploading" || u.status === "checking" || u.status === "aligning") && (
            <Loader2 className="size-4 shrink-0 animate-spin text-accent" />
          )}
          {u.status === "aligned" && <ShieldCheck className="size-4 shrink-0 text-ok" />}
          <span className="min-w-0 flex-1 truncate font-bold text-ink">{u.name || u.file_name}</span>
          <StatusBadge testId="phone-upload-status" tone={UPLOAD_STATUS_TONE[u.status]}>
            {UPLOAD_STATUS_LABEL[u.status]}
          </StatusBadge>
        </div>

        {u.status === "uploading" && (
          <div className="flex flex-col gap-1">
            <div className="h-2 w-full overflow-hidden rounded-full bg-panel-2">
              <div className="h-full bg-accent transition-all" style={{ width: `${pct ?? 0}%` }} />
            </div>
            <span className="tabular text-[13px] text-ink-soft">
              {formatBytes(u.bytes_received)} din {formatBytes(u.bytes_total)}
              {pct !== null ? ` (${pct}%)` : ""}
            </span>
          </div>
        )}

        {(u.offset_s != null || u.confidence != null) && (
          <div className="tabular flex flex-wrap gap-x-3 gap-y-0.5 text-[13px] text-ink-soft">
            {u.offset_s != null && <span>Decalaj {signedSeconds(u.offset_s)}</span>}
            {u.confidence != null && <span>Încredere {num(u.confidence, 1)}</span>}
            {u.start_t != null && u.end_t != null && (
              <span>{timecode(u.start_t)}–{timecode(u.end_t)}</span>
            )}
            {u.duration_s != null && <span>{duration(u.duration_s)}</span>}
          </div>
        )}

        {u.status === "same_picture" && (
          <p className="flex items-start gap-1.5 text-[13px] text-warn">
            <AlertTriangle className="mt-0.5 size-3.5 shrink-0" />
            <span>
              Dublură cu {sameName ? `„${sameName}”` : "o cameră existentă"}
              {u.similarity != null ? ` (${num(u.similarity, 2)})` : ""}. Nu intră ca o cameră nouă.
            </span>
          </p>
        )}

        {u.status === "added" && (
          <p className="text-[13px] font-medium text-ok">
            Adăugat în seară{addedName ? ` ca „${addedName}”` : ""}.
          </p>
        )}

        {u.status !== "added" && <RemoveButton uploadId={u.id} />}
        {u.message && (
          <p className={cn("text-[13px] leading-snug", u.status === "refused" ? "text-bad" : "text-ink-soft")}>
            {u.message}
          </p>
        )}
      </div>
    );
  };

  return (
    <div
      data-testid="phone-upload-backdrop"
      className="fixed inset-0 z-40 flex items-end justify-center bg-black/75 backdrop-blur-xs"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Trimite o filmare"
        data-testid="phone-upload-drawer"
        className="flex max-h-[85dvh] w-full max-w-[430px] flex-col rounded-t-2xl border-t border-rule bg-panel text-ink shadow-2xl"
      >
        <div className="flex items-center justify-between gap-2 border-b border-rule px-4 py-3">
          <div className="flex items-center gap-2">
            <Video className="size-5 text-accent" />
            <h2 className="text-base font-extrabold">Trimite o filmare</h2>
          </div>
          <button
            type="button"
            data-testid="phone-upload-close"
            onClick={onClose}
            aria-label="Închide"
            className="flex size-11 items-center justify-center rounded-lg text-ink-soft hover:bg-panel-2 hover:text-ink"
          >
            <X className="size-5" />
          </button>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto p-4 pb-[max(1rem,env(safe-area-inset-bottom))]">
          <form onSubmit={handleSubmit} className="space-y-3.5">
            <div>
              <label htmlFor="phone-upload-file" className="block text-sm font-semibold text-ink">
                Alege sau filmează un video
              </label>
              <input
                id="phone-upload-file"
                data-testid="phone-upload-file"
                disabled={submitting}
                type="file"
                accept="video/*"
                onChange={(e) => {
                  const picked = e.target.files?.[0] ?? null;
                  setFile(picked);
                  reset();
                  if (picked && !name.trim()) setName(defaultNameFromFile(picked.name));
                }}
                className="mt-1.5 block w-full rounded-lg border border-dashed border-rule bg-bg p-2.5 text-sm text-ink-soft file:mr-2.5 file:rounded file:border-0 file:bg-panel-2 file:px-3 file:py-1.5 file:text-sm file:font-semibold file:text-ink"
              />
              {file && (
                <p className="tabular mt-1 text-[13px] text-ink-soft">
                  {file.name} · {formatBytes(file.size)}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="phone-upload-name" className="block text-sm font-semibold text-ink">
                Cine filmează / nume unghi
              </label>
              <input
                id="phone-upload-name"
                data-testid="phone-upload-name"
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Ex. Telefonul lui Andrei"
                className="mt-1 min-h-11 w-full rounded-lg border border-rule bg-bg px-3 text-sm text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none"
              />
            </div>

            {submitting && progress && (
              <div data-testid="phone-upload-sending" className="space-y-1 rounded-xl border border-rule bg-bg p-3 text-sm">
                <div className="flex items-center justify-between">
                  <span className="font-semibold">Se trimite…</span>
                  <span className="tabular text-ink-soft">
                    {formatBytes(progress.loaded)} / {formatBytes(progress.total)}
                  </span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-panel-2">
                  <div
                    className="h-full bg-accent transition-all"
                    style={{
                      width: `${progress.total > 0 ? Math.min(100, Math.round((progress.loaded / progress.total) * 100)) : 0}%`,
                    }}
                  />
                </div>
              </div>
            )}

            {error && (
              <div
                data-testid="phone-upload-error"
                role="alert"
                className="flex items-start gap-2 rounded-xl border border-bad/45 bg-bad/10 p-3 text-sm text-bad"
              >
                <XCircle className="mt-0.5 size-4 shrink-0" />
                <span>{error}</span>
              </div>
            )}

            {activeUpload && renderUploadItem(activeUpload, true)}
            {activeId && !activeUpload && <RemoveButton uploadId={activeId} />}

            <button
              type="submit"
              data-testid="phone-upload-submit"
              disabled={!canSend}
              className="flex min-h-12 w-full items-center justify-center gap-2 rounded-xl bg-accent px-4 text-base font-extrabold text-accent-ink hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-45"
            >
              {submitting ? <Loader2 className="size-5 animate-spin" /> : <UploadIcon className="size-5" />}
              <span>{submitting ? "Se trimite filmarea…" : "Trimite filmarea"}</span>
            </button>
          </form>

          {phoneUploads.filter((u) => u.id !== activeId).length > 0 && (
            <div data-testid="phone-upload-list" className="space-y-2 border-t border-rule pt-3">
              <h3 className="text-sm font-bold text-ink">Trimise de pe telefon</h3>
              <div className="space-y-2">
                {phoneUploads
                  .filter((u) => u.id !== activeId)
                  .map((u) => renderUploadItem(u))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
