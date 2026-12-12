// Legătura telefonului: cod scurt în adresă (?k=...) și adresă de hotspot/tunel securizat.

const ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"; // fără 0/O/1/I confuze
const CODE_STORAGE_KEY = "grefier.phone.code";
const ORIGIN_STORAGE_KEY = "grefier.phone.origin";

const ENV_CODE = ((import.meta.env.VITE_PHONE_CODE as string | undefined) ?? "").trim().toUpperCase();

/** Normalizează un cod scurt (doar litere/cifre fără 0/O/1/I, maxim 12 caractere). */
export function normalizePhoneCode(raw: string): string {
  return raw
    .trim()
    .toUpperCase()
    .replace(/[^A-Z0-9]/g, "")
    .slice(0, 12);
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

/** Returnează codul scurt configurat (din VITE_PHONE_CODE sau localStorage), sau null dacă nu e setat. */
export function getConfiguredPhoneCode(): string | null {
  if (ENV_CODE) return normalizePhoneCode(ENV_CODE);
  try {
    const saved = localStorage.getItem(CODE_STORAGE_KEY);
    if (saved) {
      const norm = normalizePhoneCode(saved);
      if (norm) return norm;
    }
  } catch {
    // localStorage indisponibil
  }
  return null;
}

/** Returnează codul scurt activ pentru QR (îl generează și salvează o dată dacă lipsește). */
export function getOrCreatePhoneCode(): string {
  const existing = getConfiguredPhoneCode();
  if (existing) return existing;
  const fresh = generatePhoneCode(6);
  savePhoneCode(fresh);
  return fresh;
}

export function savePhoneCode(code: string): string {
  const norm = normalizePhoneCode(code);
  try {
    if (norm) localStorage.setItem(CODE_STORAGE_KEY, norm);
    else localStorage.removeItem(CODE_STORAGE_KEY);
  } catch {
    // ignoră
  }
  return norm;
}

export function isLocalHostname(hostname: string): boolean {
  const h = hostname.toLowerCase();
  return h === "localhost" || h === "127.0.0.1" || h === "[::1]" || h === "::1";
}

export function getSavedPhoneOrigin(): string {
  try {
    return (localStorage.getItem(ORIGIN_STORAGE_KEY) ?? "").trim();
  } catch {
    return "";
  }
}

export function savePhoneOrigin(origin: string): string {
  const trimmed = origin.trim().replace(/\/+$/, "");
  try {
    if (trimmed) localStorage.setItem(ORIGIN_STORAGE_KEY, trimmed);
    else localStorage.removeItem(ORIGIN_STORAGE_KEY);
  } catch {
    // ignoră
  }
  return trimmed;
}

/** Construiește URL-ul complet al paginii de telefon (<origin>/telefon?k=<cod>[&clip=<id>]). */
export function buildPhoneUrl(opts: {
  origin: string;
  code: string;
  clipId?: string | null;
}): string {
  const rawOrigin = opts.origin.trim().replace(/\/+$/, "");
  const base = /^https?:\/\//i.test(rawOrigin) ? rawOrigin : `http://${rawOrigin || "127.0.0.1:5173"}`;
  const params = new URLSearchParams();
  const normCode = normalizePhoneCode(opts.code);
  if (normCode) params.set("k", normCode);
  if (opts.clipId) params.set("clip", opts.clipId);
  const qs = params.toString();
  return `${base}/telefon${qs ? `?${qs}` : ""}`;
}
