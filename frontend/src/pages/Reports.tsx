import { useEffect, useState } from "react";
import { BellRing, CircleCheck, CircleX, ClipboardList, LocateFixed, MapPin, Plus, ShieldAlert } from "lucide-react";
import { useI18n } from "../i18n";
import { useLive } from "../hooks/useLive";
import { useFetch } from "../hooks/useData";
import { api } from "../services/api";
import { formatAgo, formatDateTime, formatTime } from "../services/format";
import type { Child, Report } from "../types";
import { Badge, Button, Card, Empty, Field, KV, Modal, Notice, PageHeader, Select, StatusDot, Tabs, Textarea, cx, statusTone, textTone } from "../components/ui";
import { useToast } from "../components/Toast";
import { useZoneLabel } from "../components/Panels";

type Filter = "active" | "recovered" | "closed" | "all";

export default function Reports() {
  const { t, lang } = useI18n();
  const toast = useToast();
  const { state, activity, requestFocus } = useLive();
  const zoneLabel = useZoneLabel();
  const [filter, setFilter] = useState<Filter>("active");
  const list = useFetch<Report[]>(`/api/reports${filter === "all" ? "" : `?status=${filter}`}`, 4000);
  const children = useFetch<Child[]>("/api/children");
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const detail = useFetch<Report>(selectedId ? `/api/reports/${selectedId}` : null, 3000);
  const [creating, setCreating] = useState(false);
  const [newChild, setNewChild] = useState("");
  const [newNote, setNewNote] = useState("");
  const [resolving, setResolving] = useState<"recover" | "close" | null>(null);
  const [resolveNote, setResolveNote] = useState("");

  useEffect(() => {
    if (!selectedId && list.data?.length) setSelectedId(list.data[0].id);
  }, [list.data, selectedId]);

  // refresh when report-related activity arrives
  useEffect(() => {
    list.reload();
    detail.reload();
  }, [activity[0]?.ts]); // eslint-disable-line react-hooks/exhaustive-deps

  const create = async () => {
    try {
      const r = await api.post<Report>("/api/reports", { child_id: Number(newChild), note: newNote || null });
      toast.success(`Report #${r.id} created, tracking ${r.device_name}`);
      setCreating(false);
      setNewNote("");
      setFilter("active");
      setSelectedId(r.id);
      list.reload();
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const resolve = async () => {
    if (!selectedId || !resolving) return;
    try {
      await api.post(`/api/reports/${selectedId}/${resolving}`, { note: resolveNote || null });
      toast.success(resolving === "recover" ? "Child confirmed recovered by operator" : "Report closed");
      setResolving(null);
      setResolveNote("");
      list.reload();
      detail.reload();
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const r = detail.data;
  const snap = state?.tracking;
  const live = r && r.status === "active" && snap && r.device_name === snap.child_id ? snap : null;
  const statusBadge = (s: Report["status"]) => (
    <Badge tone={s === "active" ? "danger" : s === "recovered" ? "ok" : "neutral"} dot>
      {t(`reports.${s}` as never)}
    </Badge>
  );
  const available = (children.data ?? []).filter((c) => !c.active_report_id && c.ble_device_id);

  return (
    <div className="p-4 xl:p-5 max-w-[1500px]">
      <PageHeader
        title={t("reports.title")}
        subtitle="Create a report, track the child's beacon, review detections and confirm recovery. A BLE detection never closes a report automatically."
        actions={
          <Button variant="danger" icon={Plus} onClick={() => { setCreating(true); setNewChild(String(available[0]?.id ?? "")); }}>
            {t("reports.new")}
          </Button>
        }
      />
      <div className="grid grid-cols-1 xl:grid-cols-[380px_minmax(0,1fr)] gap-4">
        <Card bodyClass="p-0">
          <div className="px-3">
            <Tabs
              value={filter}
              onChange={(f) => { setFilter(f); setSelectedId(null); }}
              tabs={[
                { id: "active", label: t("reports.active") },
                { id: "recovered", label: t("reports.recovered") },
                { id: "closed", label: t("reports.closed") },
                { id: "all", label: t("common.all") },
              ]}
            />
          </div>
          {!list.data?.length ? (
            <Empty icon={ClipboardList} title={t("reports.empty")} />
          ) : (
            <ul className="divide-y divide-line/70 max-h-[70vh] overflow-auto">
              {list.data.map((x) => (
                <li key={x.id}>
                  <button onClick={() => setSelectedId(x.id)} className={cx("w-full text-start px-4 py-3 hover:bg-surface-2", selectedId === x.id && "bg-surface-2")}>
                    <div className="flex items-center gap-2">
                      <span className="font-medium">{x.child_name}</span>
                      <span className="text-[11.5px] text-faint font-mono">#{x.id}</span>
                      {x.mode === "simulation" && <Badge tone="info">sim</Badge>}
                      <span className="ms-auto">{statusBadge(x.status)}</span>
                    </div>
                    <div className="text-[11.5px] text-muted mt-1 flex gap-2">
                      <span>{formatDateTime(x.created_at, lang)}</span>
                      {x.last_known_zone && <span>· {zoneLabel(x.last_known_zone, snap)}</span>}
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>

        {!r ? (
          <Card>
            <Empty icon={ShieldAlert} title={t("reports.empty")} />
          </Card>
        ) : (
          <div className="flex flex-col gap-4 min-w-0">
            <Card
              title={
                <span className="inline-flex items-center gap-2">
                  {r.child_name} <span className="font-mono text-faint text-[12px]">{r.child_code}</span> {statusBadge(r.status)}
                </span>
              }
              icon={ShieldAlert}
              actions={
                r.status === "active" && (
                  <>
                    <Button size="sm" variant="ghost" icon={CircleX} onClick={() => setResolving("close")}>
                      {t("reports.close")}
                    </Button>
                    <Button size="sm" variant="primary" icon={CircleCheck} onClick={() => setResolving("recover")}>
                      {t("reports.markRecovered")}
                    </Button>
                  </>
                )
              }
            >
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-x-6">
                <div>
                  <KV label={t("children.age")}>{r.child_age ?? "-"}</KV>
                  <KV label={t("children.clothing")}>{r.child_clothing ?? "-"}</KV>
                  <KV label={t("children.device")}>{r.device_name ?? "-"}</KV>
                  <KV label={t("reports.note")}>{r.note ?? "-"}</KV>
                  <KV label={t("reports.created")}>{formatDateTime(r.created_at, lang)}</KV>
                  {r.recovered_at && <KV label={t("reports.recovered")}>{formatDateTime(r.recovered_at, lang)}</KV>}
                  {r.closed_at && !r.recovered_at && <KV label={t("reports.closed")}>{formatDateTime(r.closed_at, lang)}</KV>}
                  {r.resolution_note && <KV label="Resolution">{r.resolution_note}</KV>}
                </div>
                <div>
                  <KV label={t("reports.lastZone")}>{r.last_known_zone ? zoneLabel(r.last_known_zone, snap) : "-"}</KV>
                  <KV label={t("reports.lastDetected")}>{r.last_detected_at ? `${formatTime(r.last_detected_at, lang)} (${formatAgo(Date.now() / 1000 - r.last_detected_at, lang)})` : "Not yet detected"}</KV>
                  <KV label="Alerts raised">{r.detection_count}</KV>
                  <KV label={t("common.mode")}>{r.mode}</KV>
                </div>
              </div>
              {live && (
                <div className={cx("mt-4 rounded-[6px] border px-4 py-3 flex flex-wrap items-center gap-3", live.detected ? "border-danger/40 bg-danger-soft" : "border-line bg-surface-2")}>
                  <StatusDot tone={statusTone(live.status)} pulse={live.detected} />
                  <div className="min-w-0">
                    <div className={cx("font-semibold", textTone(statusTone(live.status)))}>
                      {t("reports.trackingActive")}: {t(`status.${live.status}` as never)}
                    </div>
                    <div className="text-[12px] text-muted">
                      {live.detected ? zoneLabel(live.zone, live) : live.last_zone ? `${t("map.lastKnown")}: ${zoneLabel(live.last_zone.zone, live)}` : t(`status.desc.${live.status}` as never)}
                    </div>
                  </div>
                  {(live.estimate || live.last_known) && (
                    <Button
                      size="sm"
                      className="ms-auto"
                      icon={LocateFixed}
                      onClick={() => {
                        const e = live.estimate ?? live.last_known!;
                        if (e.x != null && e.y != null) requestFocus(e.x, e.y);
                        location.hash = "/tracking";
                      }}
                    >
                      {t("alert.focus")}
                    </Button>
                  )}
                </div>
              )}
              {r.status === "active" && (
                <Notice tone="gold" className="mt-3">
                  {t("reports.recoverConfirm")}
                </Notice>
              )}
            </Card>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <Card title={t("reports.alerts")} icon={BellRing} bodyClass="p-0 max-h-96 overflow-auto">
                {!r.alerts?.length ? (
                  <Empty title="No alerts yet" />
                ) : (
                  <ul className="divide-y divide-line/70">
                    {r.alerts.map((a) => (
                      <li key={a.id} className="px-4 py-2.5">
                        <div className="flex items-center gap-2 text-[11.5px]">
                          <Badge tone={a.severity === "critical" ? "danger" : a.severity === "warning" ? "warn" : "info"}>{a.alert_type.replaceAll("_", " ")}</Badge>
                          <span className="ms-auto font-mono text-faint">{formatTime(a.ts, lang)}</span>
                        </div>
                        <div className="text-[12.5px] mt-1">{a.message}</div>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
              <Card title={t("reports.detections")} icon={MapPin} bodyClass="p-0 max-h-96 overflow-auto">
                {!r.detections?.length ? (
                  <Empty title="No detections during this report" />
                ) : (
                  <ul className="divide-y divide-line/70">
                    {r.detections.map((d) => (
                      <li key={d.id} className="px-4 py-2.5">
                        <div className="flex items-center gap-2 text-[11.5px] text-muted">
                          <span>{d.event_type.replaceAll("_", " ")}</span>
                          <span className="ms-auto font-mono text-faint">{formatTime(d.ts, lang)}</span>
                        </div>
                        <div className="text-[12.5px] mt-0.5">{d.message}</div>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            </div>
          </div>
        )}
      </div>

      <Modal
        open={creating}
        onClose={() => setCreating(false)}
        title={t("reports.new")}
        footer={
          <>
            <Button variant="ghost" onClick={() => setCreating(false)}>
              {t("common.cancel")}
            </Button>
            <Button variant="danger" icon={ShieldAlert} disabled={!newChild} onClick={create}>
              {t("reports.new")}
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-3">
          <Field label={t("reports.selectChild")}>
            <Select value={newChild} onChange={(e) => setNewChild(e.target.value)}>
              {available.length === 0 && <option value="">No eligible child (all have active reports or no device)</option>}
              {available.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.display_name} · {c.child_code} · {c.device_name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={t("reports.note")}>
            <Textarea value={newNote} onChange={(e) => setNewNote(e.target.value)} placeholder="Where and when was the child last seen? (demonstration)" />
          </Field>
          {state?.mode === "simulation" && <Notice tone="info">This report will be recorded as a simulation-mode report.</Notice>}
        </div>
      </Modal>

      <Modal
        open={!!resolving}
        onClose={() => setResolving(null)}
        title={resolving === "recover" ? t("reports.markRecovered") : t("reports.close")}
        footer={
          <>
            <Button variant="ghost" onClick={() => setResolving(null)}>
              {t("common.cancel")}
            </Button>
            <Button variant={resolving === "recover" ? "primary" : "secondary"} onClick={resolve}>
              {t("common.confirm")}
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-3">
          {resolving === "recover" && <Notice tone="gold">{t("reports.recoverConfirm")}</Notice>}
          <Field label="Resolution note">
            <Textarea value={resolveNote} onChange={(e) => setResolveNote(e.target.value)} placeholder={resolving === "recover" ? "Reunited with guardian at Gate 1" : "False alarm"} />
          </Field>
        </div>
      </Modal>
    </div>
  );
}
