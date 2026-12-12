import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Check, Copy, ExternalLink, RefreshCw, Smartphone, X } from "lucide-react";
import { generateQr, qrSvgPath } from "@/lib/qr";
import {
  buildPhoneUrl,
  generatePhoneCode,
  getOrCreatePhoneCode,
  getSavedPhoneOrigin,
  isLocalHostname,
  normalizePhoneCode,
  savePhoneCode,
  savePhoneOrigin,
} from "@/lib/phoneLink";

export function PhoneQrDialog({
  open,
  onClose,
  clipId,
}: {
  open: boolean;
  onClose: () => void;
  clipId?: string | null;
}) {
  const currentOrigin = typeof window !== "undefined" ? window.location.origin : "http://127.0.0.1:5173";
  const onLocalhost = typeof window !== "undefined" ? isLocalHostname(window.location.hostname) : true;

  const [code, setCode] = useState<string>(() => getOrCreatePhoneCode());
  const [originInput, setOriginInput] = useState<string>(() => {
    const saved = getSavedPhoneOrigin();
    return saved || currentOrigin;
  });
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  const effectiveOrigin = originInput.trim() || currentOrigin;
  const fullUrl = useMemo(
    () => buildPhoneUrl({ origin: effectiveOrigin, code, clipId }),
    [effectiveOrigin, code, clipId],
  );

  const qrRender = useMemo(() => {
    try {
      const matrix = generateQr(fullUrl);
      return { ok: true as const, matrix, svg: qrSvgPath(matrix, 4) };
    } catch (err) {
      return { ok: false as const, error: err instanceof Error ? err.message : "Nu pot genera codul QR." };
    }
  }, [fullUrl]);

  if (!open) return null;

  const handleOriginChange = (val: string) => {
    setOriginInput(val);
    savePhoneOrigin(val);
  };

  const handleCodeChange = (val: string) => {
    const norm = normalizePhoneCode(val);
    setCode(norm);
    if (norm) savePhoneCode(norm);
  };

  const handleRegenerateCode = () => {
    const fresh = generatePhoneCode(6);
    setCode(fresh);
    savePhoneCode(fresh);
  };

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(fullUrl);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // fallback: selectare manuală nu blochează UI
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    }
  };

  const localRoute = `/telefon${code ? `?k=${encodeURIComponent(code)}` : ""}${clipId ? `${code ? "&" : "?"}clip=${encodeURIComponent(clipId)}` : ""}`;

  return (
    <div
      data-testid="phone-qr-backdrop"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-xs"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="phone-qr-title"
        data-testid="phone-qr-dialog"
        className="w-full max-w-lg rounded-lg border border-rule bg-panel p-5 text-ink shadow-2xl"
      >
        <div className="flex items-center justify-between gap-3 border-b border-rule pb-3">
          <div className="flex items-center gap-2">
            <Smartphone className="size-5 text-accent" />
            <h2 id="phone-qr-title" className="text-lg font-extrabold tracking-tight">
              Telefonul producătorului
            </h2>
          </div>
          <button
            type="button"
            data-testid="phone-qr-close"
            onClick={onClose}
            aria-label="Închide"
            className="rounded p-1.5 text-ink-soft hover:bg-panel-2 hover:text-ink"
          >
            <X className="size-5" />
          </button>
        </div>

        <div className="mt-4 flex flex-col items-center gap-4 sm:flex-row sm:items-start">
          <div className="flex shrink-0 flex-col items-center gap-2">
            {qrRender.ok ? (
              <div className="rounded-md bg-white p-2 shadow-inner ring-1 ring-black/15">
                <svg
                  data-testid="phone-qr-svg"
                  data-qr-version={qrRender.matrix.version}
                  data-qr-size={qrRender.matrix.size}
                  data-qr-mask={qrRender.matrix.mask}
                  viewBox={qrRender.svg.viewBox}
                  width={216}
                  height={216}
                  shapeRendering="crispEdges"
                  role="img"
                  aria-label={`Cod QR pentru ${fullUrl}`}
                  className="block size-[216px]"
                >
                  <rect width="100%" height="100%" fill="#ffffff" />
                  <path d={qrRender.svg.path} fill="#000000" />
                </svg>
              </div>
            ) : (
              <div className="flex size-[216px] items-center justify-center rounded-md border border-bad/40 bg-bad/10 p-3 text-center text-sm text-bad">
                {qrRender.error}
              </div>
            )}
            <span className="text-[13px] text-ink-muted">Scanează cu camera telefonului</span>
          </div>

          <div className="flex min-w-0 flex-1 flex-col gap-3">
            <div>
              <label htmlFor="phone-origin-input" className="block text-[13px] font-semibold text-ink-soft">
                Adresa de hotspot / tunel securizat
              </label>
              <input
                id="phone-origin-input"
                data-testid="phone-origin-input"
                type="text"
                value={originInput}
                onChange={(e) => handleOriginChange(e.target.value)}
                placeholder="http://172.20.10.2:5173"
                className="mt-1 w-full rounded border border-rule bg-bg px-2.5 py-1.5 text-sm text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none"
              />
              {onLocalhost && (
                <p data-testid="phone-hotspot-hint" className="mt-1 text-[13px] leading-snug text-warn">
                  Pe hotspotul telefonului, pune IP-ul laptopului (fără rețeaua sălii, art. 5.8).
                </p>
              )}
            </div>

            <div>
              <label htmlFor="phone-code-input" className="block text-[13px] font-semibold text-ink-soft">
                Cod scurt în adresă
              </label>
              <div className="mt-1 flex items-center gap-2">
                <input
                  id="phone-code-input"
                  data-testid="phone-code-input"
                  type="text"
                  value={code}
                  onChange={(e) => handleCodeChange(e.target.value)}
                  maxLength={12}
                  className="tabular w-full rounded border border-rule bg-bg px-2.5 py-1.5 font-mono text-sm font-bold tracking-widest text-ink uppercase focus:border-accent focus:outline-none"
                />
                <button
                  type="button"
                  data-testid="phone-code-regen"
                  onClick={handleRegenerateCode}
                  title="Generează alt cod scurt"
                  className="flex shrink-0 items-center gap-1 rounded border border-rule bg-panel-2 px-2.5 py-1.5 text-[13px] font-semibold text-ink-soft hover:text-ink"
                >
                  <RefreshCw className="size-3.5" />
                  Nou
                </button>
              </div>
            </div>

            <div>
              <div className="text-[13px] font-semibold text-ink-soft">Adresa completă</div>
              <div
                data-testid="phone-full-url"
                className="mt-1 break-all rounded border border-rule bg-bg px-2.5 py-1.5 font-mono text-[13px] text-ink-soft"
              >
                {fullUrl}
              </div>
            </div>
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-rule pt-3">
          <button
            type="button"
            data-testid="phone-copy-url"
            onClick={handleCopy}
            className="flex items-center gap-1.5 rounded border border-rule bg-panel-2 px-3 py-2 text-sm font-semibold text-ink hover:border-accent/60 hover:text-accent"
          >
            {copied ? <Check className="size-4 text-ok" /> : <Copy className="size-4" />}
            {copied ? "Adresă copiată" : "Copiază adresa"}
          </button>

          <Link
            to={localRoute}
            data-testid="phone-open-link"
            onClick={onClose}
            className="flex items-center gap-1.5 rounded border border-accent/50 bg-accent/15 px-3 py-2 text-sm font-semibold text-accent hover:bg-accent/25"
          >
            <ExternalLink className="size-4" />
            Deschide pagina de telefon
          </Link>
        </div>
      </div>
    </div>
  );
}
