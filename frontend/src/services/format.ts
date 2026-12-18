// Formatting helpers. All times are displayed in Asia/Riyadh local time.

export const TIME_ZONE = "Asia/Riyadh";

const cache = new Map<string, Intl.DateTimeFormat>();
function fmt(locale: string, opts: Intl.DateTimeFormatOptions): Intl.DateTimeFormat {
  const key = locale + JSON.stringify(opts);
  let f = cache.get(key);
  if (!f) {
    f = new Intl.DateTimeFormat(locale, { timeZone: TIME_ZONE, ...opts });
    cache.set(key, f);
  }
  return f;
}

const loc = (lang: string) => (lang === "ar" ? "ar-SA-u-nu-latn" : "en-GB");

export function formatTime(ts: number | null | undefined, lang = "en", seconds = true): string {
  if (!ts) return "-";
  return fmt(loc(lang), { hour: "2-digit", minute: "2-digit", second: seconds ? "2-digit" : undefined, hour12: false }).format(ts * 1000);
}

export function formatDateTime(ts: number | null | undefined, lang = "en"): string {
  if (!ts) return "-";
  return fmt(loc(lang), { year: "numeric", month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).format(
    ts * 1000,
  );
}

export function formatDate(ts: number | null | undefined, lang = "en"): string {
  if (!ts) return "-";
  return fmt(loc(lang), { weekday: "short", year: "numeric", month: "short", day: "2-digit" }).format(ts * 1000);
}

export function formatAgo(seconds: number | null | undefined, lang = "en"): string {
  if (seconds === null || seconds === undefined) return "-";
  const s = Math.max(0, Math.round(seconds));
  if (lang === "ar") {
    if (s < 60) return `قبل ${s} ث`;
    if (s < 3600) return `قبل ${Math.floor(s / 60)} د`;
    return `قبل ${Math.floor(s / 3600)} س`;
  }
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ${s % 60}s ago`;
  return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m ago`;
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "-";
  const s = Math.floor(seconds);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  return h ? `${h}h ${m}m` : m ? `${m}m ${sec}s` : `${sec}s`;
}

export function dbm(v: number | null | undefined, digits = 0): string {
  // LRI/PDI isolate keeps "-65 dBm" in reading order inside right-to-left (Arabic) text.
  return v === null || v === undefined ? "-" : `\u2066${v.toFixed(digits)} dBm\u2069`;
}

export function meters(v: number | null | undefined, digits = 2): string {
  return v === null || v === undefined ? "-" : `${v.toFixed(digits)} m`;
}

/** Map RSSI to a 0..1 strength (for line thickness/opacity). */
export function rssiStrength(rssi: number | null | undefined): number {
  if (rssi === null || rssi === undefined) return 0;
  return Math.min(1, Math.max(0, (rssi + 100) / 65));
}

export function rssiColor(rssi: number | null | undefined): string {
  const s = rssiStrength(rssi);
  if (s > 0.62) return "var(--brand)";
  if (s > 0.38) return "var(--gold)";
  return "var(--danger)";
}

export function stationLetter(id: string): string {
  const m = id.match(/_([A-Za-z0-9]+)$/);
  return m ? m[1] : id.slice(-1);
}

export function downloadUrl(url: string) {
  const a = document.createElement("a");
  a.href = url;
  a.download = "";
  document.body.appendChild(a);
  a.click();
  a.remove();
}
