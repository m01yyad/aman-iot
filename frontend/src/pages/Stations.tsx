import { useEffect, useMemo, useState } from "react";
import {
  Bluetooth,
  Cable,
  CircleCheck,
  Info,
  Play,
  Plug,
  PowerOff,
  RadioTower,
  RefreshCw,
  RotateCcw,
  Ruler,
  Save,
  Square,
  TriangleAlert,
  Usb,
  Wrench,
} from "lucide-react";
import { useI18n } from "../i18n";
import { useLive } from "../hooks/useLive";
import { useFetch } from "../hooks/useData";
import { api } from "../services/api";
import { dbm, formatDateTime, formatDuration } from "../services/format";
import type { CalibrationStatus, PortInfo, RuntimeSettings, Station } from "../types";
import { Badge, Button, Card, Empty, Field, Input, KV, Notice, PageHeader, Select, StatusDot, Tabs, Toggle, cx, type Tone } from "../components/ui";
import { useToast } from "../components/Toast";
import { stationColor } from "../components/map/LiveMap";

type Tab = "ports" | "config" | "calibration";

export default function Stations() {
  const { t } = useI18n();
  const [tab, setTab] = useState<Tab>(() => (location.hash.includes("calibration") ? "calibration" : "ports"));
  return (
    <div className="p-4 xl:p-5 max-w-[1400px]">
      <PageHeader title={t("stations.title")} subtitle={t("stations.portsHint")} />
      <Tabs
        value={tab}
        onChange={setTab}
        tabs={[
          { id: "ports", label: t("stations.ports") },
          { id: "config", label: t("stations.config") },
          { id: "calibration", label: t("stations.calibration") },
        ]}
      />
      <div className="mt-4">
        {tab === "ports" && <PortsPanel />}
        {tab === "config" && <StationConfig />}
        {tab === "calibration" && <CalibrationWizard />}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------- ports
interface PortsResponse {
  mode: string;
  available: PortInfo[];
  selected: { port: string; expected_station: string | null }[];
  baud_rate: number;
  error: string | null;
  troubleshooting: { issue: string; fix: string }[];
}

function workerTone(p: PortInfo): Tone {
  const w = p.worker;
  if (!w) return "neutral";
  if (w.conflict) return "danger";
  if (w.state === "connected") return w.hints.some((h) => h.level !== "info") ? "warn" : "ok";
  if (w.state === "retrying") return "danger";
  return "warn";
}

function PortsPanel() {
  const { t } = useI18n();
  const toast = useToast();
  const { mode, state } = useLive();
  const { data, reload, loading } = useFetch<PortsResponse>("/api/ports", 2000);
  const [selection, setSelection] = useState<Record<string, string | null> | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (data && selection === null) {
      setSelection(Object.fromEntries(data.selected.map((s) => [s.port, s.expected_station])));
    }
  }, [data, selection]);

  const stationIds = (state?.tracking.stations ?? []).map((s) => s.station_id);
  const sel = selection ?? {};
  const dirty = useMemo(() => {
    if (!data || !selection) return false;
    const a = JSON.stringify(Object.entries(selection).sort());
    const b = JSON.stringify(data.selected.map((s) => [s.port, s.expected_station]).sort());
    return a !== b;
  }, [data, selection]);

  const apply = async (next: Record<string, string | null>) => {
    setBusy(true);
    try {
      const r = await api.post<{ note: string | null }>("/api/ports/select", {
        ports: Object.entries(next).map(([port, expected_station]) => ({ port, expected_station })),
      });
      toast.success(r.note ?? (Object.keys(next).length ? `Connecting to ${Object.keys(next).join(", ")}` : "All ports closed"));
      reload();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const action = async (port: string, what: "reset" | "reconnect") => {
    try {
      const r = await api.post<{ note?: string }>(`/api/ports/${encodeURIComponent(port)}/${what}`);
      toast.info(r.note ?? `${what} requested for ${port}`);
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  return (
    <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_360px] gap-4">
      <Card
        title={t("stations.ports")}
        icon={Usb}
        subtitle={data ? `${data.baud_rate} baud` : undefined}
        actions={
          <>
            <Button size="sm" variant="ghost" icon={RefreshCw} onClick={reload} disabled={loading}>
              {t("stations.refresh")}
            </Button>
            <Button size="sm" variant="secondary" icon={PowerOff} disabled={busy || !data?.selected.length} onClick={() => { setSelection({}); apply({}); }}>
              {t("stations.disconnectAll")}
            </Button>
            <Button size="sm" variant="primary" icon={Plug} disabled={busy || !dirty} onClick={() => apply(sel)}>
              {t("stations.connect")}
            </Button>
          </>
        }
        bodyClass="p-0"
      >
        {mode === "simulation" && (
          <Notice tone="info" icon={Info} className="m-4 mb-0">
            {t("stations.simNote")}
          </Notice>
        )}
        {data?.error && (
          <Notice tone="danger" icon={TriangleAlert} className="m-4 mb-0">
            {data.error}
          </Notice>
        )}
        {!data ? (
          <div className="p-6 text-muted">{t("common.loading")}</div>
        ) : data.available.length === 0 ? (
          <Empty icon={Cable} title={t("stations.noPorts")} />
        ) : (
          <ul className="divide-y divide-line/70">
            {data.available.map((p) => {
              const checked = p.device in sel;
              const w = p.worker;
              const tone = workerTone(p);
              return (
                <li key={p.device} className={cx("px-4 py-3.5", checked && "bg-surface-2/60")}>
                  <div className="flex flex-wrap items-center gap-3">
                    <label className="flex items-center gap-2.5 cursor-pointer min-w-0">
                      <input
                        type="checkbox"
                        className="size-4 accent-[var(--brand)]"
                        checked={checked}
                        onChange={(e) =>
                          setSelection((prev) => {
                            const next = { ...(prev ?? {}) };
                            if (e.target.checked) next[p.device] = null;
                            else delete next[p.device];
                            return next;
                          })
                        }
                      />
                      <span className="font-mono font-semibold text-[13.5px]">{p.device}</span>
                    </label>
                    <span className="text-[12px] text-muted truncate min-w-0 flex-1">{p.description}</span>
                    {p.likely_esp32 && <Badge tone="gold">{p.usb_chip?.split(" (")[0] ?? "USB-UART"}</Badge>}
                    {p.missing && <Badge tone="danger">Not present</Badge>}
                    {checked && (
                      <div className="flex items-center gap-1.5">
                        <span className="text-[11.5px] text-muted">{t("stations.expected")}</span>
                        <Select
                          value={sel[p.device] ?? ""}
                          onChange={(e) => setSelection((prev) => ({ ...(prev ?? {}), [p.device]: e.target.value || null }))}
                          className="h-7 w-36 text-[12px]"
                        >
                          <option value="">{t("stations.auto")}</option>
                          {stationIds.map((id) => (
                            <option key={id} value={id}>
                              {id}
                            </option>
                          ))}
                        </Select>
                      </div>
                    )}
                  </div>
                  {w && (
                    <div className="mt-2.5 ms-6.5 flex flex-col gap-2">
                      <div className="flex flex-wrap items-center gap-2 text-[12px]">
                        <StatusDot tone={tone} pulse={w.state === "connected"} />
                        <span className="font-medium">{w.state}</span>
                        <span className="text-muted">{w.message}</span>
                        {w.identified_station && (
                          <Badge tone="ok">
                            <CircleCheck size={12} /> {w.identified_station}
                            <span className="opacity-70">({w.identified_via})</span>
                          </Badge>
                        )}
                        {w.uptime_s != null && <span className="text-faint">· {formatDuration(w.uptime_s)}</span>}
                        <span className="text-faint tabular">
                          · {w.counters.detections ?? 0} det · {w.counters.malformed ?? 0} malformed
                        </span>
                        <div className="ms-auto flex gap-1.5">
                          <Button size="sm" variant="ghost" icon={RotateCcw} onClick={() => action(p.device, "reset")} disabled={w.state !== "connected"}>
                            {t("stations.reset")}
                          </Button>
                          <Button size="sm" variant="ghost" icon={RefreshCw} onClick={() => action(p.device, "reconnect")}>
                            {t("stations.reconnect")}
                          </Button>
                        </div>
                      </div>
                      {w.hints.map((h, i) => (
                        <Notice key={i} tone={h.level === "error" ? "danger" : h.level === "warning" ? "warn" : "info"} icon={h.level === "info" ? Info : TriangleAlert}>
                          {h.text}
                        </Notice>
                      ))}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </Card>

      <div className="flex flex-col gap-4">
        <LaptopScannerCard />
        <Card title="How to connect" icon={Info}>
          <ol className="list-decimal ps-4 space-y-1.5 text-[12.5px] text-muted leading-snug">
            <li>Plug both receiver ESP32 boards into this laptop with data USB cables.</li>
            <li>
              <b className="text-ink">Close the Arduino IDE Serial Monitor</b>: only one program can open a COM port.
            </li>
            <li>Tick both COM ports (usually “Silicon Labs CP210x”) and press “{t("stations.connect")}”.</li>
            <li>AMAN restarts each board once to read its boot banner and identify Station A / Station B automatically.</li>
            <li>Power the child transmitter from a power bank. Live RSSI appears within a few seconds.</li>
          </ol>
        </Card>
        <Card title={t("diag.troubleshooting")} icon={Wrench} bodyClass="p-0">
          <ul className="divide-y divide-line/70">
            {(data?.troubleshooting ?? []).map((x) => (
              <li key={x.issue} className="px-4 py-2.5">
                <div className="text-[12.5px] font-medium">{x.issue}</div>
                <div className="text-[12px] text-muted leading-snug mt-0.5">{x.fix}</div>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </div>
  );
}

// ------------------------------------------------- laptop Bluetooth receiver
function LaptopScannerCard() {
  const { t } = useI18n();
  const toast = useToast();
  const { mode, state } = useLive();
  const { data, reload } = useFetch<{ settings: RuntimeSettings }>("/api/settings");
  const [busy, setBusy] = useState(false);
  const enabled = !!data?.settings.laptop_scanner_enabled;
  const sc = state?.receivers.laptop_scanner ?? null;
  const tone: Tone = !sc?.running ? "neutral" : sc.state === "online" ? "ok" : sc.state === "error" ? "danger" : "warn";

  const toggle = async (v: boolean) => {
    setBusy(true);
    try {
      await api.put("/api/settings", { laptop_scanner_enabled: v });
      reload();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title={t("laptop.title")} icon={Bluetooth}>
      <p className="text-[12.5px] text-muted leading-snug mb-3">{t("laptop.hint")}</p>
      <Toggle checked={enabled} onChange={toggle} disabled={busy || mode !== "hardware" || !data} label={t("laptop.enable")} />
      {mode !== "hardware" ? (
        <div className="mt-3">
          <Notice tone="info" icon={Info}>
            {t("laptop.hardwareOnly")}
          </Notice>
        </div>
      ) : (
        sc?.running && (
          <div className="mt-3">
            <div className="flex items-center gap-2 text-[12.5px] mb-1.5">
              <StatusDot tone={tone} pulse={sc.state === "online"} />
              <span className="font-medium">{sc.message}</span>
            </div>
            <KV label={t("laptop.lastRssi")}>{dbm(sc.last_rssi)}</KV>
            <KV label={t("laptop.detections")}>
              <span className="tabular">
                {sc.detections} / {sc.windows} {t("laptop.windows").toLowerCase()}
              </span>
            </KV>
            {sc.last_address && (
              <KV label="MAC" mono>
                {sc.last_address.toLowerCase()}
              </KV>
            )}
          </div>
        )
      )}
      <p className="text-[11.5px] text-faint leading-snug mt-3">{t("laptop.placeHint")}</p>
    </Card>
  );
}

// ---------------------------------------------------------- station config
function StationConfig() {
  const { t, lang } = useI18n();
  const toast = useToast();
  const { state } = useLive();
  const { data, reload } = useFetch<Station[]>("/api/stations");
  const [drafts, setDrafts] = useState<Record<string, Partial<Station>>>({});

  const save = async (s: Station) => {
    const d = drafts[s.id] ?? {};
    try {
      await api.put(`/api/stations/${s.id}`, {
        display_name: d.display_name,
        coverage_radius_m: d.coverage_radius_m !== undefined ? Number(d.coverage_radius_m) : undefined,
        rssi_at_1m: d.rssi_at_1m !== undefined ? Number(d.rssi_at_1m) : undefined,
        path_loss_exponent: d.path_loss_exponent !== undefined ? Number(d.path_loss_exponent) : undefined,
      });
      toast.success(`${s.display_name} saved`);
      setDrafts((p) => ({ ...p, [s.id]: {} }));
      reload();
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const resetCal = async (s: Station) => {
    try {
      await api.post(`/api/calibration/${s.id}/reset`);
      toast.success(`${s.display_name}: calibration reset to defaults`);
      reload();
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const set = (id: string, k: keyof Station, v: string) => setDrafts((p) => ({ ...p, [id]: { ...p[id], [k]: v } }));

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
      {(data ?? []).map((s) => {
        const d = drafts[s.id] ?? {};
        const live = state?.tracking.stations.find((x) => x.station_id === s.id);
        return (
          <Card
            key={s.id}
            title={
              <span className="inline-flex items-center gap-2">
                <span className="size-2.5 rounded-sm" style={{ background: stationColor(state?.tracking.stations ?? [], s.id) }} />
                {s.display_name} <span className="font-mono text-[11.5px] text-faint">{s.id}</span>
              </span>
            }
            icon={RadioTower}
            actions={<Badge tone={s.calibrated ? "ok" : "warn"}>{s.calibrated ? t("panel.calibrated") : "Uncalibrated"}</Badge>}
          >
            <div className="grid grid-cols-2 gap-3">
              <Field label={t("children.name")}>
                <Input value={(d.display_name as string) ?? s.display_name} onChange={(e) => set(s.id, "display_name", e.target.value)} />
              </Field>
              <Field label={`${t("stations.coverage")} (m)`} hint="Display only (illustrative coverage circle)">
                <Input type="number" step="0.1" min="0.1" value={(d.coverage_radius_m as unknown as string) ?? s.coverage_radius_m} onChange={(e) => set(s.id, "coverage_radius_m", e.target.value)} />
              </Field>
              <Field label="A: RSSI at 1 m (dBm)" hint="From calibration, or entered manually">
                <Input type="number" step="0.5" value={(d.rssi_at_1m as unknown as string) ?? s.rssi_at_1m} onChange={(e) => set(s.id, "rssi_at_1m", e.target.value)} />
              </Field>
              <Field label="n: path-loss exponent" hint="≈2 free space · 2.5–4 indoors">
                <Input type="number" step="0.05" min="1" max="6" value={(d.path_loss_exponent as unknown as string) ?? s.path_loss_exponent} onChange={(e) => set(s.id, "path_loss_exponent", e.target.value)} />
              </Field>
            </div>
            <div className="mt-3 text-[11.5px] text-faint flex flex-wrap gap-x-4 gap-y-1">
              <span>
                {t("stations.position")}: ({s.map_x.toFixed(0)}, {s.map_y.toFixed(0)}) · edit by dragging on the map
              </span>
              {s.calibrated_at && <span>Calibrated {formatDateTime(s.calibrated_at, lang)}</span>}
              {live && <span>Link: {live.link_state}{live.port ? ` (${live.port})` : ""}</span>}
            </div>
            <div className="mt-3 flex justify-end gap-2">
              <Button size="sm" variant="ghost" icon={RotateCcw} onClick={() => resetCal(s)}>
                {t("cal.resetStation")}
              </Button>
              <Button size="sm" variant="primary" icon={Save} disabled={!Object.keys(d).length} onClick={() => save(s)}>
                {t("common.save")}
              </Button>
            </div>
          </Card>
        );
      })}
    </div>
  );
}

// ------------------------------------------------------- calibration wizard
function SampleBars({ samples }: { samples: number[] }) {
  if (!samples.length) return null;
  const min = Math.min(...samples, -100);
  const max = Math.max(...samples, -30);
  return (
    <div className="flex items-end gap-0.5 h-16 mt-2" dir="ltr">
      {samples.map((v, i) => (
        <div key={i} className="flex-1 min-w-1 max-w-4 bg-brand/70 rounded-t-sm" style={{ height: `${8 + ((v - min) / Math.max(1, max - min)) * 92}%` }} title={`${v} dBm`} />
      ))}
    </div>
  );
}

function CalibrationWizard() {
  const { t, lang } = useI18n();
  const toast = useToast();
  const { calibration, state } = useLive();
  const stations = state?.tracking.stations ?? [];
  const [stationId, setStationId] = useState<string>("Station_A");
  const [step, setStep] = useState<"reference" | "path_loss">("reference");
  const [distance, setDistance] = useState("3");
  const [target, setTarget] = useState("20");
  const records = useFetch<any[]>("/api/calibration/records");
  const cal: CalibrationStatus | null = calibration;
  const station = stations.find((s) => s.station_id === (cal?.station_id ?? stationId));

  const start = async () => {
    try {
      await api.post("/api/calibration/start", {
        station_id: stationId,
        distance_m: step === "reference" ? 1 : Number(distance),
        target_samples: Number(target),
      });
    } catch (e) {
      toast.error((e as Error).message);
    }
  };
  const applyCal = async () => {
    try {
      await api.post("/api/calibration/apply");
      toast.success("Calibration saved to the database");
      records.reload();
    } catch (e) {
      toast.error((e as Error).message);
    }
  };
  const discard = () => api.post("/api/calibration/discard").catch(() => undefined);
  const cancel = () => api.post("/api/calibration/cancel").catch(() => undefined);

  const qTone: Tone = cal?.quality === "good" ? "ok" : cal?.quality === "fair" ? "gold" : cal?.quality === "poor" ? "danger" : "neutral";
  const collecting = cal?.status === "collecting";

  return (
    <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_400px] gap-4">
      <Card title={t("cal.title")} icon={Ruler} subtitle={state?.mode === "simulation" ? <Badge tone="info">{t("mode.simulation.short")}</Badge> : undefined}>
        <ol className="grid grid-cols-1 md:grid-cols-4 gap-2 mb-4">
          {[t("cal.step1"), step === "reference" ? t("cal.step2") : `Place the transmitter ${distance} m away`, t("cal.step3"), t("cal.step4")].map((s, i) => {
            const active = (!cal && i <= 1) || (collecting && i === 2) || (cal && cal.status !== "collecting" && i === 3);
            return (
              <li key={i} className={cx("rounded-[5px] border px-3 py-2 text-[12px] leading-snug", active ? "border-brand/50 bg-brand-soft text-ink" : "border-line text-muted")}>
                <span className="font-semibold me-1">{i + 1}.</span>
                {s}
              </li>
            );
          })}
        </ol>

        {!cal || cal.status === "applied" || cal.status === "cancelled" ? (
          <div className="grid grid-cols-1 md:grid-cols-4 gap-3 items-end">
            <Field label={t("common.station")}>
              <Select value={stationId} onChange={(e) => setStationId(e.target.value)}>
                {stations.map((s) => (
                  <option key={s.station_id} value={s.station_id}>
                    {s.name} {s.online ? "" : `(${s.link_state})`}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Step">
              <Select value={step} onChange={(e) => setStep(e.target.value as "reference" | "path_loss")}>
                <option value="reference">1 m reference (A)</option>
                <option value="path_loss">Path-loss exponent (n)</option>
              </Select>
            </Field>
            {step === "path_loss" ? (
              <Field label={`${t("cal.distance")} (m)`}>
                <Input type="number" min="1.5" step="0.5" value={distance} onChange={(e) => setDistance(e.target.value)} />
              </Field>
            ) : (
              <Field label={`${t("cal.distance")} (m)`}>
                <Input value="1.0" disabled />
              </Field>
            )}
            <Field label={`${t("cal.samples")} (≥ 20)`}>
              <Input type="number" min="20" max="200" value={target} onChange={(e) => setTarget(e.target.value)} />
            </Field>
            <div className="md:col-span-4 flex flex-wrap items-center gap-3">
              <Button variant="primary" icon={Play} onClick={start} disabled={!station?.online}>
                {t("cal.start")}
              </Button>
              {!station?.online && <span className="text-[12px] text-warn">Station is not online. Connect it first.</span>}
              {step === "path_loss" && <span className="text-[12px] text-muted">{t("cal.pathLossHint")}</span>}
            </div>
            {cal?.status === "applied" && (
              <Notice tone="ok" icon={CircleCheck} className="md:col-span-4">
                Saved: {cal.station_id} {cal.proposed?.rssi_at_1m !== undefined ? `A = ${cal.proposed.rssi_at_1m} dBm` : `n = ${cal.proposed?.path_loss_exponent}`}
              </Notice>
            )}
          </div>
        ) : (
          <div>
            <div className="flex items-center gap-3 mb-2">
              <span className="font-medium">{station?.name ?? cal.station_id}</span>
              <Badge tone="neutral">{cal.kind === "reference_1m" ? "1 m reference" : `${cal.distance_m} m · path-loss`}</Badge>
              <Badge tone={qTone}>
                {t("cal.quality")}: {cal.quality}
              </Badge>
              <span className="ms-auto text-[12px] text-muted tabular">{cal.elapsed_s.toFixed(0)} s</span>
            </div>
            <div className="h-2 rounded bg-surface-3 overflow-hidden">
              <div className="h-full bg-brand transition-all" style={{ width: `${cal.progress * 100}%` }} />
            </div>
            <div className="flex justify-between text-[11.5px] text-muted mt-1 tabular">
              <span>
                {cal.count} / {cal.target_samples} {t("cal.samples").toLowerCase()}
              </span>
              <span>{collecting ? "Collecting… keep the transmitter still" : cal.status}</span>
            </div>
            <SampleBars samples={cal.samples} />
            {cal.stats && (
              <div className="grid grid-cols-2 md:grid-cols-5 gap-3 mt-3">
                {[
                  [t("cal.median"), `${cal.stats.median} dBm`],
                  ["Mean", `${cal.stats.mean} dBm`],
                  [t("cal.std"), `${cal.stats.std_db} dB`],
                  ["Min / Max", `${cal.stats.min} / ${cal.stats.max}`],
                  ["Result", cal.proposed ? (cal.proposed.rssi_at_1m !== undefined ? `A = ${cal.proposed.rssi_at_1m} dBm` : `n = ${cal.proposed.path_loss_exponent}`) : "-"],
                ].map(([k, v]) => (
                  <div key={k} className="bg-surface-2 border border-line rounded-[5px] px-3 py-2">
                    <div className="text-[11px] text-muted">{k}</div>
                    <div className="text-[14px] font-semibold tabular">{v}</div>
                  </div>
                ))}
              </div>
            )}
            <div className="flex flex-col gap-2 mt-3">
              {cal.warnings.map((w) => (
                <Notice key={w} tone="warn" icon={TriangleAlert}>
                  {w}
                </Notice>
              ))}
            </div>
            <div className="flex flex-wrap gap-2 mt-4">
              {collecting && (
                <Button icon={Square} onClick={cancel}>
                  {t("common.stop")}
                </Button>
              )}
              <Button variant="primary" icon={Save} onClick={applyCal} disabled={!cal.proposed || cal.count < 10}>
                {t("cal.save")}
              </Button>
              <Button variant="ghost" onClick={discard}>
                {t("cal.discard")}
              </Button>
            </div>
          </div>
        )}
      </Card>

      <div className="flex flex-col gap-4">
        <Card title="Current parameters" icon={RadioTower} bodyClass="p-0">
          <ul className="divide-y divide-line/70">
            {stations.map((s) => (
              <li key={s.station_id} className="px-4 py-2.5 flex items-center gap-3 text-[12.5px]">
                <span className="font-medium flex-1">{s.name}</span>
                <span className="tabular">A = {s.rssi_at_1m} dBm</span>
                <span className="tabular">n = {s.path_loss_exponent}</span>
                <Badge tone={s.calibrated ? "ok" : "warn"}>{s.calibrated ? t("panel.calibrated") : "Default"}</Badge>
              </li>
            ))}
          </ul>
          <div className="px-4 py-2.5 text-[11.5px] text-faint border-t border-line">
            d = 10^((A − RSSI) / (10·n)). Defaults A = −59 dBm, n = 2.5 are assumptions until calibrated.
          </div>
        </Card>
        <Card title="Calibration history" icon={Ruler} bodyClass="p-0 max-h-80 overflow-auto">
          {(records.data ?? []).length === 0 ? (
            <Empty title={t("history.empty")} />
          ) : (
            <ul className="divide-y divide-line/70">
              {(records.data ?? []).map((r) => (
                <li key={r.id} className="px-4 py-2 text-[12px]">
                  <div className="flex gap-2">
                    <span className="font-medium">{r.station_id}</span>
                    <span className="text-muted">{r.kind}</span>
                    {r.mode === "simulation" && <Badge tone="info">sim</Badge>}
                    <span className="ms-auto text-faint">{formatDateTime(r.created_at, lang)}</span>
                  </div>
                  <div className="text-muted tabular">
                    A = {r.result_rssi_at_1m ?? "-"} · n = {r.result_path_loss_exponent ?? "-"}
                    {r.sample_count ? ` · ${r.sample_count} samples, σ ${r.std_db} dB (${r.quality})` : ""}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}
