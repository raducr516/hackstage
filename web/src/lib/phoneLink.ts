// Legătura telefonului: cod scurt în adresă (?k=...) și adresă de hotspot/tunel securizat.

const ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"; // fără 0/O/1/I confuze
const ALPHABET_SET = new Set(ALPHABET);
const CODE_STORAGE_KEY = "greffier.phone.code";
const ORIGIN_STORAGE_KEY = "greffier.phone.origin";

let activePhoneKey: string | null = null;
let memoryPhoneCode: string | null = null;
let memoryPhoneOrigin: string | null = null;

/** Normalizează un cod scurt strict după alfabetul declarat (fără 0/O/1/I, maxim 12 caractere). */
export function normalizePhoneCode(raw: string): string {
  const upper = raw.trim().toUpperCase();
  let out = "";
  for (const ch of upper) {
    if (ALPHABET_SET.has(ch)) {
      out += ch;
      if (out.length >= 12) break;
    }
  }
  return out;
}

/** Returnează codul scurt fixat din mediu (`VITE_PHONE_CODE`), sau null dacă nu este definit. */
export function getEnvPhoneCode(): string | null {
  const raw = (import.meta.env.VITE_PHONE_CODE as string | undefined) ?? "";
  const norm = normalizePhoneCode(raw);
  if (norm) return norm;
  if (import.meta.env.DEV && typeof window !== "undefined") {
    const devOverride = (window as unknown as { __greffierEnvPhoneCode?: string }).__greffierEnvPhoneCode;
    if (typeof devOverride === "string") {
      const ov = normalizePhoneCode(devOverride);
      if (ov) return ov;
    }
  }
  return null;
}

export function isPhoneCodeFixedByEnv(): boolean {
  return getEnvPhoneCode() !== null;
}

/** Generează un cod scurt alfanumeric de 6 caractere, fără 0/O/1/I. */
export function generatePhoneCode(len = 6): string {
  const arr = new Uint8Array(len);
  if (typeof crypto !== "undefined" && crypto.getRandomValues) {
    crypto.getRandomValues(arr);
  } else {
    for (let i = 0; i < len; i++) arr[i] = Math.floor(Math.random() * 256);
  }
  let out = "";
  for (let i = 0; i < len; i++) out += ALPHABET[arr[i] % ALPHABET.length];
  return out;
}

/** Returnează codul scurt configurat (din VITE_PHONE_CODE, localStorage sau fallback în memorie), sau null dacă nu e setat. */
export function getConfiguredPhoneCode(): string | null {
  const envCode = getEnvPhoneCode();
  if (envCode) return envCode;
  try {
    const saved = localStorage.getItem(CODE_STORAGE_KEY);
    if (saved) {
      const norm = normalizePhoneCode(saved);
      if (norm) {
        memoryPhoneCode = norm;
        return norm;
      }
    }
  } catch {
    // localStorage indisponibil: folosim fallback-ul stabil din memorie
  }
  return memoryPhoneCode;
}

/** Returnează codul scurt activ pentru QR (îl generează și salvează o dată dacă lipsește). */
export function getOrCreatePhoneCode(): string {
  const existing = getConfiguredPhoneCode();
  if (existing) return existing;
  const fresh = generatePhoneCode(6);
  memoryPhoneCode = fresh;
  try {
    localStorage.setItem(CODE_STORAGE_KEY, fresh);
  } catch {
    // localStorage indisponibil: rămâne stabil în memoryPhoneCode
  }
  return fresh;
}

export function subscribePhoneCode(refresh: () => void) {
  window.addEventListener("greffier-phone-code", refresh);
  window.addEventListener("storage", refresh);
  return () => {
    window.removeEventListener("greffier-phone-code", refresh);
    window.removeEventListener("storage", refresh);
  };
}

