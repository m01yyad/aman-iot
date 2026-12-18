import { useEffect, useMemo, useState } from "react";
import { Download, FlaskConical, Play, Plus, Square, Timer, Trash2 } from "lucide-react";
import { CartesianGrid, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis } from "recharts";
import { useI18n } from "../i18n";
import { useLive } from "../hooks/useLive";
import { useFetch, useNow } from "../hooks/useData";
import { api } from "../services/api";
import { downloadUrl, formatDateTime } from "../services/format";
import type { LatencyTrial } from "../types";
import { Badge, Button, Card, Empty, Field, Input, Notice, PageHeader, Select, Table, cx } from "../components/ui";
import { useToast } from "../components/Toast";

interface Metrics {
  samples: number;
  samples_with_estimate: number;
  estimate_rate: number | null;
  mae_m: number | null;
  rmse_m: number | null;
  bias_m: number | null;
  max_abs_error_m: number | null;
  zone_accuracy: number | null;
  rssi_a_mean: number | null;
  rssi_a_std: number | null;
  rssi_b_mean: number | null;
  rssi_b_std: number | null;
}
interface Run {
  id: number;
  name: string;
  mode: string;
  physical_distance_m: number;
  near_zone_fraction: number;
  notes: string | null;
  created_at: number;
  metrics: Metrics;
  points?: (Metrics & { true_distance_m: number; true_zone: string; est_mean_m: number | null })[];
  samples_list?: { id: number; true_distance_m: number; est_distance_m: number | null; est_zone: string | null; true_zone: string; status: string }[];
}

const f = (v: number | null | undefined, d = 2, unit = "") => (v === null || v === undefined ? "-" : `${v.toFixed(d)}${unit}`);
const pct = (v: number | null | undefined) => (v === null || v === undefined ? "-" : `${(v * 100).toFixed(0)}%`);

