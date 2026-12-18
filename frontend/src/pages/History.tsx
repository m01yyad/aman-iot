import { useState } from "react";
import { Download, History as HistoryIcon, Trash2 } from "lucide-react";
import { useI18n } from "../i18n";
import { useFetch } from "../hooks/useData";
import { api } from "../services/api";
import { downloadUrl, formatDateTime } from "../services/format";
import type { ActivityEvent, Mode } from "../types";
import { Badge, Button, Card, Empty, Field, Input, Modal, Notice, PageHeader, Segmented, Select, Table, Tabs } from "../components/ui";
import { useToast } from "../components/Toast";

type Tab = "events" | "measurements" | "alerts";
const EVENT_TYPES = [
  "child_detected",
  "signal_lost",
  "signal_recovered",
  "zone_changed",
  "station_connected",
  "station_disconnected",
  "system_fault",
  "report_created",
  "child_recovered",
  "report_closed",
  "calibration_saved",
  "mode_changed",
];

export default function History() {
  const { t, lang } = useI18n();
  const toast = useToast();
  const [tab, setTab] = useState<Tab>("events");
  const [mode, setMode] = useState<Mode>("hardware");
  const [type, setType] = useState("");
  const [clearOpen, setClearOpen] = useState(false);
  const [confirmText, setConfirmText] = useState("");
  const [clearMode, setClearMode] = useState<"hardware" | "simulation" | "all">("simulation");

  const events = useFetch<{ total: number; events: ActivityEvent[] }>(tab === "events" ? `/api/history/events?mode=${mode}&limit=300${type ? `&event_type=${type}` : ""}` : null, 5000);
  const measurements = useFetch<{ measurements: any[] }>(tab === "measurements" ? `/api/history/measurements?mode=${mode}&limit=500` : null, 5000);
  const alerts = useFetch<{ alerts: any[] }>(tab === "alerts" ? `/api/history/alerts?mode=${mode}` : null, 5000);
  const stats = useFetch<Record<Mode, { events: number; measurements: number; alerts: number }>>("/api/history/stats", 10000);

  const clear = async () => {
    try {
      const r = await api.post<{ deleted: Record<string, number> }>("/api/history/clear", { confirm: confirmText, mode: clearMode });
      toast.success(`Deleted: ${Object.entries(r.deleted).map(([k, v]) => `${v} ${k}`).join(", ")}`);
      setClearOpen(false);
      setConfirmText("");
      events.reload();
      measurements.reload();
      alerts.reload();
      stats.reload();
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const s = stats.data?.[mode];

  return (
    <div className="p-4 xl:p-5 max-w-[1500px]">
      <PageHeader
        title={t("history.title")}
        subtitle="Stored locally in SQLite. Times shown in Asia/Riyadh. Hardware and simulation records are kept separate."
        actions={
          <>
            <Segmented
              value={mode}
              onChange={setMode}
              options={[
                { id: "hardware", label: t("mode.hardware") },
                { id: "simulation", label: t("mode.simulation.short") },
              ]}
            />
            <Button size="sm" icon={Download} onClick={() => downloadUrl(`/api/history/export/events.csv?mode=${mode}`)}>
              Events CSV
            </Button>
            <Button size="sm" icon={Download} onClick={() => downloadUrl(`/api/history/export/measurements.csv?mode=${mode}`)}>
              RSSI CSV
            </Button>
            <Button size="sm" variant="ghost" icon={Trash2} onClick={() => setClearOpen(true)}>
              {t("history.clear")}
            </Button>
          </>
        }
      />
      {mode === "simulation" && (
        <Notice tone="info" className="mb-3">
          Showing simulated records. These were generated in Simulation mode and are not hardware measurements.
        </Notice>
      )}
      <Card bodyClass="p-0">
        <div className="px-3 flex items-center gap-3">
          <Tabs
            value={tab}
            onChange={setTab}
            tabs={[
              { id: "events", label: t("history.events"), count: s?.events },
              { id: "measurements", label: t("history.measurements"), count: s?.measurements },
              { id: "alerts", label: t("history.alerts"), count: s?.alerts },
            ]}
          />
          {tab === "events" && (
            <Select value={type} onChange={(e) => setType(e.target.value)} className="ms-auto w-52 h-7 text-[12px]">
              <option value="">{t("common.all")}</option>
              {EVENT_TYPES.map((x) => (
                <option key={x} value={x}>
                  {x.replaceAll("_", " ")}
                </option>
              ))}
            </Select>
          )}
        </div>
        <div className="p-4">
          {tab === "events" &&
            (!events.data?.events.length ? (
              <Empty icon={HistoryIcon} title={t("history.empty")} />
            ) : (
              <Table head={[t("common.time"), t("common.type"), t("common.station"), t("common.zone"), t("common.message")]}>
                {events.data.events.map((e) => (
                  <tr key={e.id}>
                    <td className="font-mono text-[11.5px] whitespace-nowrap">{formatDateTime(e.ts, lang)}</td>
                    <td>
                      <Badge tone={e.severity === "critical" ? "danger" : e.severity === "warning" ? "warn" : e.severity === "success" ? "ok" : "info"}>{e.event_type.replaceAll("_", " ")}</Badge>
                    </td>
                    <td className="text-muted">{e.station_id ?? "-"}</td>
                    <td className="text-muted">{e.zone ?? "-"}</td>
                    <td>{e.message}</td>
                  </tr>
                ))}
              </Table>
            ))}
          {tab === "measurements" &&
            (!measurements.data?.measurements.length ? (
              <Empty icon={HistoryIcon} title={t("history.empty")}>
                Measurements are written in batches every few seconds.
              </Empty>
            ) : (
              <Table head={[t("common.time"), t("common.station"), "Raw RSSI", "Smoothed", "≈ Distance", "Accepted"]}>
                {measurements.data.measurements.map((m) => (
                  <tr key={m.id}>
                    <td className="font-mono text-[11.5px] whitespace-nowrap">{formatDateTime(m.ts, lang)}</td>
                    <td>{m.station_id}</td>
                    <td className="tabular">{m.raw} dBm</td>
                    <td className="tabular">{m.smoothed.toFixed(1)} dBm</td>
                    <td className="tabular">{m.distance_m != null ? `${m.distance_m.toFixed(2)} m` : "-"}</td>
                    <td>{m.accepted ? "yes" : <Badge tone="warn">outlier held</Badge>}</td>
                  </tr>
                ))}
              </Table>
            ))}
          {tab === "alerts" &&
            (!alerts.data?.alerts.length ? (
              <Empty icon={HistoryIcon} title={t("history.empty")} />
            ) : (
              <Table head={[t("common.time"), t("common.type"), "Report", t("common.zone"), t("common.message")]}>
                {alerts.data.alerts.map((a) => (
                  <tr key={a.id}>
                    <td className="font-mono text-[11.5px] whitespace-nowrap">{formatDateTime(a.ts, lang)}</td>
                    <td>
                      <Badge tone={a.severity === "critical" ? "danger" : a.severity === "warning" ? "warn" : "info"}>{a.alert_type.replaceAll("_", " ")}</Badge>
                    </td>
                    <td className="font-mono">#{a.report_id}</td>
                    <td className="text-muted">{a.zone ?? "-"}</td>
                    <td>{a.message}</td>
                  </tr>
                ))}
              </Table>
            ))}
        </div>
      </Card>

      <Modal
        open={clearOpen}
        onClose={() => setClearOpen(false)}
        title={t("history.clear")}
        footer={
          <>
            <Button variant="ghost" onClick={() => setClearOpen(false)}>
              {t("common.cancel")}
            </Button>
            <Button variant="danger" icon={Trash2} disabled={confirmText !== "CLEAR"} onClick={clear}>
              {t("common.delete")}
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-3">
          <Notice tone="danger">{t("history.clearConfirm")}</Notice>
          <Field label={t("common.mode")}>
            <Select value={clearMode} onChange={(e) => setClearMode(e.target.value as typeof clearMode)}>
              <option value="simulation">{t("mode.simulation.short")}</option>
              <option value="hardware">{t("mode.hardware")}</option>
              <option value="all">{t("common.all")}</option>
            </Select>
          </Field>
          <Field label='Type "CLEAR"'>
            <Input value={confirmText} onChange={(e) => setConfirmText(e.target.value)} autoFocus />
          </Field>
          <div className="text-[11.5px] text-faint">Registered children, devices, station calibration and settings are kept.</div>
        </div>
      </Modal>
    </div>
  );
}
