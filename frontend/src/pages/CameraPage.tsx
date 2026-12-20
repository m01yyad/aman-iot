import { useCallback, useEffect, useRef, useState } from "react";
import { Camera, CameraOff, Expand, MapPin, Play, ShieldCheck, Square, Video } from "lucide-react";
import { useI18n } from "../i18n";
import { useLive } from "../hooks/useLive";
import { useFetch } from "../hooks/useData";
import { api } from "../services/api";
import { formatTime } from "../services/format";
import type { RuntimeSettings } from "../types";
import { Badge, Button, Card, Field, Input, Notice, PageHeader, Select, StatusDot } from "../components/ui";
import { useToast } from "../components/Toast";
import { useZoneLabel } from "../components/Panels";

type CamState = "idle" | "starting" | "live" | "error";

export default function CameraPage() {
  const { t, lang } = useI18n();
  const toast = useToast();
  const { state } = useLive();
  const zoneLabel = useZoneLabel();
  const settings = useFetch<{ settings: RuntimeSettings }>("/api/settings");
  const videoRef = useRef<HTMLVideoElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const [cam, setCam] = useState<CamState>("idle");
  const [error, setError] = useState<string | null>(null);
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [deviceId, setDeviceId] = useState<string>("");
  const [zone, setZone] = useState<string>("");
  const [now, setNow] = useState(Date.now() / 1000);

  useEffect(() => {
    if (settings.data) setZone(settings.data.settings.camera_zone);
  }, [settings.data]);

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
      streamRef.current?.getTracks().forEach((tr) => tr.stop()); // release camera when leaving the page
    };
  }, [refreshDevices]);

  const start = async () => {
    setError(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setCam("error");
      setError("This browser does not support camera access (getUserMedia). Use a recent Edge or Chrome.");
      return;
    }
    setCam("starting");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: deviceId ? { deviceId: { exact: deviceId }, width: { ideal: 1280 }, height: { ideal: 720 } } : { width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: false,
      });
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play().catch(() => undefined);
      }
      stream.getVideoTracks()[0]?.addEventListener("ended", () => setCam("idle"));
      setCam("live");
      refreshDevices();
    } catch (e) {
      const err = e as DOMException;
      setCam("error");
      if (err.name === "NotAllowedError" || err.name === "SecurityError") setError(t("camera.denied"));
      else if (err.name === "NotFoundError" || err.name === "OverconstrainedError") setError(t("camera.unavailable"));
      else if (err.name === "NotReadableError" || err.name === "AbortError") setError(t("camera.inUse"));
      else setError(`${err.name}: ${err.message}`);
    }
  };

  const stop = () => {
    streamRef.current?.getTracks().forEach((tr) => tr.stop());
    streamRef.current = null;
    if (videoRef.current) videoRef.current.srcObject = null;
    setCam("idle");
  };

  const expand = () => {
    if (document.fullscreenElement) document.exitFullscreen();
    else boxRef.current?.requestFullscreen?.();
  };

  const saveZone = async () => {
    try {
      await api.put("/api/settings", { camera_zone: zone });
      toast.success("Camera zone saved");
      settings.reload();
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const snap = state?.tracking;
  const stations = snap?.stations ?? [];
  const zoneOptions = [
    ...stations.map((s) => `${s.name} - ${s.station_id === snap?.pair[0] ? "Gate 1" : s.station_id === snap?.pair[1] ? "Gate 2" : "Zone"}`),
    "Between stations - Courtyard",
  ];
  const camStationIdx = stations.findIndex((s) => zone.startsWith(s.name));
  const childNearCam =
    snap?.detected &&
    camStationIdx >= 0 &&
    ((camStationIdx === 0 && (snap.zone === "near_a" || snap.zone === "coverage_a")) ||
      (camStationIdx === 1 && (snap.zone === "near_b" || snap.zone === "coverage_b")) ||
      (camStationIdx === 2 && (snap.zone === "near_c" || snap.zone === "coverage_c")));

  return (
    <div className="p-4 xl:p-5 max-w-[1400px]">
      <PageHeader title={t("camera.title")} subtitle={t("camera.subtitle")} />
      <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_340px] gap-4">
        <Card
          title={
            <span className="inline-flex items-center gap-2">
              <Video size={15} className="text-muted" />
              {zone || t("camera.zone")}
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
                <Button size="sm" variant="primary" icon={Play} onClick={start} disabled={cam === "starting"}>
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
            {cam !== "live" && (
              <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 text-center p-6">
                <CameraOff size={30} className="text-[#5f7480]" />
                <div className="text-[#b9cbd3] text-[13px]">{cam === "error" ? error : t("camera.off")}</div>
                {cam === "error" && (
                  <Button size="sm" variant="secondary" onClick={start}>
                    Retry
                  </Button>
                )}
              </div>
            )}
            {cam === "live" && (
              <>
                <div className="absolute top-3 start-3 bg-black/55 text-white text-[12px] rounded px-2 py-1 flex items-center gap-2">
                  <StatusDot tone="danger" pulse /> {zone} · <span className="font-mono">{formatTime(now, lang)}</span>
                </div>
                {snap && (
                  <div className="absolute bottom-3 start-3 bg-black/55 text-white text-[12px] rounded px-2 py-1">
                    {snap.child_id}: {t(`status.${snap.status}` as never)}
                    {snap.detected && ` · ${zoneLabel(snap.zone, snap)}`}
                  </div>
                )}
              </>
            )}
          </div>
        </Card>

        <div className="flex flex-col gap-4">
          <Card title={t("camera.device")} icon={Camera}>
            <div className="flex items-center gap-2 mb-3 text-[12.5px]">
              <StatusDot tone={devices.length ? "ok" : "warn"} />
              {devices.length ? `${t("camera.available")} (${devices.length})` : t("camera.unavailable")}
            </div>
            <Field label={t("camera.device")} hint="Device names appear after permission is granted.">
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
          <Card title={t("camera.zone")} icon={MapPin}>
            <div className="flex flex-col gap-2.5">
              <Select value={zoneOptions.includes(zone) ? zone : ""} onChange={(e) => e.target.value && setZone(e.target.value)}>
                <option value="">Custom…</option>
                {zoneOptions.map((z) => (
                  <option key={z} value={z}>
                    {z}
                  </option>
                ))}
              </Select>
              <Input value={zone} onChange={(e) => setZone(e.target.value)} maxLength={80} />
              <Button size="sm" variant="primary" onClick={saveZone} disabled={zone === settings.data?.settings.camera_zone}>
                {t("common.save")}
              </Button>
              {childNearCam && (
                <Notice tone="danger" icon={MapPin}>
                  The tracked beacon is currently estimated in this camera's zone. Verify visually.
                </Notice>
              )}
            </div>
          </Card>
          <Notice tone="gold" icon={ShieldCheck}>
            {t("camera.privacy")} BLE localization keeps working with the camera off.
          </Notice>
        </div>
      </div>
    </div>
  );
}