export default function Evaluation() {
  const { t, lang } = useI18n();
  const toast = useToast();
  const { state, evalCollection, lastTrial } = useLive();
  const runs = useFetch<{ runs: Run[] }>("/api/evaluation/runs");
  const [runId, setRunId] = useState<number | null>(null);
  const detail = useFetch<Run>(runId ? `/api/evaluation/runs/${runId}` : null);
  const trials = useFetch<{ trials: LatencyTrial[]; running: LatencyTrial | null }>("/api/evaluation/latency", 2000);
  const D = state?.tracking.physical_distance_m ?? 4;
  const [form, setForm] = useState({ name: "", distance: "", fraction: "0.33", notes: "" });
  const [trueDist, setTrueDist] = useState("0.5");
  const [samples, setSamples] = useState("10");
  const [trialStation, setTrialStation] = useState("Station_A");
  const now = useNow(500);

  useEffect(() => {
    if (!runId && runs.data?.runs.length) setRunId(runs.data.runs[0].id);
  }, [runs.data, runId]);
  useEffect(() => {
    detail.reload();
  }, [evalCollection?.count]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    trials.reload();
  }, [lastTrial]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = detail.data;
  const suggestions = useMemo(() => {
    const d = run?.physical_distance_m ?? D;
    return [0.125, 0.25, 0.5, 0.75, 0.875].map((r) => +(r * d).toFixed(2));
  }, [run?.physical_distance_m, D]);

  const createRun = async () => {
    try {
      const r = await api.post<Run>("/api/evaluation/runs", {
        name: form.name || `Evaluation ${new Date().toLocaleString()}`,
        physical_distance_m: form.distance ? Number(form.distance) : null,
        near_zone_fraction: Number(form.fraction),
        notes: form.notes || null,
      });
      setRunId(r.id);
      setForm({ name: "", distance: "", fraction: "0.33", notes: "" });
      runs.reload();
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const collect = async () => {
    if (!runId) return;
    try {
      await api.post(`/api/evaluation/runs/${runId}/collect`, { true_distance_m: Number(trueDist), samples: Number(samples) });
      toast.info(`Collecting ${samples} samples at ${trueDist} m from Station A. Keep the transmitter still.`);
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const startTrial = async (trial_type: string) => {
    try {
      await api.post("/api/evaluation/latency/start", { trial_type, station_id: trial_type === "reconnection" ? trialStation : null });
      trials.reload();
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const delRun = async () => {
    if (!runId || !confirm("Delete this evaluation run and its samples?")) return;
    await api.del(`/api/evaluation/runs/${runId}`);
    setRunId(null);
    runs.reload();
  };

  const scatter = (run?.samples_list ?? []).filter((s) => s.est_distance_m !== null).map((s) => ({ x: s.true_distance_m, y: s.est_distance_m }));
  const running = trials.data?.running;

  return (
    <div className="p-4 xl:p-5 max-w-[1500px] flex flex-col gap-4">
      <PageHeader title={t("eval.title")} subtitle={t("eval.subtitle")} />
      {state?.mode === "simulation" && (
        <Notice tone="info">Simulation mode: results recorded now are simulated and are labelled as such. Use Real Hardware mode for experimental results.</Notice>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-[340px_minmax(0,1fr)] gap-4">
        <div className="flex flex-col gap-4">
          <Card title="New evaluation run" icon={Plus}>
            <div className="flex flex-col gap-3">
              <Field label="Name">
                <Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Classroom test, 4 m" />
              </Field>
              <div className="grid grid-cols-2 gap-3">
                <Field label="Distance A–B (m)" hint={`Map: ${D} m`}>
                  <Input type="number" step="0.1" value={form.distance} placeholder={String(D)} onChange={(e) => setForm({ ...form, distance: e.target.value })} />
                </Field>
                <Field label="Near-zone fraction" hint="Ground-truth zone split">
                  <Input type="number" step="0.01" min="0.1" max="0.45" value={form.fraction} onChange={(e) => setForm({ ...form, fraction: e.target.value })} />
                </Field>
              </div>
              <Field label="Notes">
                <Input value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} placeholder="Environment, obstacles, calibration state…" />
              </Field>
              <Button variant="primary" icon={Plus} onClick={createRun}>
                Create run
              </Button>
            </div>
          </Card>
          <Card title="Runs" icon={FlaskConical} bodyClass="p-0">
            {!runs.data?.runs.length ? (
              <Empty title="No runs yet" />
            ) : (
              <ul className="divide-y divide-line/70 max-h-80 overflow-auto">
                {runs.data.runs.map((r) => (
                  <li key={r.id}>
                    <button className={cx("w-full text-start px-4 py-2.5 hover:bg-surface-2", runId === r.id && "bg-surface-2")} onClick={() => setRunId(r.id)}>
                      <div className="flex items-center gap-2">
                        <span className="font-medium text-[13px] truncate">{r.name}</span>
                        <Badge tone={r.mode === "simulation" ? "info" : "gold"}>{r.mode}</Badge>
                      </div>
                      <div className="text-[11.5px] text-muted mt-0.5">
                        {formatDateTime(r.created_at, lang)} · {r.metrics.samples} samples · MAE {f(r.metrics.mae_m, 2, " m")}
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>

        <div className="flex flex-col gap-4 min-w-0">
          {!run ? (
            <Card>
              <Empty icon={FlaskConical} title="Create or select a run" />
            </Card>
          ) : (
            <>
              <Card
                title={run.name}
                icon={FlaskConical}
                subtitle={`${run.mode} · A–B = ${run.physical_distance_m} m`}
                actions={
                  <>
                    <Button size="sm" icon={Download} onClick={() => downloadUrl(`/api/evaluation/runs/${run.id}/export.csv`)}>
                      {t("common.export")}
                    </Button>
                    <Button size="sm" variant="ghost" icon={Trash2} onClick={delRun}>
                      {t("common.delete")}
                    </Button>
                  </>
                }
              >
                <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] gap-4">
                  <div>
                    <div className="text-[12.5px] font-medium mb-2">1. Place the transmitter at a measured distance from Station A</div>
                    <div className="flex flex-wrap gap-1.5 mb-3">
                      {suggestions.map((s) => (
                        <Button key={s} size="sm" variant={Number(trueDist) === s ? "primary" : "secondary"} onClick={() => setTrueDist(String(s))}>
                          {s} m
                        </Button>
                      ))}
                    </div>
                    <div className="grid grid-cols-2 gap-3">
                      <Field label="Measured distance from A (m)" hint="Ground truth (tape measure)">
                        <Input type="number" step="0.05" min="0" max={run.physical_distance_m} value={trueDist} onChange={(e) => setTrueDist(e.target.value)} />
                      </Field>
                      <Field label="Samples to record">
                        <Input type="number" min="1" max="200" value={samples} onChange={(e) => setSamples(e.target.value)} />
                      </Field>
                    </div>
                    <div className="mt-3 flex items-center gap-2">
                      {evalCollection && evalCollection.run_id === run.id ? (
                        <>
                          <div className="flex-1">
                            <div className="h-2 rounded bg-surface-3 overflow-hidden">
                              <div className="h-full bg-brand transition-all" style={{ width: `${(evalCollection.count / evalCollection.target) * 100}%` }} />
                            </div>
                            <div className="text-[11.5px] text-muted mt-1 tabular">
                              {evalCollection.count}/{evalCollection.target} at {evalCollection.true_distance_m} m. Samples are recorded on each new detection.
                            </div>
                          </div>
                          <Button size="sm" icon={Square} onClick={() => api.post("/api/evaluation/collect/cancel").then(() => detail.reload())}>
                            {t("common.stop")}
                          </Button>
                        </>
                      ) : (
                        <Button variant="primary" icon={Play} onClick={collect}>
                          2. Record samples
                        </Button>
                      )}
                    </div>
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 content-start">
                    {[
                      ["MAE", f(run.metrics.mae_m, 2, " m")],
                      ["RMSE", f(run.metrics.rmse_m, 2, " m")],
                      ["Bias", f(run.metrics.bias_m, 2, " m")],
                      ["Zone accuracy", pct(run.metrics.zone_accuracy)],
                      ["Estimate rate", pct(run.metrics.estimate_rate)],
                      ["Samples", String(run.metrics.samples)],
                      ["σ RSSI A", f(run.metrics.rssi_a_std, 1, " dB")],
                      ["σ RSSI B", f(run.metrics.rssi_b_std, 1, " dB")],
                      ["Max |error|", f(run.metrics.max_abs_error_m, 2, " m")],
                    ].map(([k, v]) => (
                      <div key={k} className="bg-surface-2 border border-line rounded-[5px] px-3 py-2">
                        <div className="text-[11px] text-muted">{k}</div>
                        <div className="text-[15px] font-semibold tabular">{v}</div>
                      </div>
                    ))}
                  </div>
                </div>
              </Card>

              <div className="grid grid-cols-1 2xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)] gap-4">
                <Card title="Results per position" bodyClass="p-3">
                  {!run.points?.length ? (
                    <Empty title="No samples recorded yet" />
                  ) : (
                    <Table head={["True (m)", "True zone", "n", "Est. mean", "MAE", "RMSE", "Bias", "Zone acc.", "σA", "σB"]}>
                      {run.points.map((p) => (
                        <tr key={p.true_distance_m} className="tabular">
                          <td className="font-medium">{p.true_distance_m}</td>
                          <td>{p.true_zone}</td>
                          <td>{p.samples}</td>
                          <td>{f(p.est_mean_m)}</td>
                          <td>{f(p.mae_m)}</td>
                          <td>{f(p.rmse_m)}</td>
                          <td>{f(p.bias_m)}</td>
                          <td>{pct(p.zone_accuracy)}</td>
                          <td>{f(p.rssi_a_std, 1)}</td>
                          <td>{f(p.rssi_b_std, 1)}</td>
                        </tr>
                      ))}
                    </Table>
                  )}
                </Card>
                <Card title="Estimated vs. measured distance from A" bodyClass="p-2">
                  {scatter.length === 0 ? (
                    <Empty title="No estimates yet" />
                  ) : (
                    <div className="h-64" dir="ltr">
                      <ResponsiveContainer width="100%" height="100%">
                        <ScatterChart margin={{ top: 10, right: 16, bottom: 18, left: -4 }}>
                          <CartesianGrid stroke="var(--line)" strokeDasharray="3 3" />
                          <XAxis type="number" dataKey="x" domain={[0, run.physical_distance_m]} name="Measured" unit=" m" tick={{ fill: "var(--faint)", fontSize: 10.5 }} label={{ value: "Measured (ground truth)", position: "insideBottom", offset: -10, fill: "var(--faint)", fontSize: 11 }} />
                          <YAxis type="number" dataKey="y" domain={[0, run.physical_distance_m]} name="Estimated" unit=" m" tick={{ fill: "var(--faint)", fontSize: 10.5 }} />
                          <ZAxis range={[28, 28]} />
                          <ReferenceLine segment={[{ x: 0, y: 0 }, { x: run.physical_distance_m, y: run.physical_distance_m }]} stroke="var(--gold)" strokeDasharray="4 4" />
                          <Tooltip contentStyle={{ background: "var(--surface)", border: "1px solid var(--line)", fontSize: 12 }} />
                          <Scatter data={scatter} fill="var(--brand)" fillOpacity={0.7} />
                        </ScatterChart>
                      </ResponsiveContainer>
                    </div>
                  )}
                </Card>
              </div>
            </>
          )}

          <Card
            title="Latency trials"
            icon={Timer}
            actions={
              <Button size="sm" icon={Download} onClick={() => downloadUrl("/api/evaluation/latency/export.csv")}>
                {t("common.export")}
              </Button>
            }
          >
            <div className="text-[12px] text-muted mb-3 leading-snug">
              Press the button at the exact moment you perform the physical action. The system stops the timer when it observes the expected state.
            </div>
            {running ? (
              <div className="flex items-center gap-3 rounded-[6px] border border-gold/40 bg-gold-soft px-4 py-3 mb-3">
                <Timer size={18} className="text-gold blink" />
                <div className="flex-1">
                  <div className="font-medium">{running.trial_type.replace("_", " ")} trial running{running.station_id ? ` (${running.station_id})` : ""}</div>
                  <div className="text-[12px] text-muted tabular">{(now - running.started_at).toFixed(1)} s elapsed</div>
                </div>
                <Button size="sm" icon={Square} onClick={() => api.post("/api/evaluation/latency/cancel").then(() => trials.reload())}>
                  {t("common.cancel")}
                </Button>
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3 mb-3">
                <div className="border border-line rounded-[6px] p-3">
                  <div className="font-medium text-[12.5px]">Detection latency</div>
                  <div className="text-[11.5px] text-muted my-1.5">Transmitter is OFF. Press, then power it ON.</div>
                  <Button size="sm" icon={Play} onClick={() => startTrial("detection")}>
                    Power ON now
                  </Button>
                </div>
                <div className="border border-line rounded-[6px] p-3">
                  <div className="font-medium text-[12.5px]">Signal-loss latency</div>
                  <div className="text-[11.5px] text-muted my-1.5">Transmitter is detected. Press, then power it OFF.</div>
                  <Button size="sm" icon={Play} onClick={() => startTrial("signal_loss")}>
                    Power OFF now
                  </Button>
                </div>
                <div className="border border-line rounded-[6px] p-3">
                  <div className="font-medium text-[12.5px]">Reconnection time</div>
                  <div className="flex gap-1.5 my-1.5">
                    <Select value={trialStation} onChange={(e) => setTrialStation(e.target.value)} className="h-7 text-[12px]">
                      {(state?.tracking.stations ?? []).map((s) => (
                        <option key={s.station_id} value={s.station_id}>
                          {s.name}
                        </option>
                      ))}
                    </Select>
                  </div>
                  <Button size="sm" icon={Play} onClick={() => startTrial("reconnection")}>
                    Plug in now
                  </Button>
                </div>
              </div>
            )}
            {(trials.data?.trials ?? []).length > 0 && (
              <Table head={[t("common.time"), t("common.type"), t("common.station"), "Latency", t("common.status"), t("common.mode")]}>
                {trials.data!.trials.slice(0, 20).map((tr) => (
                  <tr key={tr.id}>
                    <td className="font-mono text-[11.5px]">{formatDateTime(tr.started_at, lang)}</td>
                    <td>{tr.trial_type.replace("_", " ")}</td>
                    <td>{tr.station_id ?? "-"}</td>
                    <td className="tabular font-medium">{tr.latency_s != null ? `${tr.latency_s.toFixed(2)} s` : "-"}</td>
                    <td>
                      <Badge tone={tr.status === "completed" ? "ok" : tr.status === "running" ? "gold" : "neutral"}>{tr.status}</Badge>
                    </td>
                    <td>{tr.mode}</td>
                  </tr>
                ))}
              </Table>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
