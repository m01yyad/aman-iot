import { useMemo, useState } from "react";
import {
  Activity,
  BellRing,
  CircleCheck,
  CircleX,
  Footprints,
  Gauge,
  Info,
  MapPin,
  Navigation,
  Plug,
  Power,
  RadioTower,
  Ruler,
  ShieldAlert,
  Tag,
  TriangleAlert,
  Unplug,
  type LucideIcon,
} from "lucide-react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useI18n } from "../i18n";
import { useLive } from "../hooks/useLive";
import { useFetch, useNow } from "../hooks/useData";
import { api } from "../services/api";
import { dbm, formatAgo, formatTime, meters } from "../services/format";
import type { ActivityEvent, Device, StationView, TrackingSnapshot, Zone } from "../types";
import { Badge, Button, Card, Empty, KV, Segmented, StatusDot, Toggle, cx, qualityTone, statusTone, textTone, type Tone } from "./ui";
import { stationColor } from "./map/LiveMap";
import { useToast } from "./Toast";

export function useZoneLabel() {
  const { t } = useI18n();
  return (zone: Zone | null | undefined, snap: TrackingSnapshot | null | undefined) => {
    const names = Object.fromEntries((snap?.stations ?? []).map((s) => [s.station_id, s.name]));
    const a = names[snap?.pair?.[0] ?? "Station_A"] ?? "Station A";
    const b = names[snap?.pair?.[1] ?? "Station_B"] ?? "Station B";
    const c = names[snap?.zone_stations?.c ?? "Station_C"] ?? "Station C";
    if (zone === "overlap" && snap?.localization === "2d") return t("zone.overlap2d");
    return t(`zone.${zone ?? "unknown"}` as never, { a, b, c });
  };
}

// ------------------------------------------------------------------ summary
function Stat({ icon: Icon, label, value, sub, tone = "neutral" }: { icon: LucideIcon; label: string; value: React.ReactNode; sub?: React.ReactNode; tone?: Tone }) {
  return (
    <div className="bg-surface border border-line rounded-md shadow-card px-4 py-3 flex items-start gap-3 min-w-0">
      <div className={cx("size-9 rounded-[6px] flex items-center justify-center shrink-0 bg-surface-3", textTone(tone))}>
        <Icon size={18} strokeWidth={1.8} />
      </div>
      <div className="min-w-0">
        <div className="text-[11.5px] text-muted truncate">{label}</div>
        <div className="text-[20px] leading-7 font-semibold tabular truncate">{value}</div>
        {sub && <div className="text-[11.5px] text-faint truncate">{sub}</div>}
      </div>
    </div>
  );
}

export function SummaryCards() {
  const { t, lang } = useI18n();
  const { state } = useLive();
  const devices = useFetch<Device[]>("/api/devices");
  const snap = state?.tracking;
  const reports = state?.active_reports.length ?? 0;
  const status = snap?.status;
  return (
    <div className="grid grid-cols-2 xl:grid-cols-4 gap-3">
      <Stat icon={Tag} label={t("card.tags")} value={devices.data?.length ?? "-"} sub={snap?.child_mac ?? snap?.child_id} />
      <Stat
        icon={RadioTower}
        label={t("card.receivers")}
        value={snap ? `${snap.operational_receivers} / ${snap.total_receivers}` : "-"}
        sub={snap?.stations.map((s) => `${s.name.replace("Station ", "")}: ${t(`link.${s.link_state}` as never)}`).join(" · ")}
        tone={snap && snap.operational_receivers === snap.total_receivers && snap.total_receivers > 0 ? "ok" : snap?.operational_receivers ? "warn" : "danger"}
      />
      <Stat
        icon={ShieldAlert}
        label={t("card.reports")}
        value={reports}
        sub={state?.active_reports.map((r) => r.child_name).join(", ") || t("panel.noAlert")}
        tone={reports ? "danger" : "neutral"}
      />
      <Stat
        icon={Activity}
        label={t("card.detection")}
        value={<span className={textTone(statusTone(status))}>{status ? t(`status.${status}` as never) : "-"}</span>}
        sub={snap?.last_seen ? `${t("panel.lastSeen")}: ${formatAgo(snap.seconds_since_seen, lang)}` : undefined}
        tone={statusTone(status)}
      />
    </div>
  );
}

