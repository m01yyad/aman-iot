import { useState } from "react";
import { Baby, Pencil, Plus, ScanFace, ShieldAlert, ShieldCheck, Tag, Trash2 } from "lucide-react";
import { useI18n } from "../i18n";
import { useFetch } from "../hooks/useData";
import { api } from "../services/api";
import type { Child, Device } from "../types";
import { Badge, Button, Card, Empty, Field, IconButton, Input, Modal, Notice, PageHeader, Select, Table, Textarea } from "../components/ui";
import { useToast } from "../components/Toast";
import FaceEnroll from "../components/FaceEnroll";

const emptyChild = { child_code: "", display_name: "", age: "", clothing: "", notes: "", ble_device_id: "" };
const emptyDevice = { device_name: "", mac_address: "", service_uuid: "", description: "" };

export default function Children() {
  const { t } = useI18n();
  const toast = useToast();
  const children = useFetch<Child[]>("/api/children");
  const devices = useFetch<Device[]>("/api/devices");
  const [editing, setEditing] = useState<{ id: number | null; form: typeof emptyChild } | null>(null);
  const [devEditing, setDevEditing] = useState<{ id: number | null; form: typeof emptyDevice } | null>(null);
  const [reportFor, setReportFor] = useState<Child | null>(null);
  const [reportNote, setReportNote] = useState("");
  const [faceFor, setFaceFor] = useState<Child | null>(null);

  const saveChild = async () => {
    if (!editing) return;
    const f = editing.form;
    const body = {
      child_code: f.child_code.trim(),
      display_name: f.display_name.trim(),
      age: f.age === "" ? null : Number(f.age),
      clothing: f.clothing || null,
      notes: f.notes || null,
      ble_device_id: f.ble_device_id === "" ? null : Number(f.ble_device_id),
    };
    try {
      if (editing.id) await api.put(`/api/children/${editing.id}`, body);
      else await api.post("/api/children", body);
      toast.success(`${body.display_name} saved`);
      setEditing(null);
      children.reload();
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const deleteChild = async (c: Child) => {
    if (!confirm(`Delete the profile "${c.display_name}"?`)) return;
    try {
      await api.del(`/api/children/${c.id}`);
      children.reload();
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const saveDevice = async () => {
    if (!devEditing) return;
    const f = devEditing.form;
    const body = { device_name: f.device_name.trim(), mac_address: f.mac_address.trim() || null, service_uuid: f.service_uuid.trim() || null, description: f.description || null };
    try {
      if (devEditing.id) await api.put(`/api/devices/${devEditing.id}`, body);
      else await api.post("/api/devices", body);
      setDevEditing(null);
      devices.reload();
      children.reload();
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const createReport = async () => {
    if (!reportFor) return;
    try {
      await api.post("/api/reports", { child_id: reportFor.id, note: reportNote || null });
      toast.success(`Missing report created for ${reportFor.display_name}. Tracking active.`);
      setReportFor(null);
      setReportNote("");
      location.hash = "/reports";
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const setF = (k: keyof typeof emptyChild, v: string) => setEditing((p) => (p ? { ...p, form: { ...p.form, [k]: v } } : p));
  const setD = (k: keyof typeof emptyDevice, v: string) => setDevEditing((p) => (p ? { ...p, form: { ...p.form, [k]: v } } : p));

  return (
    <div className="p-4 xl:p-5 max-w-[1400px] flex flex-col gap-4">
      <PageHeader
        title={t("children.title")}
        subtitle={t("children.subtitle")}
        actions={
          <Button variant="primary" icon={Plus} onClick={() => setEditing({ id: null, form: { ...emptyChild, ble_device_id: String(devices.data?.[0]?.id ?? "") } })}>
            {t("children.add")}
          </Button>
        }
      />
      <Notice tone="gold" icon={ShieldCheck}>
        {t("children.privacy")}
      </Notice>

      <Card title={t("children.title")} icon={Baby} bodyClass="p-0">
        {!children.data?.length ? (
          <Empty icon={Baby} title={t("history.empty")} />
        ) : (
          <div className="p-4">
            <Table head={[t("children.code"), t("children.name"), t("children.age"), t("children.clothing"), t("children.device"), t("face.column"), t("common.status"), ""]}>
              {children.data.map((c) => (
                <tr key={c.id}>
                  <td className="font-mono text-[12px]">{c.child_code}</td>
                  <td className="font-medium">{c.display_name}</td>
                  <td className="tabular">{c.age ?? "-"}</td>
                  <td className="text-muted max-w-64 truncate" title={c.clothing ?? ""}>
                    {c.clothing ?? "-"}
                  </td>
                  <td>{c.device_name ? <Badge tone="gold"><Tag size={11} /> {c.device_name}</Badge> : <span className="text-faint">-</span>}</td>
                  <td>
                    <Button size="sm" variant={c.has_face ? "ghost" : "secondary"} icon={ScanFace} onClick={() => setFaceFor(c)}>
                      {c.has_face ? t("face.registered") : t("face.scan")}
                    </Button>
                  </td>
                  <td>{c.active_report_id ? <Badge tone="danger" dot>{t("reports.active")}</Badge> : <Badge tone="neutral">-</Badge>}</td>
                  <td className="text-end whitespace-nowrap">
                    {!c.active_report_id && (
                      <Button size="sm" variant="danger" icon={ShieldAlert} onClick={() => setReportFor(c)} disabled={!c.ble_device_id}>
                        {t("children.report")}
                      </Button>
                    )}
                    <IconButton
                      label={t("common.edit")}
                      icon={Pencil}
                      onClick={() =>
                        setEditing({
                          id: c.id,
                          form: {
                            child_code: c.child_code,
                            display_name: c.display_name,
                            age: c.age?.toString() ?? "",
                            clothing: c.clothing ?? "",
                            notes: c.notes ?? "",
                            ble_device_id: c.ble_device_id?.toString() ?? "",
                          },
                        })
                      }
                    />
                    <IconButton label={t("common.delete")} icon={Trash2} onClick={() => deleteChild(c)} />
                  </td>
                </tr>
              ))}
            </Table>
          </div>
        )}
      </Card>

      <Card
        title={t("devices.title")}
        icon={Tag}
        actions={
          <Button size="sm" icon={Plus} onClick={() => setDevEditing({ id: null, form: emptyDevice })}>
            {t("devices.add")}
          </Button>
        }
      >
        <Notice tone="info" className="mb-3">
          {t("devices.note")}
        </Notice>
        <Table head={[t("devices.name"), t("devices.mac"), t("devices.uuid"), "Description", ""]}>
          {(devices.data ?? []).map((d) => (
            <tr key={d.id}>
              <td className="font-mono text-[12px] font-medium">{d.device_name}</td>
              <td className="font-mono text-[12px]">{d.mac_address ?? "-"}</td>
              <td className="font-mono text-[11.5px] text-muted">{d.service_uuid ?? "-"}</td>
              <td className="text-muted">{d.description ?? "-"}</td>
              <td className="text-end">
                <IconButton
                  label={t("common.edit")}
                  icon={Pencil}
                  onClick={() => setDevEditing({ id: d.id, form: { device_name: d.device_name, mac_address: d.mac_address ?? "", service_uuid: d.service_uuid ?? "", description: d.description ?? "" } })}
                />
              </td>
            </tr>
          ))}
        </Table>
      </Card>

      <Modal
        open={!!editing}
        onClose={() => setEditing(null)}
        title={editing?.id ? t("common.edit") : t("children.add")}
        footer={
          <>
            <Button variant="ghost" onClick={() => setEditing(null)}>
              {t("common.cancel")}
            </Button>
            <Button variant="primary" onClick={saveChild} disabled={!editing?.form.child_code || !editing?.form.display_name}>
              {t("common.save")}
            </Button>
          </>
        }
      >
        {editing && (
          <div className="grid grid-cols-2 gap-3">
            <Field label={t("children.code")}>
              <Input value={editing.form.child_code} onChange={(e) => setF("child_code", e.target.value)} placeholder="DEMO-002" />
            </Field>
            <Field label={t("children.name")}>
              <Input value={editing.form.display_name} onChange={(e) => setF("display_name", e.target.value)} placeholder="Demo Child B (fictional)" />
            </Field>
            <Field label={`${t("children.age")} (${t("common.optional")})`}>
              <Input type="number" min={0} max={17} value={editing.form.age} onChange={(e) => setF("age", e.target.value)} />
            </Field>
            <Field label={t("children.device")}>
              <Select value={editing.form.ble_device_id} onChange={(e) => setF("ble_device_id", e.target.value)}>
                <option value="">{t("common.none")}</option>
                {(devices.data ?? []).map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.device_name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label={t("children.clothing")} className="col-span-2">
              <Input value={editing.form.clothing} onChange={(e) => setF("clothing", e.target.value)} />
            </Field>
            <Field label={t("children.notes")} className="col-span-2">
              <Textarea value={editing.form.notes} onChange={(e) => setF("notes", e.target.value)} />
            </Field>
          </div>
        )}
      </Modal>

      <Modal
        open={!!devEditing}
        onClose={() => setDevEditing(null)}
        title={devEditing?.id ? t("common.edit") : t("devices.add")}
        footer={
          <>
            <Button variant="ghost" onClick={() => setDevEditing(null)}>
              {t("common.cancel")}
            </Button>
            <Button variant="primary" onClick={saveDevice} disabled={!devEditing?.form.device_name}>
              {t("common.save")}
            </Button>
          </>
        }
      >
        {devEditing && (
          <div className="grid grid-cols-2 gap-3">
            <Field label={t("devices.name")}>
              <Input value={devEditing.form.device_name} onChange={(e) => setD("device_name", e.target.value)} />
            </Field>
            <Field label={t("devices.mac")} hint="aa:bb:cc:dd:ee:ff">
              <Input value={devEditing.form.mac_address} onChange={(e) => setD("mac_address", e.target.value)} />
            </Field>
            <Field label={t("devices.uuid")} className="col-span-2">
              <Input value={devEditing.form.service_uuid} onChange={(e) => setD("service_uuid", e.target.value)} />
            </Field>
            <Field label="Description" className="col-span-2">
              <Input value={devEditing.form.description} onChange={(e) => setD("description", e.target.value)} />
            </Field>
          </div>
        )}
      </Modal>

      <Modal
        open={!!reportFor}
        onClose={() => setReportFor(null)}
        title={`${t("reports.new")}: ${reportFor?.display_name ?? ""}`}
        footer={
          <>
            <Button variant="ghost" onClick={() => setReportFor(null)}>
              {t("common.cancel")}
            </Button>
            <Button variant="danger" icon={ShieldAlert} onClick={createReport}>
              {t("reports.new")}
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-3">
          <Notice tone="info">
            Creating a report activates tracking for <b>{reportFor?.device_name}</b>. When the beacon is detected, the dashboard raises a prominent alert. Only an operator can mark the child as recovered.
          </Notice>
          <Field label={t("reports.note")}>
            <Textarea value={reportNote} onChange={(e) => setReportNote(e.target.value)} placeholder="e.g. Separated from family near Gate 4 after Maghrib (demonstration)" />
          </Field>
        </div>
      </Modal>
      {faceFor && <FaceEnroll child={faceFor} onClose={() => setFaceFor(null)} onSaved={children.reload} />}
    </div>
  );
}
