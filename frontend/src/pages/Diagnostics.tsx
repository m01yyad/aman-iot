import { useEffect, useRef, useState } from "react";
import { Activity, Cpu, Eraser, Info, Pause, Play, RefreshCw, RotateCcw, Terminal, TriangleAlert, Wrench } from "lucide-react";
import { useI18n } from "../i18n";
import { useFetch } from "../hooks/useData";
import { useLive } from "../hooks/useLive";
import { api } from "../services/api";
import { dbm, formatDuration, formatTime } from "../services/format";
import type { PortDiagnostics, StationView, TrackingSnapshot } from "../types";
import { Badge, Button, Card, Empty, KV, Notice, PageHeader, Segmented, StatusDot, Table, cx } from "../components/ui";
import { useToast } from "../components/Toast";

interface DiagResponse {
  mode: string;
  ports: PortDiagnostics[];
  stations: StationView[];
  tracking_status: string;
  troubleshooting: { issue: string; fix: string }[];
}

function Console({ port, paused }: { port: PortDiagnostics; paused: boolean }) {
  const { lang } = useI18n();
  const ref = useRef<HTMLDivElement>(null);
  const [view, setView] = useState<"raw" | "parsed">("raw");
  const [frozen, setFrozen] = useState<PortDiagnostics | null>(null);
  useEffect(() => {
    if (paused && !frozen) setFrozen(port);
    if (!paused) setFrozen(null);
  }, [paused, port, frozen]);
  const src = frozen ?? port;
  useEffect(() => {
    if (!paused && ref.current) ref.current.scrollTop = ref.current.scrollHeight;
  }, [src, paused]);
  const raw = (src.raw_log ?? []).slice(-250);
  const parsed = (src.parsed_log ?? []).slice(-150);
  return (
    <div>
      <div className="flex items-center gap-2 mb-2">
        <Segmented
          size="sm"
          value={view}
          onChange={setView}
          options={[
            { id: "raw", label: `Raw (${src.raw_log?.length ?? 0})` },
            { id: "parsed", label: `Parsed (${src.parsed_log?.length ?? 0})` },
          ]}
        />
      </div>
      <div ref={ref} dir="ltr" className="h-72 overflow-auto rounded-[5px] bg-[#071017] border border-line font-mono text-[11.5px] leading-[1.55] p-2.5 text-[#b9cbd3]">
        {view === "raw" ? (
          raw.length === 0 ? (
            <div className="text-[#5f7480]">No serial output yet.</div>
          ) : (
            raw.map((l, i) => (
              <div key={i} className="whitespace-pre-wrap break-all">
                <span className="text-[#4d6470] select-none">{formatTime(l.t, lang)} </span>
                <span
                  className={cx(
                    l.line.startsWith("CHILD DETECTED") && "text-[#34d399]",
                    l.line.includes("NOT detected") && "text-[#f5b04a]",
                    l.line.startsWith("[AMAN]") && "text-[#60a5fa]",
                    l.line.startsWith("AMAN - Station") && "text-[#c6a75e] font-semibold",
                  )}
                >
                  {l.line}
                </span>
              </div>
            ))
          )
        ) : parsed.length === 0 ? (
          <div className="text-[#5f7480]">No parsed events yet.</div>
        ) : (
          parsed.map((e, i) => (
            <div key={i} className="whitespace-pre-wrap">
              <span className="text-[#4d6470]">{formatTime(e.t, lang)} </span>
              <span className={cx(e.kind === "detection" ? "text-[#34d399]" : e.kind === "malformed" ? "text-[#f87171]" : "text-[#c6a75e]")}>{e.kind.padEnd(12)}</span>
              {e.station && <span> {e.station}</span>}
              {e.rssi != null && <span className="text-[#e4ecef]"> rssi={e.rssi}</span>}
              {e.mac && <span className="text-[#5f7480]"> {e.mac}</span>}
              {e.reason && <span className="text-[#f87171]"> · {e.reason}</span>}
            </div>
          ))
        )}
      </div>
    </div>
  );
}