export function savePhoneCode(code: string): string {
  const envCode = getEnvPhoneCode();
  if (envCode) return envCode;
  const norm = normalizePhoneCode(code);
  if (!norm) return "";
  memoryPhoneCode = norm;
  try {
    localStorage.setItem(CODE_STORAGE_KEY, norm);
  } catch {
    // localStorage indisponibil: codul rămâne în memorie
  }
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event("greffier-phone-code"));
  }
  return norm;
}

/** Reține în memorie codul scurt validat pentru cererile /ws, /api/* și /media/*. */
export function setActivePhoneKey(code: string | null): void {
  activePhoneKey = code ? normalizePhoneCode(code) || null : null;
}

/** Returnează codul scurt activ (validat în sesiune sau configurat) pentru antetul X-Greffier-Key / ?k=. */
export function getActivePhoneKey(): string | null {
  return activePhoneKey ?? getConfiguredPhoneCode();
}

export function isLocalHostname(hostname: string): boolean {
  const h = hostname.toLowerCase();
  return /(^|\.)localhost\.?$/.test(h) || h.startsWith("127.") || ["0.0.0.0", "[::1]", "::1", "[::]"].includes(h);
}

export function getSavedPhoneOrigin(): string {
  try {
    const saved = (localStorage.getItem(ORIGIN_STORAGE_KEY) ?? "").trim();
    memoryPhoneOrigin = saved;
    return saved;
  } catch {
    return memoryPhoneOrigin ?? "";
  }
}

export function subscribePhoneOrigin(refresh: () => void) {
  window.addEventListener("greffier-phone-origin", refresh);
  window.addEventListener("storage", refresh);
  return () => {
    window.removeEventListener("greffier-phone-origin", refresh);
    window.removeEventListener("storage", refresh);
  };
}

export function savePhoneOrigin(origin: string): string {
  const trimmed = origin.trim().replace(/\/+$/, "");
  memoryPhoneOrigin = trimmed;
  try {
    if (trimmed) localStorage.setItem(ORIGIN_STORAGE_KEY, trimmed);
    else localStorage.removeItem(ORIGIN_STORAGE_KEY);
  } catch {
    // localStorage indisponibil: adresa manuală rămâne în memorie
  }
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event("greffier-phone-origin"));
  }
  return trimmed;
}

/** Validează și parsează o origine http/https cu `new URL()`. Returnează null pentru origini invalide. */
export function parsePhoneOrigin(raw: string): URL | null {
  const trimmed = raw.trim().replace(/\/+$/, "");
  if (!trimmed) return null;
  if (trimmed.includes("://") && !/^https?:\/\//i.test(trimmed)) return null;
  const candidate = /^https?:\/\//i.test(trimmed) ? trimmed : `http://${trimmed}`;
  try {
    const parsed = new URL(candidate);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
    if (!parsed.hostname || /\s/.test(trimmed)) return null;
    return parsed;
  } catch {
    return null;
  }
}

/** Construiește URL-ul paginii de telefon (relativ `/telefon?k=...&clip=...` fără `origin`, sau complet prin `new URL()`). */
export function buildPhoneUrl(opts: {
  origin?: string | null;
  code?: string | null;
  clipId?: string | null;
} = {}): string {
  const rawCode = opts.code === undefined ? getConfiguredPhoneCode() : opts.code;
  const normCode = rawCode ? normalizePhoneCode(rawCode) : "";

  if (!opts.origin) {
    const params = new URLSearchParams();
    if (normCode) params.set("k", normCode);
    if (opts.clipId) params.set("clip", opts.clipId);
    const qs = params.toString();
    return `/telefon${qs ? `?${qs}` : ""}`;
  }

  const parsedOrigin = parsePhoneOrigin(opts.origin);
  if (!parsedOrigin) {
    throw new Error("Adresa de hotspot nu este validă (ex. http://172.20.10.2:5173).");
  }
  const url = new URL("/telefon", parsedOrigin.origin);
  if (normCode) url.searchParams.set("k", normCode);
  if (opts.clipId) url.searchParams.set("clip", opts.clipId);
  return url.toString();
}
