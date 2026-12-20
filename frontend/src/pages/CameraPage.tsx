import { useCallback, useEffect, useRef, useState } from "react";
import { Camera, CameraOff, Eye, Expand, MapPin, Play, ScanFace, ShieldCheck, Square, Video } from "lucide-react";
import { useI18n } from "../i18n";
import { useLive } from "../hooks/useLive";
import { useFetch } from "../hooks/useData";
import { useWebcam } from "../hooks/useWebcam";
import { api } from "../services/api";
import { formatTime } from "../services/format";
import { CAMERAS, detectFaces, getSelectedCamera, getThreshold, loadFaceApi, nearestFace, saveThreshold, setSelectedCamera, type CameraId, type RegisteredFace } from "../services/face";
import type { ActivityEvent } from "../types";
import { Badge, Button, Card, Empty, Field, Notice, PageHeader, Select, StatusDot, Toggle, cx } from "../components/ui";
import { useToast } from "../components/Toast";
import { useZoneLabel } from "../components/Panels";

const SCAN_INTERVAL_MS = 400;
const REPORT_EVERY_S = 15; // log the same child at most every 15 s

interface Box {
  x: number;
  y: number;
  width: number;
  height: number;
  label: string;
  match: boolean;
}

export default function CameraPage() {
  const { t, lang } = useI18n();
  const toast = useToast();
  const { state, activity } = useLive();
  const zoneLabel = useZoneLabel();
  const faces = useFetch<RegisteredFace[]>("/api/faces");
  const videoRef = useRef<HTMLVideoElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const { cam, error, start, stop } = useWebcam(videoRef);
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [deviceId, setDeviceId] = useState<string>("");
  const [camera, setCamera] = useState<CameraId>(getSelectedCamera);
  const [recognize, setRecognize] = useState(true);
  const [threshold, setThreshold] = useState(getThreshold);
  const [models, setModels] = useState<"idle" | "loading" | "ready" | "error">("idle");
  const [boxes, setBoxes] = useState<Box[]>([]);
  const [videoSize, setVideoSize] = useState({ w: 1280, h: 720 });
  const [now, setNow] = useState(Date.now() / 1000);
  const lastReport = useRef<Record<string, number>>({});
  const ui = useRef({ t, toast });
  ui.current = { t, toast };

  const refreshDevices = useCallback(async () => {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    const all = await navigator.mediaDevices.enumerateDevices();
    setDevices(all.filter((d) => d.kind === "videoinput"));
  }, []);

  useEffect(() => {
    refreshDevices();
    navigator.mediaDevices?.addEventListener?.("devicechange", refreshDevices);
    const id = window.setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => {
      navigator.mediaDevices?.removeEventListener?.("devicechange", refreshDevices);
      window.clearInterval(id);
    };
  }, [refreshDevices]);

  useEffect(() => {
    if (cam === "live") refreshDevices();
  }, [cam, refreshDevices]);

  const pickCamera = (id: CameraId) => {
    setCamera(id);
    setSelectedCamera(id);
    lastReport.current = {}; // a new camera position reports immediately
  };

  // Load the models once the camera is on with recognition enabled.
  useEffect(() => {
    if (cam !== "live" || !recognize || models !== "idle") return;
    setModels("loading");
    loadFaceApi()
      .then(() => setModels("ready"))
      .catch(() => setModels("error"));
  }, [cam, recognize, models]);

  // Detection loop: detect faces, match against registered descriptors, report sightings.
  const registered = faces.data;
  useEffect(() => {
    if (cam !== "live" || !recognize || models !== "ready") {
      setBoxes([]);
      return;
    }
    let alive = true;
    let timer = 0;
    const tick = async () => {
      const video = videoRef.current;
      if (!alive) return;
      if (!video || video.readyState < 2) {
        timer = window.setTimeout(tick, SCAN_INTERVAL_MS);
        return;
      }
      const { t, toast } = ui.current;
      try {
        const found = await detectFaces(video);
        if (!alive) return;
        setVideoSize({ w: video.videoWidth || 1280, h: video.videoHeight || 720 });
        const next: Box[] = [];
        for (const f of found) {
          const near = nearestFace(f.descriptor, registered ?? []);
          const m = near && near.distance < threshold ? near : null;
          const dist = near ? ` (${near.distance.toFixed(2)})` : "";
          next.push({ ...f.box, label: (m ? m.face.display_name : t("face.unknown")) + dist, match: !!m });
          if (!m) continue;
          const key = String(m.face.child_id);
          const nowS = Date.now() / 1000;
          if (nowS - (lastReport.current[key] ?? 0) < REPORT_EVERY_S) continue;
          lastReport.current[key] = nowS;
          api
            .post("/api/camera/sightings", { child_id: m.face.child_id, camera, distance: m.distance })
            .then(() => toast.success(t("face.seenOn", { name: m.face.display_name, cam: camera })))
            .catch((e: Error) => toast.error(e.message));
        }
        setBoxes(next);
      } catch {
        /* a single failed frame is ignored */
      }
      if (alive) timer = window.setTimeout(tick, SCAN_INTERVAL_MS);
    };
    tick();
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [cam, recognize, models, registered, camera, threshold]);

  const expand = () => {
    if (document.fullscreenElement) document.exitFullscreen();
    else boxRef.current?.requestFullscreen?.();
  };

  const snap = state?.tracking;
  const camInfo = CAMERAS.find((c) => c.id === camera) ?? CAMERAS[0];
  const childNearCam =
    snap?.detected &&
    ((camInfo.stationIdx === 0 && (snap.zone === "near_a" || snap.zone === "coverage_a")) ||
      (camInfo.stationIdx === 1 && (snap.zone === "near_b" || snap.zone === "coverage_b")) ||
      (camInfo.stationIdx === 2 && (snap.zone === "near_c" || snap.zone === "coverage_c")));
  const sightings = activity.filter((e: ActivityEvent) => e.event_type === "camera_sighting").slice(0, 8);
  const count = registered?.length ?? 0;

  const scanStatus = !recognize
    ? t("face.off")
    : models === "loading"
      ? t("face.loadingModels")
      : models === "error"
        ? t("face.modelsError")
        : count === 0
          ? t("face.noneRegistered")
          : t("face.scanningFor", { n: count });

  const camName = (id: CameraId) => t("face.cameraName", { cam: id });
  const startCam = () => start(deviceId || undefined);

  return (
    <div className="p-4 xl:p-5 max-w-[1400px]">
      <PageHeader title={t("camera.title")} subtitle={t("camera.subtitle")} />

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 mb-4" role="radiogroup" aria-label={t("face.chooseCamera")}>
        {CAMERAS.map((c) => (
          <button
            key={c.id}
            type="button"
            role="radio"
            aria-checked={camera === c.id}
            onClick={() => pickCamera(c.id)}
            className={cx(
              "flex items-center gap-3 rounded-md border px-3 py-2.5 text-start transition-colors",
              camera === c.id ? "border-brand bg-brand-soft" : "border-line bg-surface hover:bg-surface-2",
            )}
          >
            <span className={cx("grid place-items-center w-9 h-9 rounded-md", camera === c.id ? "bg-brand text-white" : "bg-surface-2 text-muted")}>
              <Video size={17} />
            </span>
            <span className="flex flex-col">
              <span className="font-semibold text-[13.5px]">{camName(c.id)}</span>
              <span className="text-muted text-[12px]">{c.place}</span>
            </span>
          </button>
        ))}
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_340px] gap-4">
        <Card
          title={
            <span className="inline-flex items-center gap-2">
              <Video size={15} className="text-muted" />
              {camName(camera)}
              {cam === "live" && (
                <Badge tone="danger" dot>
                  LIVE · not recorded
                </Badge>
              )}
            </span>
          }
          actions={
            <>
              {cam !== "live" ? (
                <Button size="sm" variant="primary" icon={Play} onClick={startCam} disabled={cam === "starting"}>
                  {cam === "starting" ? t("common.loading") : t("camera.start")}
                </Button>
              ) : (
                <Button size="sm" icon={Square} onClick={stop}>
                  {t("camera.stop")}
                </Button>
              )}
              <Button size="sm" variant="ghost" icon={Expand} onClick={expand} disabled={cam !== "live"}>
                {t("camera.expand")}
              </Button>
            </>
          }
          bodyClass="p-0"
        >
          <div ref={boxRef} className="relative bg-black aspect-video w-full overflow-hidden rounded-b-md">
            <video ref={videoRef} playsInline muted className="w-full h-full object-contain" />
            {cam === "live" && boxes.length > 0 && (
              <svg className="absolute inset-0 w-full h-full pointer-events-none" viewBox={`0 0 ${videoSize.w} ${videoSize.h}`} preserveAspectRatio="xMidYMid meet">
                {boxes.map((b, i) => {
                  const color = b.match ? "#22c55e" : "#94a3b8";
                  const labelY = b.y > 40 ? b.y - 36 : b.y + b.height + 6;
                  return (
                    <g key={i}>
                      <rect x={b.x} y={b.y} width={b.width} height={b.height} fill="none" stroke={color} strokeWidth={4} rx={6} />
                      <rect x={b.x} y={labelY} width={Math.max(b.width, b.label.length * 13 + 24)} height={30} fill={color} rx={4} />
                      <text x={b.x + 10} y={labelY + 22} fill="#0f172a" fontSize={20} fontWeight={700}>
                        {b.label}
                      </text>
                    </g>
                  );
                })}
              </svg>
            )}
            {cam !== "live" && (
              <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 text-center p-6">
                <CameraOff size={30} className="text-[#5f7480]" />
                <div className="text-[#b9cbd3] text-[13px]">{cam === "error" ? error : t("camera.off")}</div>
                {cam === "error" && (
                  <Button size="sm" variant="secondary" onClick={startCam}>
                    Retry
                  </Button>
                )}
              </div>
            )}
            {cam === "live" && (
              <>
                <div className="absolute top-3 start-3 bg-black/55 text-white text-[12px] rounded px-2 py-1 flex items-center gap-2">
                  <StatusDot tone="danger" pulse /> {camName(camera)} · {camInfo.place} · <span className="font-mono">{formatTime(now, lang)}</span>
                </div>
                <div className="absolute top-3 end-3 bg-black/55 text-white text-[12px] rounded px-2 py-1 flex items-center gap-1.5">
                  <ScanFace size={13} /> {scanStatus}
                </div>
                {snap && (
                  <div className="absolute bottom-3 start-3 bg-black/55 text-white text-[12px] rounded px-2 py-1">
                    BLE · {snap.child_id}: {t(`status.${snap.status}` as never)}
                    {snap.detected && ` · ${zoneLabel(snap.zone, snap)}`}
                  </div>
                )}
              </>
            )}
          </div>
        </Card>

        <div className="flex flex-col gap-4">
          <Card title={t("face.title")} icon={ScanFace}>
            <div className="flex flex-col gap-3">
              <Toggle checked={recognize} onChange={setRecognize} label={t("face.enable")} />
              <div className="text-[12.5px] text-muted">{scanStatus}</div>
              <Field label={t("face.threshold", { v: threshold.toFixed(2) })} hint={t("face.thresholdHint")}>
                <input
                  type="range"
                  min={0.35}
                  max={0.65}
                  step={0.01}
                  value={threshold}
                  onChange={(e) => {
                    const v = Number(e.target.value);
                    setThreshold(v);
                    saveThreshold(v);
                  }}
                  className="w-full accent-[var(--brand)]"
                />
              </Field>
              {registered && count === 0 && (
                <Notice tone="info" icon={ScanFace}>
                  {t("face.registerHint")}{" "}
                  <a href="#/children" className="underline font-medium">
                    {t("nav.children")}
                  </a>
                </Notice>
              )}
              {childNearCam && (
                <Notice tone="danger" icon={MapPin}>
                  {t("face.bleNearCam")}
                </Notice>
              )}
            </div>
          </Card>

          <Card title={t("face.sightings")} icon={Eye} bodyClass="p-0">
            {sightings.length === 0 ? (
              <Empty icon={Eye} title={t("face.noSightings")} />
            ) : (
              <ul className="divide-y divide-line">
                {sightings.map((e, i) => (
                  <li key={e.id ?? i} className="px-4 py-2.5 flex items-center gap-2 text-[12.5px]">
                    <StatusDot tone="ok" />
                    <span className="flex-1">{e.message}</span>
                    <span className="font-mono text-muted text-[11.5px]">{formatTime(e.ts, lang)}</span>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card title={t("camera.device")} icon={Camera}>
            <div className="flex items-center gap-2 mb-3 text-[12.5px]">
              <StatusDot tone={devices.length ? "ok" : "warn"} />
              {devices.length ? `${t("camera.available")} (${devices.length})` : t("camera.unavailable")}
            </div>
            <Field label={t("camera.device")} hint={t("face.sharedWebcam")}>
              <Select value={deviceId} onChange={(e) => setDeviceId(e.target.value)} disabled={cam === "live"}>
                <option value="">Default camera</option>
                {devices.map((d, i) => (
                  <option key={d.deviceId || i} value={d.deviceId}>
                    {d.label || `Camera ${i + 1}`}
                  </option>
                ))}
              </Select>
            </Field>
          </Card>

          <Notice tone="gold" icon={ShieldCheck}>
            {t("camera.privacy")}
          </Notice>
        </div>
      </div>
    </div>
  );
}