function stationName(snap: TrackingSnapshot, id: string | null | undefined): string {
  if (!id) return "-";
  return snap.stations.find((s) => s.station_id === id)?.name ?? id;
}

/** Live view of the localization pipeline: per-station filter stages, nearest-station decision, marker motion. */
function LocalizationCard({ snap }: { snap: TrackingSnapshot }) {
  const { lang } = useI18n();
  const sel = snap.selection;
  const motion = snap.motion;
  const est = snap.estimate;
  const shown = snap.stations.filter((s) => s.is_pair_member || s.in_use);
  const num = (v: number | null | undefined, d = 2, unit = "") => (v === null || v === undefined ? "-" : `${v.toFixed(d)}${unit}`);
  return (
    <Card title="Localization pipeline (live)" icon={Activity} subtitle="raw → spike rejection → median → EMA → distance → position → smoothing">
      <Table head={["Station", "Raw", "Median", "Filtered", "Level vs 1 m", "Distance", "Age", "Rate", "Spikes rejected", "Last rejection"]}>
        {shown.map((s) => (
          <tr key={s.station_id} className={cx(sel?.station === s.station_id && "bg-brand-soft")}>
            <td className="whitespace-nowrap font-medium">
              {s.name}
              {sel?.station === s.station_id && <Badge tone="ok" className="ms-2">selected</Badge>}
            </td>
            <td className="tabular">{dbm(s.raw_rssi)}</td>
            <td className="tabular">{dbm(s.median_rssi, 1)}</td>
            <td className="tabular">{dbm(s.smoothed_rssi, 1)}</td>
            <td className="tabular">{s.level_db == null ? "-" : `${s.level_db.toFixed(1)} dB`}</td>
            <td className="tabular">{num(s.distance_m, 2, " m")}</td>
            <td className={cx("tabular", s.freshness !== "fresh" && "text-warn")}>{num(s.age_s, 1, " s")}</td>
            <td className="tabular">{num(s.rate_hz, 1, " /s")}</td>
            <td className="tabular">
              {s.rejected_outliers}
              <span className="text-faint"> / {s.detections}</span>
            </td>
            <td className="text-muted text-[11.5px]">{s.last_reject_reason ?? "-"}</td>
          </tr>
        ))}
      </Table>
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 mt-4">
        <div>
          <div className="text-[12px] font-medium text-muted mb-1.5">Nearest station decision</div>
          <KV label="Selected">
            {stationName(snap, sel?.station)} {sel && !sel.certain && <span className="text-warn text-[11.5px]">(uncertain)</span>}
          </KV>
          <KV label="Challenger">{sel?.candidate ? `${stationName(snap, sel.candidate)} · ${sel.streak}/${sel.confirm_cycles} cycles` : "-"}</KV>
          <KV label="Strongest rival vs selected">{sel?.margin_now_db == null ? "-" : `${sel.margin_now_db > 0 ? "+" : ""}${sel.margin_now_db.toFixed(1)} dB (switch at +${sel.margin_db} dB)`}</KV>
          <KV label="Cycles evaluated">{sel?.cycles ?? 0}</KV>
          <div className="text-[12px] text-muted mt-2 leading-snug">{sel?.reason ?? "-"}</div>
        </div>
        <div>
          <div className="text-[12px] font-medium text-muted mb-1.5">Marker motion</div>
          <KV label="State">{motion?.active ? (motion.stationary ? <Badge tone="neutral">stationary</Badge> : <Badge tone="ok">moving / tracking</Badge>) : "-"}</KV>
          <KV label="Method">{est ? (est.method === "2d" ? "2-D trilateration" : "A–B line") : "-"}</KV>
          <KV label="Position spread">{num(motion?.spread_m, 2, " m")}</KV>
          <KV label="Lag behind raw estimate">{num(est?.lag_m ?? motion?.lag_m, 2, " m")}</KV>
          <KV label="Deadband hold">{motion?.active ? (motion.held_by_deadband ? "yes" : "no") : "-"}</KV>
          <KV label="Speed limited">{motion?.active ? (motion.speed_limited ? "yes" : "no") : "-"}</KV>
        </div>
        <div className="min-w-0">
          <div className="text-[12px] font-medium text-muted mb-1.5">Station switches (newest first)</div>
          {sel?.switches.length ? (
            <div className="flex flex-col gap-1.5 max-h-56 overflow-auto">
              {sel.switches.map((w, i) => (
                <div key={i} className="text-[12px] leading-snug border-b border-line/60 pb-1.5">
                  <span className="font-mono text-faint">{formatTime(w.t, lang)}</span>{" "}
                  <b>
                    {w.from ? stationName(snap, w.from) : "-"} → {stationName(snap, w.to)}
                  </b>
                  <div className="text-muted">{w.reason}</div>
                </div>
              ))}
            </div>
          ) : (
            <div className="text-[12px] text-faint">No switches yet.</div>
          )}
        </div>
      </div>
      <div className="text-[11.5px] text-faint mt-3">
        Filter settings are on the <a href="#/settings" className="text-brand underline">Settings</a> page.
      </div>
    </Card>
  );
}

