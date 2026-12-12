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
