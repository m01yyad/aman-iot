import { useEffect, useState, type ReactNode } from "react";
import {
  Activity,
  BellRing,
  Camera,
  Cpu,
  FlaskConical,
  History,
  LayoutDashboard,
  Languages,
  MapPin,
  Moon,
  RadioTower,
  Settings,
  ShieldAlert,
  Sun,
  Users,
  Volume2,
  VolumeX,
  type LucideIcon,
} from "lucide-react";
import { useI18n, type TKey } from "../i18n";
import { useLive } from "../hooks/useLive";
import { usePrefs } from "../hooks/usePrefs";
import type { Route } from "../hooks/useData";
import { formatDate, formatTime } from "../services/format";
import { Badge, IconButton, StatusDot, cx, statusTone } from "./ui";
import { api } from "../services/api";
import { useToast } from "./Toast";

const NAV: { section: TKey; items: { id: Route; label: TKey; icon: LucideIcon }[] }[] = [
  {
    section: "nav.section.monitor",
    items: [
      { id: "overview", label: "nav.overview", icon: LayoutDashboard },
      { id: "tracking", label: "nav.tracking", icon: MapPin },
      { id: "camera", label: "nav.camera", icon: Camera },
    ],
  },
  {
    section: "nav.section.manage",
    items: [
      { id: "children", label: "nav.children", icon: Users },
      { id: "reports", label: "nav.reports", icon: ShieldAlert },
      { id: "history", label: "nav.history", icon: History },
    ],
  },
  {
    section: "nav.section.system",
    items: [
      { id: "stations", label: "nav.stations", icon: RadioTower },
      { id: "diagnostics", label: "nav.diagnostics", icon: Cpu },
      { id: "evaluation", label: "nav.evaluation", icon: FlaskConical },
      { id: "settings", label: "nav.settings", icon: Settings },
    ],
  },
];

export function Logo({ compact }: { compact?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <svg width="30" height="30" viewBox="0 0 64 64" aria-hidden="true">
        <rect width="64" height="64" rx="12" fill="#064E3B" />
        <path d="M32 10l6.4 15.6L54 32l-15.6 6.4L32 54l-6.4-15.6L10 32l15.6-6.4z" fill="none" stroke="#C6A75E" strokeWidth="3" />
        <circle cx="32" cy="32" r="6" fill="#10B981" />
      </svg>
      {!compact && (
        <div className="leading-none">
          <div className="flex items-baseline gap-2">
            <span className="font-semibold tracking-[0.14em] text-[14px]">AMAN</span>
            <span className="font-arabic text-[15px] text-gold" style={{ fontFamily: "var(--font-arabic)" }}>
              أمان
            </span>
          </div>
        </div>
      )}
    </div>
  );
}

function Clock() {
  const { lang } = useI18n();
  const [now, setNow] = useState(Date.now() / 1000);
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => window.clearInterval(id);
  }, []);
  return (
    <div className="hidden md:flex flex-col items-end leading-tight">
      <span className="text-[13px] font-medium tabular font-mono">{formatTime(now, lang)}</span>
      <span className="text-[10.5px] text-faint">{formatDate(now, lang)} · Asia/Riyadh</span>
    </div>
  );
}