export default function Diagnostics() {
  const { t, lang } = useI18n();
  const toast = useToast();
  const [paused, setPaused] = useState(false);
  const { data, reload } = useFetch<DiagResponse>("/api/diagnostics?logs=true", paused ? undefined : 1000);
  const { state } = useLive();

  const post = async (path: string, msg: string) => {
    try {
      await api.post(path);
      toast.info(msg);
      reload();
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  return (
    <div className="p-4 xl:p-5 max-w-[1500px]">
      <PageHeader
        title={t("diag.title")}
        subtitle="Live view of each serial port: raw output, parsed detections and connection health. No need to open the Arduino Serial Monitor."
        actions={
          <>
            <Button size="sm" icon={paused ? Play : Pause} onClick={() => setPaused((p) => !p)}>
              {paused ? "Resume" : "Pause"}
            </Button>
            <Button size="sm" icon={Eraser} onClick={() => post("/api/diagnostics/clear", "Logs cleared")}>
              {t("diag.clear")}
            </Button>
          </>
        }
      />
      {data?.mode === "simulation" && (
        <Notice tone="info" icon={Info} className="mb-4">
          Simulation mode is active: serial ports are closed. Switch to Real Hardware to diagnose the ESP32 stations.
        </Notice>
      )}
      {data && data.ports.length === 0 && data.mode === "hardware" && (
        <Card>
          <Empty icon={Cpu} title="No serial ports selected">
            Select the receiver ports on the <a className="text-brand underline" href="#/stations">Stations</a> page.
          </Empty>
        </Card>
      )}
      <div className="flex flex-col gap-4">
        {state?.tracking && <LocalizationCard snap={state.tracking} />}
        {(data?.ports ?? []).map((p) => {
          const st = data?.stations.find((s) => s.station_id === p.effective_station);
          const tone = p.conflict || p.state === "retrying" ? "danger" : p.state === "connected" ? "ok" : "warn";
          return (
            <Card
              key={p.port}
              title={
                <span className="inline-flex items-center gap-2">
                  <StatusDot tone={tone} pulse={p.state === "connected"} />
                  <span className="font-mono">{p.port}</span>
                  {p.effective_station && <Badge tone={p.identified_station ? "ok" : "neutral"}>{p.effective_station}</Badge>}
                  <span className="text-[12px] font-normal text-muted">{p.message}</span>
                </span>
              }
              icon={Terminal}
              actions={
                <>
                  <Button size="sm" variant="ghost" icon={RotateCcw} disabled={p.state !== "connected"} onClick={() => post(`/api/ports/${p.port}/reset`, `Restart pulse sent to ${p.port}`)}>
                    {t("stations.reset")}
                  </Button>
                  <Button size="sm" variant="ghost" icon={RefreshCw} onClick={() => post(`/api/ports/${p.port}/reconnect`, `Reconnecting ${p.port}`)}>
                    {t("stations.reconnect")}
                  </Button>
                  <Button size="sm" variant="ghost" icon={Eraser} onClick={() => post(`/api/diagnostics/clear?port=${encodeURIComponent(p.port)}`, `Logs cleared for ${p.port}`)}>
                    {t("diag.clear")}
                  </Button>
                </>
              }
            >
              <div className="grid grid-cols-1 lg:grid-cols-[320px_minmax(0,1fr)] gap-4">
                <div>
                  <KV label={t("common.status")}>{p.state}</KV>
                  <KV label={t("diag.identified")}>
                    {p.identified_station ? `${p.identified_station} (${t("diag.via")} ${p.identified_via})` : p.expected_station ? `${p.expected_station} (assigned)` : "-"}
                  </KV>
                  <KV label={t("diag.uptime")}>{formatDuration(p.uptime_s)}</KV>
                  <KV label="Last data">{p.last_rx ? formatTime(p.last_rx, lang) : "-"}</KV>
                  <KV label="Last detection">{p.last_detection ? `${formatTime(p.last_detection.t, lang)} · ${p.last_detection.rssi} dBm` : "-"}</KV>
                  <KV label="Current RSSI">{dbm(st?.raw_rssi)}</KV>
                  <KV label="Smoothed RSSI">{dbm(st?.smoothed_rssi, 1)}</KV>
                  <KV label={t("diag.valid")}>{p.counters.detections ?? 0}</KV>
                  <KV label={t("diag.malformed")}>
                    <span className={cx((p.counters.malformed ?? 0) > 0 && "text-warn")}>{p.counters.malformed ?? 0}</span>
                  </KV>
                  <KV label={t("diag.scans")}>
                    {p.counters.scans ?? 0} <span className="text-faint">({p.scan_rate_hz} /s)</span>
                  </KV>
                  <KV label={t("diag.notDetected")}>{p.counters.not_detected ?? 0}</KV>
                  <KV label="Repeats in same scan">{p.counters.duplicates ?? 0}</KV>
                  <KV label="Bytes / lines">
                    {p.counters.bytes ?? 0} / {p.counters.lines ?? 0}
                  </KV>
                  <KV label="Connects / errors">
                    {p.counters.connects ?? 0} / {p.counters.errors ?? 0}
                  </KV>
                  <KV label={t("diag.lastMsg")} mono>
                    <span title={p.last_line ?? ""}>{p.last_line ?? "-"}</span>
                  </KV>
                </div>
                <div className="min-w-0 flex flex-col gap-2">
                  {p.hints.map((h, i) => (
                    <Notice key={i} tone={h.level === "error" ? "danger" : h.level === "warning" ? "warn" : "info"} icon={h.level === "info" ? Info : TriangleAlert}>
                      {h.text}
                    </Notice>
                  ))}
                  {p.hint && p.state !== "connected" && !p.hints.length && (
                    <Notice tone="warn" icon={TriangleAlert}>
                      {p.hint}
                    </Notice>
                  )}
                  <Console port={p} paused={paused} />
                </div>
              </div>
            </Card>
          );
        })}
        {data && (
          <Card title={t("diag.troubleshooting")} icon={Wrench} bodyClass="p-0">
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3">
              {data.troubleshooting.map((x) => (
                <div key={x.issue} className="px-4 py-3 border-b border-line/70 md:odd:border-e">
                  <div className="text-[12.5px] font-medium">{x.issue}</div>
                  <div className="text-[12px] text-muted mt-0.5 leading-snug">{x.fix}</div>
                </div>
              ))}
            </div>
          </Card>
        )}
      </div>
    </div>
  );
}
