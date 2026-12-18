import { RadioTower } from "lucide-react";
import { useI18n } from "../i18n";
import { useLive } from "../hooks/useLive";
import { LiveMap, stationColor } from "../components/map/LiveMap";
import { ChildPanel, RssiChart, SimulationPanel } from "../components/Panels";
import { Badge, Card, StatusDot, cx } from "../components/ui";
import { dbm, formatAgo, meters } from "../services/format";
import { useHighlightStation } from "./Overview";

export default function LiveTracking() {
  const { t, lang } = useI18n();
  const { state } = useLive();
  const snap = state?.tracking ?? null;
  const highlight = useHighlightStation();

  return (
    <div className="p-4 xl:p-5 grid grid-cols-1 2xl:grid-cols-[minmax(0,1fr)_360px] xl:grid-cols-[minmax(0,1fr)_330px] gap-4">
      <div className="flex flex-col gap-4 min-w-0">
        <LiveMap snapshot={snap} simulation={state?.simulation ?? null} height="clamp(480px, calc(100vh - 360px), 900px)" highlightStation={highlight} />
        <RssiChart height={200} seconds={120} />
      </div>
      <div className="flex flex-col gap-4 min-w-0">
        <ChildPanel />
        <SimulationPanel />
        <Card title={t("nav.stations")} icon={RadioTower} bodyClass="p-0">
          <ul className="divide-y divide-line/70">
            {(snap?.stations ?? []).map((s) => (
              <li key={s.station_id} className="px-4 py-3">
                <div className="flex items-center gap-2">
                  <span className="size-2.5 rounded-sm" style={{ background: stationColor(snap!.stations, s.station_id) }} />
                  <span className="font-medium text-[13px]">{s.name}</span>
                  <span className="text-[11px] text-faint font-mono">{s.port ?? ""}</span>
                  <span className="ms-auto inline-flex items-center gap-1.5 text-[11.5px]">
                    <StatusDot tone={s.online ? "ok" : s.link_state === "error" || s.link_state === "silent" ? "warn" : "danger"} pulse={s.online && s.freshness === "fresh"} />
                    {t(`link.${s.link_state}` as never)}
                  </span>
                </div>
                <div className="grid grid-cols-3 gap-2 mt-2 text-[11.5px]">
                  <div>
                    <div className="text-faint">RSSI</div>
                    <div className="tabular text-[13px]">{dbm(s.raw_rssi)}</div>
                  </div>
                  <div>
                    <div className="text-faint">EMA</div>
                    <div className="tabular text-[13px]">{dbm(s.smoothed_rssi, 1)}</div>
                  </div>
                  <div>
                    <div className="text-faint">≈ dist</div>
                    <div className="tabular text-[13px]">{s.freshness === "fresh" ? meters(s.distance_m, 1) : "-"}</div>
                  </div>
                </div>
                <div className="flex items-center gap-1.5 mt-2 text-[11px] text-faint">
                  <Badge tone={s.freshness === "fresh" ? "ok" : s.freshness === "stale" ? "warn" : s.freshness === "lost" ? "danger" : "neutral"}>
                    {t(`fresh.${s.freshness}` as never)}
                  </Badge>
                  {s.age_s !== null && <span>{formatAgo(s.age_s, lang)}</span>}
                  <span className={cx("ms-auto", s.calibrated ? "text-brand" : "text-warn")}>
                    A={s.rssi_at_1m} · n={s.path_loss_exponent}
                  </span>
                </div>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </div>
  );
}