function ModeSwitch() {
  const { mode } = useLive();
  const { t } = useI18n();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const set = async (m: "hardware" | "simulation") => {
    if (m === mode || busy) return;
    setBusy(true);
    try {
      await api.post("/api/system/mode", { mode: m });
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="inline-flex p-0.5 rounded-[6px] bg-surface-3 border border-line">
      {(["hardware", "simulation"] as const).map((m) => (
        <button
          key={m}
          disabled={busy}
          onClick={() => set(m)}
          className={cx(
            "h-6.5 px-2.5 rounded-[4px] text-[11.5px] font-medium transition",
            mode === m ? (m === "simulation" ? "bg-info text-white" : "bg-surface text-ink shadow-card") : "text-muted hover:text-ink",
          )}
        >
          {m === "hardware" ? t("mode.hardware") : t("mode.simulation.short")}
        </button>
      ))}
    </div>
  );
}

export function Layout({ route, children }: { route: Route; children: ReactNode }) {
  const { t, lang, setLang } = useI18n();
  const { theme, setTheme, muted, setMuted } = usePrefs();
  const { conn, state, mode } = useLive();
  const status = state?.tracking.status;
  const activeReports = state?.active_reports.length ?? 0;

  return (
    <div className="h-full flex">
      {/* Sidebar */}
      <aside className="w-56 shrink-0 border-e border-line bg-surface hidden lg:flex flex-col">
        <div className="h-14 flex items-center px-4 border-b border-line">
          <Logo />
        </div>
        <nav className="flex-1 overflow-auto px-2.5 py-3 flex flex-col gap-4">
          {NAV.map((sec) => (
            <div key={sec.section}>
              <div className="px-2 mb-1 text-[10.5px] font-semibold uppercase tracking-[0.08em] text-faint">{t(sec.section)}</div>
              {sec.items.map((it) => {
                const active = route === it.id;
                return (
                  <a
                    key={it.id}
                    href={`#/${it.id}`}
                    className={cx(
                      "flex items-center gap-2.5 h-8.5 px-2.5 rounded-[5px] text-[13px] transition relative",
                      active ? "bg-brand-soft text-ink font-medium" : "text-muted hover:text-ink hover:bg-surface-3",
                    )}
                  >
                    {active && <span className="absolute start-0 top-2 bottom-2 w-0.5 rounded bg-brand" />}
                    <it.icon size={16} strokeWidth={1.8} className={active ? "text-brand" : ""} />
                    <span className="truncate">{t(it.label)}</span>
                    {it.id === "reports" && activeReports > 0 && (
                      <span className="ms-auto text-[10.5px] font-semibold bg-danger text-white rounded px-1.5 tabular">{activeReports}</span>
                    )}
                  </a>
                );
              })}
            </div>
          ))}
        </nav>
        <div className="p-3 border-t border-line text-[11px] text-faint leading-snug">
          {t("app.tagline")}
          <div className="mt-0.5">UPM · CS487 IoT · Academic prototype</div>
        </div>
      </aside>

      <div className="flex-1 min-w-0 flex flex-col">
        {/* Header */}
        <header className="h-14 shrink-0 border-b border-line bg-surface flex items-center gap-3 px-4">
          <div className="lg:hidden">
            <Logo compact />
          </div>
          <div className="flex items-center gap-2 min-w-0">
            <Badge tone={conn === "open" ? "ok" : conn === "connecting" ? "warn" : "danger"} dot>
              {conn === "open" ? t("conn.live") : conn === "connecting" ? t("conn.connecting") : t("conn.offline")}
            </Badge>
            {status && (
              <Badge tone={statusTone(status)} className="hidden sm:inline-flex">
                <Activity size={12} />
                {t(`status.${status}` as never)}
              </Badge>
            )}
            {state && (
              <span className="hidden xl:inline text-[11.5px] text-faint tabular">
                {t("header.receivers", { n: state.tracking.operational_receivers, total: state.tracking.total_receivers })}
              </span>
            )}
            {activeReports > 0 && (
              <a href="#/reports">
                <Badge tone="danger" className="hidden md:inline-flex">
                  <BellRing size={12} /> {t(activeReports === 1 ? "header.activeReport" : "header.activeReports", { n: activeReports })}
                </Badge>
              </a>
            )}
          </div>
          <div className="flex-1" />
          <ModeSwitch />
          <Clock />
          <div className="flex items-center gap-0.5">
            <IconButton label={muted ? t("header.unmute") : t("header.mute")} icon={muted ? VolumeX : Volume2} onClick={() => setMuted(!muted)} active={muted} />
            <IconButton label={t("header.theme")} icon={theme === "dark" ? Sun : Moon} onClick={() => setTheme(theme === "dark" ? "light" : "dark")} />
            <button
              onClick={() => setLang(lang === "en" ? "ar" : "en")}
              className="h-8 px-2 inline-flex items-center gap-1.5 rounded-[5px] text-[12.5px] text-muted hover:text-ink hover:bg-surface-3"
              title="Language"
            >
              <Languages size={15} />
              <span style={{ fontFamily: lang === "en" ? "var(--font-arabic)" : undefined }}>{t("header.lang")}</span>
            </button>
          </div>
        </header>

        {mode === "simulation" && (
          <div className="shrink-0 bg-info text-white text-[12px] font-semibold tracking-wide flex items-center justify-center gap-2 h-7">
            <span className="size-1.5 rounded-full bg-white blink" />
            {t("mode.simulation")} · <span className="font-normal opacity-90">{t("mode.simulation.note")}</span>
          </div>
        )}

        {/* Mobile nav */}
        <nav className="lg:hidden flex gap-1 overflow-x-auto border-b border-line bg-surface px-2 py-1.5 shrink-0">
          {NAV.flatMap((s) => s.items).map((it) => (
            <a
              key={it.id}
              href={`#/${it.id}`}
              className={cx("flex items-center gap-1.5 h-7 px-2.5 rounded text-[12px] whitespace-nowrap", route === it.id ? "bg-brand-soft text-ink" : "text-muted")}
            >
              <it.icon size={14} />
              {t(it.label)}
            </a>
          ))}
        </nav>

        <main className="flex-1 min-h-0 overflow-auto">{children}</main>
      </div>
    </div>
  );
}

export function ConnectionLost() {
  const { conn } = useLive();
  const { t } = useI18n();
  if (conn !== "closed") return null;
  return (
    <div className="fixed bottom-4 start-1/2 -translate-x-1/2 z-50 bg-danger text-white rounded-md shadow-xl px-4 py-2 text-[12.5px] flex items-center gap-2">
      <StatusDot tone="neutral" pulse />
      {t("conn.offline")}: reconnecting automatically…
    </div>
  );
}