// ------------------------------------------------------------- child panel
export function ChildPanel({ compact }: { compact?: boolean }) {
  const { t, lang } = useI18n();
  const { state } = useLive();
  const zoneLabel = useZoneLabel();
  useNow(1000);
  const snap = state?.tracking;
  if (!snap) return <Card title={t("panel.child")}>{t("common.loading")}</Card>;
  const pair = snap.pair.map((id) => snap.stations.find((s) => s.station_id === id)).filter(Boolean) as StationView[];
  // Receivers shown in the panel: A and B, plus any extra station in use (e.g. laptop Bluetooth as Station C).
  const shown = snap.stations.filter((s) => s.is_pair_member || s.in_use);
  const nearest = snap.stations.find((s) => s.station_id === snap.nearest_station);
  const est = snap.estimate;
  const report = state?.active_reports[0];
  const calibrated = pair.length > 0 && pair.every((s) => s.calibrated);
  const tone = statusTone(snap.status);

  return (
    <Card title={t("panel.child")} icon={Navigation} subtitle={<span className="font-mono">{snap.child_mac ?? ""}</span>}>
      <div className={cx("rounded-[6px] px-3 py-2.5 mb-3 border", tone === "ok" ? "border-brand/30 bg-brand-soft" : tone === "danger" ? "border-danger/30 bg-danger-soft" : tone === "warn" ? "border-warn/30 bg-warn-soft" : tone === "gold" ? "border-gold/30 bg-gold-soft" : "border-line bg-surface-2")}>
        <div className="flex items-center gap-2">
          <StatusDot tone={tone} pulse={snap.status === "tracking"} />
          <span className={cx("font-semibold text-[14px]", textTone(tone))}>{t(`status.${snap.status}` as never)}</span>
          <span className="ms-auto text-[11.5px] text-muted font-mono">{snap.child_id}</span>
        </div>
        <div className="text-[12px] text-muted mt-1 leading-snug">{t(snap.localization === "2d" ? "status.desc.tracking2d" : (`status.desc.${snap.status}` as never))}</div>
      </div>

      <KV label={t("panel.nearest")}>
        {nearest ? (
          <span className="inline-flex items-center gap-1.5">
            <span className="size-2 rounded-full" style={{ background: stationColor(snap.stations, nearest.station_id) }} />
            {nearest.name}
            {!snap.nearest_certain && <span className="text-faint text-[11.5px]">({t("panel.uncertain")})</span>}
          </span>
        ) : (
          "-"
        )}
      </KV>
      <KV label={t("common.zone")}>{snap.detected ? zoneLabel(snap.zone, snap) : snap.last_zone ? `${zoneLabel(snap.last_zone.zone, snap)} · ${t("map.lastKnown").toLowerCase()}` : "-"}</KV>
      <KV label={t("panel.lastSeen")}>
        {snap.last_seen ? (
          <span>
            {formatTime(snap.last_seen, lang)} <span className="text-faint">({formatAgo((Date.now() / 1000) - snap.last_seen + (state?.server_time ? 0 : 0), lang)})</span>
          </span>
        ) : (
          "-"
        )}
      </KV>
      {shown.map((s) => (
        <KV
          key={s.station_id}
          label={
            <span className="inline-flex items-center gap-1.5">
              <span className="size-2 rounded-full" style={{ background: stationColor(snap.stations, s.station_id) }} />
              {s.name} RSSI
            </span>
          }
        >
          {s.freshness === "none" ? (
            <span className="text-faint">{s.online ? t("fresh.none") : t(`link.${s.link_state}` as never)}</span>
          ) : (
            <span className={cx(s.freshness !== "fresh" && "text-faint")}>
              {dbm(s.raw_rssi)} <span className="text-faint text-[11.5px]">/ {dbm(s.smoothed_rssi, 1)} EMA</span>
              {s.freshness !== "fresh" && <span className="text-warn text-[11px] ms-1">({t(`fresh.${s.freshness}` as never)})</span>}
            </span>
          )}
        </KV>
      ))}
      <KV label={t("panel.distances")}>
        {pair.length === 2 ? (
          <span>
            {shown.map((s, i) => (
              <span key={s.station_id}>
                {i > 0 && <span className="text-faint"> · </span>}
                {s.name.replace("Station ", "")}: {s.freshness === "fresh" ? `≈${meters(s.distance_m, 1)}` : "-"}
              </span>
            ))}
          </span>
        ) : (
          "-"
        )}
      </KV>
      {!compact && (
        est?.method === "2d" ? (
          <KV label={t("panel.position2d")}>
            {t("panel.pos2dValue", {
              d: meters(est.distance_from_a_2d_m),
              a: pair[0]?.name ?? "A",
              s: meters(est.sigma_xy_m, 1),
              n: est.stations_used?.length ?? 3,
            })}
          </KV>
        ) : (
          <KV label={t("panel.position")}>
            {est ? `${meters(est.distance_from_a_m)} ${t("panel.fromA", { a: pair[0]?.name ?? "A" })} (±${meters(est.sigma_along_m, 1)})` : "-"}
          </KV>
        )
      )}
      <KV label={t("panel.quality")}>
        <span title={snap.quality_reasons.join("\n")}>
          <Badge tone={qualityTone(snap.quality)}>{t(`quality.${snap.quality}` as never)}</Badge>
        </span>
      </KV>
      <KV label={t("panel.alert")}>
        {report ? (
          <a href="#/reports">
            <Badge tone="danger">
              <BellRing size={12} />
              {t("panel.activeAlert")}: {report.child_name}
            </Badge>
          </a>
        ) : (
          <span className="text-faint">{t("panel.noAlert")}</span>
        )}
      </KV>
      <div className="mt-2.5 flex items-start gap-1.5 text-[11.5px] text-faint leading-snug">
        <Info size={12} className="shrink-0 mt-0.5" />
        <span>
          {calibrated ? t("panel.calibrated") : t("panel.uncalibrated")}
          {snap.quality_reasons.length > 0 && snap.quality !== "unavailable" && ` · ${snap.quality_reasons[0]}`}
        </span>
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------- RSSI chart
export function RssiChart({ height = 220, seconds = 120 }: { height?: number; seconds?: number }) {
  const { t, lang } = useI18n();
  const { measurements, state, serverOffset } = useLive();
  const [series, setSeries] = useState<"both" | "raw" | "smoothed">("both");
  const now = useNow(1000) + serverOffset;
  const stations = state?.tracking.stations ?? [];

  const data = useMemo(() => {
    const cutoff = now - seconds;
    return measurements
      .filter((m) => m.t >= cutoff)
      .map((m) => ({ t: m.t, [`${m.station_id}_raw`]: m.raw, [`${m.station_id}_sm`]: m.smoothed }));
  }, [measurements, now, seconds]);

  return (
    <Card
      title={t("chart.title")}
      icon={Gauge}
      subtitle={t("chart.window", { s: seconds })}
      actions={
        <Segmented
          size="sm"
          value={series}
          onChange={setSeries}
          options={[
            { id: "both", label: `${t("chart.raw")} + EMA` },
            { id: "raw", label: t("chart.raw") },
            { id: "smoothed", label: "EMA" },
          ]}
        />
      }
      bodyClass="p-2 pe-3"
    >
      {data.length === 0 ? (
        <div style={{ height }} className="flex items-center justify-center">
          <Empty icon={Activity} title={t("chart.empty")} />
        </div>
      ) : (
        <div style={{ height }} dir="ltr">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -8 }}>
              <CartesianGrid stroke="var(--line)" strokeDasharray="3 3" vertical={false} />
              <XAxis
                dataKey="t"
                type="number"
                domain={[now - seconds, now]}
                tickFormatter={(v) => formatTime(v, lang)}
                tick={{ fill: "var(--faint)", fontSize: 10.5 }}
                stroke="var(--line)"
                minTickGap={40}
              />
              <YAxis
                domain={[(min: number) => Math.min(-90, Math.floor(min / 10) * 10), (max: number) => Math.max(-30, Math.ceil(max / 10) * 10)]}
                tick={{ fill: "var(--faint)", fontSize: 10.5 }}
                stroke="var(--line)"
                width={54}
                tickFormatter={(v) => `${v}`}
                label={{ value: "dBm", angle: -90, position: "insideLeft", offset: 18, fill: "var(--faint)", fontSize: 10.5 }}
              />
              <ReferenceLine y={-59} stroke="var(--gold)" strokeOpacity={0.35} strokeDasharray="4 4" />
              <Tooltip
                contentStyle={{ background: "var(--surface)", border: "1px solid var(--line)", borderRadius: 6, fontSize: 12 }}
                labelFormatter={(v) => formatTime(Number(v), lang)}
                formatter={(v, name) => [`${Number(v).toFixed(1)} dBm`, String(name).replace("_raw", ` ${t("chart.raw")}`).replace("_sm", " EMA").replace("Station_", "Station ")]}
              />
              {stations.map((s) =>
                [
                  series !== "smoothed" && (
                    <Line
                      key={`${s.station_id}_raw`}
                      dataKey={`${s.station_id}_raw`}
                      stroke={stationColor(stations, s.station_id)}
                      strokeOpacity={series === "both" ? 0.35 : 1}
                      strokeWidth={series === "both" ? 1 : 1.8}
                      dot={{ r: 2, strokeWidth: 0, fill: stationColor(stations, s.station_id), fillOpacity: series === "both" ? 0.45 : 1 }}
                      isAnimationActive={false}
                      connectNulls
                    />
                  ),
                  series !== "raw" && (
                    <Line
                      key={`${s.station_id}_sm`}
                      dataKey={`${s.station_id}_sm`}
                      stroke={stationColor(stations, s.station_id)}
                      strokeWidth={2.2}
                      dot={false}
                      isAnimationActive={false}
                      connectNulls
                    />
                  ),
                ].filter(Boolean),
              )}
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
      <div className="flex flex-wrap gap-3 px-2 pt-1 text-[11.5px] text-muted">
        {stations.map((s) => (
          <span key={s.station_id} className="inline-flex items-center gap-1.5">
            <span className="w-3 h-0.5 rounded" style={{ background: stationColor(stations, s.station_id) }} />
            {s.name}
          </span>
        ))}
        <span className="inline-flex items-center gap-1.5 text-faint">
          <span className="w-3 border-t border-dashed border-gold" /> -59 dBm (default 1 m reference)
        </span>
      </div>
    </Card>
  );
}

// ------------------------------------------------------------ activity feed
const EVENT_ICON: Record<string, LucideIcon> = {
  child_detected: CircleCheck,
  signal_recovered: CircleCheck,
  signal_lost: TriangleAlert,
  zone_changed: Footprints,
  station_connected: Plug,
  station_disconnected: Unplug,
  system_fault: CircleX,
  system_restored: CircleCheck,
  report_created: ShieldAlert,
  child_recovered: CircleCheck,
  report_closed: CircleX,
  calibration_saved: Ruler,
  mode_changed: Power,
};

const SEV_TONE: Record<string, Tone> = { info: "info", success: "ok", warning: "warn", critical: "danger" };

export function ActivityFeed({ limit = 14, className }: { limit?: number; className?: string }) {
  const { t, lang } = useI18n();
  const { activity } = useLive();
  return (
    <Card title={t("feed.title")} icon={Activity} className={className} bodyClass="p-0 overflow-auto">
      {activity.length === 0 ? (
        <Empty icon={Activity} title={t("feed.empty")} />
      ) : (
        <ul className="divide-y divide-line/70">
          {activity.slice(0, limit).map((e: ActivityEvent, i) => {
            const Icon = EVENT_ICON[e.event_type] ?? MapPin;
            const tone = SEV_TONE[e.severity] ?? "neutral";
            return (
              <li key={e.id ?? `${e.ts}-${i}`} className="flex gap-2.5 px-4 py-2.5">
                <Icon size={15} className={cx("shrink-0 mt-0.5", textTone(tone))} strokeWidth={1.9} />
                <div className="min-w-0 flex-1">
                  <div className="text-[12.5px] leading-snug text-ink">{e.message}</div>
                  <div className="text-[11px] text-faint mt-0.5 flex gap-2">
                    <span className="font-mono">{formatTime(e.ts, lang)}</span>
                    <span>{e.event_type.replaceAll("_", " ")}</span>
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}

// --------------------------------------------------------- simulation panel
export function SimulationPanel() {
  const { t } = useI18n();
  const { state } = useLive();
  const toast = useToast();
  const sim = state?.simulation;
  if (!sim || state?.mode !== "simulation") return null;
  const call = (path: string, body: unknown) => api.post(path, body).catch((e) => toast.error((e as Error).message));
  return (
    <Card title={t("sim.title")} icon={Footprints} className="border-info/40" subtitle={<Badge tone="info">{t("mode.simulation.short")}</Badge>}>
      <div className="flex flex-wrap gap-1.5 mb-3">
        <Button size="sm" onClick={() => call("/api/simulation/preset", { preset: "near_a" })}>
          {t("sim.nearA")}
        </Button>
        <Button size="sm" onClick={() => call("/api/simulation/preset", { preset: "middle" })}>
          {t("sim.middle")}
        </Button>
        <Button size="sm" onClick={() => call("/api/simulation/preset", { preset: "near_b" })}>
          {t("sim.nearB")}
        </Button>
      </div>
      <div className="flex flex-col gap-2.5">
        <Toggle checked={sim.autowalk} onChange={(v) => call("/api/simulation/autowalk", { enabled: v })} label={t("sim.patrol")} />
        <Toggle checked={sim.transmitter_on} onChange={(v) => call("/api/simulation/transmitter", { enabled: v })} label={`${t("sim.tx")}: ${sim.transmitter_on ? t("sim.txOn") : t("sim.txOff")}`} />
        <div className="flex items-center gap-2">
          <span className="text-[12px] text-muted w-24 shrink-0">{t("sim.noise")}</span>
          <input
            type="range"
            min={0}
            max={8}
            step={0.5}
            defaultValue={sim.noise_db}
            onChange={(e) => call("/api/simulation/noise", { noise_db: Number(e.target.value) })}
            className="flex-1 accent-[var(--brand)]"
          />
          <span className="text-[12px] tabular w-12 text-end">{sim.noise_db} dB</span>
        </div>
        <div className="text-[12px] text-muted mt-1">{t("sim.receivers")}</div>
        <div className="flex flex-wrap gap-1.5">
          {(state?.tracking.stations ?? []).map((s) => {
            const disconnected = sim.disconnected.includes(s.station_id);
            return (
              <Button
                key={s.station_id}
                size="sm"
                variant={disconnected ? "danger" : "secondary"}
                icon={disconnected ? Unplug : Plug}
                onClick={() => call("/api/simulation/station", { station_id: s.station_id, connected: disconnected })}
              >
                {s.name}: {disconnected ? t("sim.reconnect") : t("sim.disconnect")}
              </Button>
            );
          })}
        </div>
        {sim.true_rel !== null && (
          <div className="text-[11.5px] text-faint mt-1 tabular">
            True position: {(sim.true_rel * (state?.tracking.physical_distance_m ?? 0)).toFixed(2)} m from A ·{" "}
            {Object.entries(sim.true_distances_m)
              .map(([k, v]) => `${k.replace("Station_", "")}: ${v?.toFixed(2)} m`)
              .join(" · ")}
          </div>
        )}
      </div>
    </Card>
  );
}
