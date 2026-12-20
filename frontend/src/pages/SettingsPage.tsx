import { useEffect, useState } from "react";
import { Bell, Bluetooth, Cpu, Database, Palette, RotateCcw, Save, Sigma, Timer } from "lucide-react";
import { useI18n } from "../i18n";
import { useLive } from "../hooks/useLive";
import { usePrefs } from "../hooks/usePrefs";
import { useFetch } from "../hooks/useData";
import { api } from "../services/api";
import type { RuntimeSettings } from "../types";
import { Button, Card, Field, Input, Notice, PageHeader, Segmented, Select, Toggle } from "../components/ui";
import { useToast } from "../components/Toast";

type Num = keyof Pick<
  RuntimeSettings,
  | "ema_alpha"
  | "median_window"
  | "outlier_db"
  | "fresh_timeout_s"
  | "lost_timeout_s"
  | "station_silence_timeout_s"
  | "zone_threshold_db"
  | "zone_hysteresis_db"
  | "zone_confirm_count"
  | "trail_length"
  | "baud_rate"
  | "alert_cooldown_s"
  | "retention_days"
  | "laptop_scan_window_s"
>;

export default function SettingsPage() {
  const { t, lang, setLang } = useI18n();
  const { theme, setTheme, muted, setMuted } = usePrefs();
  const { mode } = useLive();
  const toast = useToast();
  const { data, reload } = useFetch<{ settings: RuntimeSettings; defaults: RuntimeSettings }>("/api/settings");
  const [draft, setDraft] = useState<RuntimeSettings | null>(null);

  useEffect(() => {
    if (data) setDraft(data.settings);
  }, [data]);

  if (!draft || !data) return <div className="p-6 text-muted">{t("common.loading")}</div>;
  const d = data.defaults;
  const dirty = JSON.stringify(draft) !== JSON.stringify(data.settings);

  const num = (k: Num, label: string, hint: string, step = "1", min?: number, max?: number) => (
    <Field label={label} hint={`${hint} · default ${d[k]}`}>
      <Input type="number" step={step} min={min} max={max} value={String(draft[k])} onChange={(e) => setDraft({ ...draft, [k]: e.target.value === "" ? ("" as never) : Number(e.target.value) })} />
    </Field>
  );

  const save = async () => {
    try {
      const { operating_mode, selected_ports, ...rest } = draft;
      void operating_mode;
      void selected_ports;
      await api.put("/api/settings", { ...rest, target_mac: rest.target_mac || null });
      toast.success("Settings saved");
      reload();
    } catch (e) {
      toast.error((e as Error).message);
    }
  };
  const reset = async () => {
    if (!confirm("Reset all settings to defaults? (Selected ports and mode are kept.)")) return;
    await api.post("/api/settings/reset");
    reload();
  };
  const setMode = async (m: "hardware" | "simulation") => {
    try {
      await api.post("/api/system/mode", { mode: m });
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  return (
    <div className="p-4 xl:p-5 max-w-[1300px]">
      <PageHeader
        title={t("settings.title")}
        subtitle="Signal processing and timing parameters apply immediately to live tracking and are stored in the local database."
        actions={
          <>
            <Button icon={RotateCcw} variant="ghost" onClick={reset}>
              {t("common.reset")}
            </Button>
            <Button icon={Save} variant="primary" onClick={save} disabled={!dirty}>
              {t("common.save")}
            </Button>
          </>
        }
      />
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card title="Operating mode" icon={Cpu}>
          <Segmented
            value={mode ?? "hardware"}
            onChange={setMode}
            options={[
              { id: "hardware", label: t("mode.hardware") },
              { id: "simulation", label: t("mode.simulation.short") },
            ]}
          />
          <div className="text-[12px] text-muted mt-3 leading-snug">
            <b className="text-ink">Real Hardware</b> (default) reads the selected COM ports and never generates data. <b className="text-ink">Simulation</b> closes the serial ports and produces clearly-labelled synthetic RSSI for development and demonstration. Data from the two modes is stored separately and never mixed.
          </div>
        </Card>

        <Card title="Signal processing" icon={Sigma}>
          <div className="grid grid-cols-3 gap-3">
            {num("ema_alpha", "EMA alpha (α)", "Higher = faster, noisier", "0.05", 0.05, 1)}
            {num("median_window", "Median window", "1 = off; 3/5 removes spikes", "1", 1, 7)}
            {num("outlier_db", "Outlier gate (dB)", "0 = off", "1", 0, 60)}
          </div>
          <div className="text-[11.5px] text-faint mt-3 font-mono">smoothed = α·RSSI + (1−α)·previous</div>
        </Card>

        <Card title="Freshness & signal loss" icon={Timer}>
          <div className="grid grid-cols-3 gap-3">
            {num("fresh_timeout_s", "Recent within (s)", "Detection counts as fresh", "0.5", 1)}
            {num("lost_timeout_s", "Signal lost after (s)", "If receivers operational", "0.5", 2)}
            {num("station_silence_timeout_s", "Station silent after (s)", "No serial data = not operational", "0.5", 3)}
          </div>
        </Card>

        <Card title="Zone classification" icon={Sigma}>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            {num("zone_threshold_db", "Threshold (dB)", "Stronger by ≥", "0.5", 1)}
            {num("zone_hysteresis_db", "Hysteresis (dB)", "Dead band", "0.5", 0)}
            {num("zone_confirm_count", "Confirmations", "Repeated evidence", "1", 1, 10)}
            {num("trail_length", "Trail points", "Map history", "1", 0, 500)}
          </div>
        </Card>

        <Card title="Serial communication" icon={Cpu}>
          <div className="grid grid-cols-2 gap-3">
            {num("baud_rate", "Baud rate", "Firmware uses 115200")}
            <Field label="Accept only this transmitter MAC" hint="Optional filter, e.g. d4:e9:f4:b4:d8:96">
              <Input value={draft.target_mac ?? ""} onChange={(e) => setDraft({ ...draft, target_mac: e.target.value })} placeholder="(any matching beacon)" />
            </Field>
          </div>
          <div className="flex flex-col gap-2.5 mt-3">
            <Toggle checked={draft.identify_on_connect} onChange={(v) => setDraft({ ...draft, identify_on_connect: v })} label="Restart board on connect to read its boot banner (station identification)" />
            <Toggle checked={draft.auto_connect_saved_ports} onChange={(v) => setDraft({ ...draft, auto_connect_saved_ports: v })} label="Reconnect previously selected ports when AMAN starts" />
          </div>
        </Card>

        <Card title={t("laptop.title")} icon={Bluetooth}>
          <div className="grid grid-cols-2 gap-3">
            {num("laptop_scan_window_s", t("settings.laptopWindow"), "One reading per window, like an ESP32 scan", "0.5", 1, 10)}
            <Field label={t("settings.childBleName")} hint={`Matched by name or service UUID · default ${d.child_ble_name}`}>
              <Input value={draft.child_ble_name} onChange={(e) => setDraft({ ...draft, child_ble_name: e.target.value })} />
            </Field>
          </div>
          <div className="flex flex-col gap-2.5 mt-3">
            <Toggle checked={draft.laptop_scanner_enabled} onChange={(v) => setDraft({ ...draft, laptop_scanner_enabled: v })} label={t("laptop.enable")} />
            <Toggle checked={draft.enable_2d} onChange={(v) => setDraft({ ...draft, enable_2d: v })} label={t("settings.enable2d")} />
          </div>
        </Card>

        <Card title="Alerts & data" icon={Database}>
          <div className="grid grid-cols-2 gap-3">
            {num("alert_cooldown_s", "Alert cooldown (s)", "Min. time between prominent alerts", "10", 0)}
            {num("retention_days", "Data retention (days)", "Older history is deleted", "1", 1)}
          </div>
          <div className="flex flex-col gap-2.5 mt-3">
            <Toggle checked={draft.persist_measurements} onChange={(v) => setDraft({ ...draft, persist_measurements: v })} label="Store raw RSSI measurements (batched writes)" />
            <Toggle checked={!muted} onChange={(v) => setMuted(!v)} label={<span className="inline-flex items-center gap-1.5"><Bell size={13} /> Alert sound (this browser)</span>} />
          </div>
          <Notice tone="neutral" className="mt-3">
            To delete stored history use <a href="#/history" className="text-brand underline">Detection History → Clear history</a>.
          </Notice>
        </Card>

        <Card title="Appearance" icon={Palette}>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Theme">
              <Select value={theme} onChange={(e) => setTheme(e.target.value as "dark" | "light")}>
                <option value="dark">Dark</option>
                <option value="light">Light</option>
              </Select>
            </Field>
            <Field label="Language / اللغة">
              <Select value={lang} onChange={(e) => setLang(e.target.value as "en" | "ar")}>
                <option value="en">English</option>
                <option value="ar">العربية</option>
              </Select>
            </Field>
          </div>
        </Card>
      </div>
    </div>
  );
}
