// Interfața e în română: virgulă zecimală, ore ca 21:39:52.

/** Secunde → „1:02:05” sau „02:05” (durate pe ceasul serii). */
export function duration(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  const mm = String(m).padStart(2, "0");
  const ss = String(sec).padStart(2, "0");
  return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

/** Secunde → „00:04,2” (timp în clip cu zecime și virgulă românească). */
export function timecode(seconds: number): string {
  const clamped = Math.max(0, Number.isFinite(seconds) ? seconds : 0);
  const tenths = Math.round(clamped * 10);
  const totalSec = Math.floor(tenths / 10);
  const d = tenths % 10;
  const m = Math.floor(totalSec / 60);
  const s = totalSec % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")},${d}`;
}

/** Ora de perete „21:39:52” din ISO-8601, sau din startul serii plus secunde. */
export function wallClock(iso: string, plusSeconds = 0): string {
  const d = new Date(new Date(iso).getTime() + plusSeconds * 1000);
  return d.toLocaleTimeString("ro-RO", { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
}

/** Număr cu virgulă zecimală. */
export function num(x: number, digits = 1): string {
  return x.toLocaleString("ro-RO", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function usd(x: number): string {
  return `${num(x, 2)} $`;
}

/** Timpul scurs de la detectarea unei faze (secunde), fără valori absurde pe modul exemplu. */
export function momentElapsedSeconds(
  createdAt: string,
  peakT: number,
  clock: { mode: "example" | "live"; now_t: number; started_at: string },
  realNowMs = Date.now(),
): number {
  const createdMs = Date.parse(createdAt);
  const startedMs = Date.parse(clock.started_at);
  const eveningNowMs = Number.isFinite(startedMs) ? startedMs + clock.now_t * 1000 : Number.NaN;

  if (clock.mode === "live" && Number.isFinite(createdMs)) {
    const realDiff = (realNowMs - createdMs) / 1000;
    if (realDiff >= -5 && realDiff < 86400) return Math.max(0, realDiff);
  }
  if (Number.isFinite(eveningNowMs) && Number.isFinite(createdMs)) {
    const evDiff = (eveningNowMs - createdMs) / 1000;
    if (evDiff >= -5 && evDiff < 86400) return Math.max(0, evDiff);
  }
  return Math.max(0, clock.now_t - peakT);
}

/** Format scurt al timpului scurs: „acum 12 s”, „acum 1m 24s”, „acum 1h 05m”. */
export function elapsedLabel(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  if (s < 60) return `acum ${s} s`;
  if (s < 3600) {
    const m = Math.floor(s / 60);
    const rem = s % 60;
    return `acum ${m}m ${String(rem).padStart(2, "0")}s`;
  }
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  return `acum ${h}h ${String(m).padStart(2, "0")}m`;
}
