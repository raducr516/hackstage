import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { Link } from "react-router-dom";
import { Check, Copy, ExternalLink, Lock, RefreshCw, Smartphone, X } from "lucide-react";
import { generateQr, qrSvgPath } from "@/lib/qr";
import {
  buildPhoneUrl,
  generatePhoneCode,
  getOrCreatePhoneCode,
  getSavedPhoneOrigin,
  isLocalHostname,
  isPhoneCodeFixedByEnv,
  normalizePhoneCode,
  parsePhoneOrigin,
  savePhoneCode,
  savePhoneOrigin,
  subscribePhoneCode,
  subscribePhoneOrigin,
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
  const envFixed = isPhoneCodeFixedByEnv();

  const savedCode = useSyncExternalStore(subscribePhoneCode, getOrCreatePhoneCode);
  const savedOriginRaw = useSyncExternalStore(subscribePhoneOrigin, getSavedPhoneOrigin);
  const savedManualOrigin = savedOriginRaw && !isLocalHostname(parsePhoneOrigin(savedOriginRaw)?.hostname ?? "")
    ? savedOriginRaw
    : "";

  const [codeDraft, setCodeDraft] = useState<string | null>(null);
  const [originDraft, setOriginDraft] = useState<string | null>(null);
  const code = codeDraft ?? savedCode;
  const originInput = originDraft ?? savedManualOrigin;

  const [lanOrigin, setLanOrigin] = useState("");
  useEffect(() => {
    setLanOrigin("");
    if (!open || originInput || !code || !import.meta.env.DEV || !isLocalHostname(window.location.hostname)) return;
    const controller = new AbortController();
    fetch("/__phone", {
      method: "POST",
      headers: { "X-Phone-Code": code },
      signal: controller.signal,
    }).then(async response => {
      if (response.ok) {
        const origin = await response.text();
        if (!controller.signal.aborted) setLanOrigin(origin);
      }
    }).catch(() => { /* Adresa manuală rămâne disponibilă. */ });
    return () => controller.abort();
  }, [open, originInput, code]);

  const [copyState, setCopyState] = useState<"idle" | "copied" | "error">("idle");
  const urlBoxRef = useRef<HTMLDivElement | null>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!open) {
      setCodeDraft(null);
      setOriginDraft(null);
      setCopyState("idle");
      return;
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onCloseRef.current();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  const effectiveOrigin = originInput.trim() || lanOrigin || currentOrigin;
  const parsedOrigin = useMemo(() => parsePhoneOrigin(effectiveOrigin), [effectiveOrigin]);
  const effectiveIsLocal = parsedOrigin ? isLocalHostname(parsedOrigin.hostname) : false;

  const urlResult = useMemo(() => {
    const normCode = normalizePhoneCode(code);
    if (!normCode) {
      return { ok: false as const, error: "Codul scurt nu poate fi gol." };
    }
    if (effectiveIsLocal) {
      return { ok: false as const, error: "Conectează laptopul la Wi-Fi sau introdu adresa de hotspot." };
    }
    if (!parsedOrigin) {
      return {
        ok: false as const,
        error: "Adresa de hotspot nu este validă (folosește ex. http://172.20.10.2:5173).",
      };
    }
    try {
      const url = buildPhoneUrl({ origin: parsedOrigin.origin, code: normCode, clipId });
      return { ok: true as const, url };
    } catch (err) {
      return {
        ok: false as const,
        error: err instanceof Error ? err.message : "Adresa nu este validă.",
      };
    }
  }, [parsedOrigin, effectiveIsLocal, code, clipId]);

  const qrRender = useMemo(() => {
    if (!urlResult.ok) {
      return { ok: false as const, error: urlResult.error };
    }
    try {
      const matrix = generateQr(urlResult.url);
      return { ok: true as const, matrix, svg: qrSvgPath(matrix, 4) };
    } catch (err) {
      return { ok: false as const, error: err instanceof Error ? err.message : "Nu pot genera codul QR." };
    }
  }, [urlResult]);

  if (!open) return null;

  const handleOriginChange = (val: string) => {
    setOriginDraft(val);
    savePhoneOrigin(val);
    if (copyState !== "idle") setCopyState("idle");
  };

  const handleCodeChange = (val: string) => {
    if (envFixed) return;
    const norm = normalizePhoneCode(val);
    setCodeDraft(norm);
    if (norm) savePhoneCode(norm);
    if (copyState !== "idle") setCopyState("idle");
  };

  const handleCodeBlur = () => {
    if (envFixed) return;
    if (!normalizePhoneCode(code)) {
      setCodeDraft(null);
    }
  };

  const handleRegenerateCode = () => {
    if (envFixed) return;
    const fresh = generatePhoneCode(6);
    setCodeDraft(fresh);
    savePhoneCode(fresh);
    if (copyState !== "idle") setCopyState("idle");
  };

  const handleCopy = async () => {
    if (!urlResult.ok) return;
    try {
      if (!navigator.clipboard?.writeText) {
        throw new Error("Clipboard indisponibil.");
      }
      await navigator.clipboard.writeText(urlResult.url);
      setCopyState("copied");
      window.setTimeout(() => setCopyState((cur) => (cur === "copied" ? "idle" : cur)), 1800);
    } catch {
      setCopyState("error");
      const el = urlBoxRef.current;
      if (el && typeof window !== "undefined") {
        const range = document.createRange();
        range.selectNodeContents(el);
        const sel = window.getSelection();
        sel?.removeAllRanges();
        sel?.addRange(range);
      }
    }
  };

  const effectiveCodeForRoute = normalizePhoneCode(code) || getOrCreatePhoneCode();
  const localRoute = buildPhoneUrl({ code: effectiveCodeForRoute, clipId });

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
        className="w-full max-w-2xl rounded-lg border border-rule bg-panel p-5 text-ink shadow-2xl"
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

        <div className="mt-4 flex flex-col items-center gap-5 sm:flex-row sm:items-start">
          <div className="flex shrink-0 flex-col items-center gap-2">
            {qrRender.ok && urlResult.ok ? (
              <div className="rounded-md bg-white p-3 shadow-inner ring-1 ring-black/15">
                <svg
                  data-testid="phone-qr-svg"
                  data-qr-version={qrRender.matrix.version}
                  data-qr-size={qrRender.matrix.size}
                  data-qr-mask={qrRender.matrix.mask}
                  viewBox={qrRender.svg.viewBox}
                  shapeRendering="crispEdges"
                  role="img"
                  aria-label={`Cod QR pentru ${urlResult.url}`}
                  className="block size-[280px] sm:size-[300px] 2xl:size-[340px]"
                >
                  <rect width="100%" height="100%" fill="#ffffff" />
                  <path d={qrRender.svg.path} fill="#000000" />
                </svg>
              </div>
            ) : (
              <div
                data-testid="phone-qr-error"
                className="flex size-[280px] items-center justify-center rounded-md border border-bad/40 bg-bad/10 p-4 text-center text-sm text-bad sm:size-[300px] 2xl:size-[340px]"
              >
                {qrRender.error}
              </div>
            )}
            <span className="text-[13px] text-ink-muted">Scanează cu camera telefonului</span>
          </div>

          <div className="flex min-w-0 flex-1 flex-col gap-3.5">
            <div>
              <label htmlFor="phone-origin-input" className="block text-[13px] font-semibold text-ink-soft">
                Adresa de hotspot / tunel securizat
              </label>
              <input
                id="phone-origin-input"
                data-testid="phone-origin-input"
                type="text"
                value={originInput || lanOrigin}
                onChange={(e) => handleOriginChange(e.target.value)}
                placeholder="http://172.20.10.2:5173"
                className="mt-1 w-full rounded border border-rule bg-bg px-3 py-2 text-sm text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none"
              />
              {!parsedOrigin && (
                <p data-testid="phone-origin-error" className="mt-1 text-[13px] leading-snug text-bad">
                  Adresa nu este validă (folosește ex. http://172.20.10.2:5173).
                </p>
              )}
              {parsedOrigin && (effectiveIsLocal || lanOrigin) && (
                <p data-testid="phone-hotspot-hint" className="mt-1 text-[13px] leading-snug text-warn">
                  Conectează telefonul și laptopul la aceeași rețea Wi-Fi sau la același hotspot privat.
                </p>
              )}
            </div>

            <div>
              <div className="flex items-center justify-between gap-2">
                <label htmlFor="phone-code-input" className="block text-[13px] font-semibold text-ink-soft">
                  Cod scurt în adresă
                </label>
                {envFixed && (
                  <span
                    data-testid="phone-code-env-badge"
                    className="inline-flex items-center gap-1 rounded bg-panel-2 px-2 py-0.5 text-[13px] font-semibold text-ink-soft ring-1 ring-inset ring-rule"
                  >
                    <Lock className="size-3" />
                    Cod fixat din mediu
                  </span>
                )}
              </div>
              <div className="mt-1 flex items-center gap-2">
                <input
                  id="phone-code-input"
                  data-testid="phone-code-input"
                  type="text"
                  value={code}
                  disabled={envFixed}
                  readOnly={envFixed}
                  onChange={(e) => handleCodeChange(e.target.value)}
                  onBlur={handleCodeBlur}
                  maxLength={12}
                  className="tabular w-full rounded border border-rule bg-bg px-3 py-1.5 font-mono text-lg font-bold tracking-widest text-ink uppercase focus:border-accent focus:outline-none disabled:cursor-not-allowed disabled:opacity-75 sm:text-xl"
                />
                <button
                  type="button"
                  data-testid="phone-code-regen"
                  disabled={envFixed}
                  onClick={handleRegenerateCode}
                  title={envFixed ? "Cod fixat din mediu" : "Generează alt cod scurt"}
                  className="flex shrink-0 items-center gap-1 rounded border border-rule bg-panel-2 px-3 py-2 text-sm font-semibold text-ink-soft hover:text-ink disabled:cursor-not-allowed disabled:opacity-40"
                >
                  <RefreshCw className="size-4" />
                  Nou
                </button>
              </div>
            </div>

            <div>
              <div className="text-[13px] font-semibold text-ink-soft">Adresa completă</div>
              <div
                ref={urlBoxRef}
                data-testid="phone-full-url"
                className="mt-1 select-all break-all rounded border border-rule bg-bg px-3 py-2 font-mono text-[13px] text-ink-soft"
              >
                {urlResult.ok ? urlResult.url : "—"}
              </div>
              {copyState === "error" && (
                <p data-testid="phone-copy-error" className="mt-1 text-[13px] leading-snug text-warn">
                  Nu am putut copia automat. Adresa a fost selectată — copiază manual.
                </p>
              )}
            </div>
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-rule pt-3">
          <button
            type="button"
            data-testid="phone-copy-url"
            disabled={!urlResult.ok}
            onClick={handleCopy}
            className="flex items-center gap-1.5 rounded border border-rule bg-panel-2 px-3 py-2 text-sm font-semibold text-ink hover:border-accent/60 hover:text-accent disabled:cursor-not-allowed disabled:opacity-40"
          >
            {copyState === "copied" ? <Check className="size-4 text-ok" /> : <Copy className="size-4" />}
            {copyState === "copied" ? "Adresă copiată" : "Copiază adresa"}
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
