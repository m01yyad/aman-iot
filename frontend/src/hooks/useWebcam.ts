import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { useI18n } from "../i18n";

export type CamState = "idle" | "starting" | "live" | "error";

/** Start/stop the laptop webcam into a <video>. The stream is released on unmount. */
export function useWebcam(videoRef: RefObject<HTMLVideoElement | null>) {
  const { t } = useI18n();
  const streamRef = useRef<MediaStream | null>(null);
  const [cam, setCam] = useState<CamState>("idle");
  const [error, setError] = useState<string | null>(null);

  const stop = useCallback(() => {
    streamRef.current?.getTracks().forEach((tr) => tr.stop());
    streamRef.current = null;
    if (videoRef.current) videoRef.current.srcObject = null;
    setCam("idle");
  }, [videoRef]);

  const start = useCallback(
    async (deviceId?: string) => {
      setError(null);
      if (!navigator.mediaDevices?.getUserMedia) {
        setCam("error");
        setError("This browser does not support camera access (getUserMedia). Use a recent Edge or Chrome.");
        return;
      }
      setCam("starting");
      try {
        const size = { width: { ideal: 1280 }, height: { ideal: 720 } };
        const stream = await navigator.mediaDevices.getUserMedia({
          video: deviceId ? { deviceId: { exact: deviceId }, ...size } : size,
          audio: false,
        });
        streamRef.current = stream;
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          await videoRef.current.play().catch(() => undefined);
        }
        stream.getVideoTracks()[0]?.addEventListener("ended", () => setCam("idle"));
        setCam("live");
      } catch (e) {
        const err = e as DOMException;
        setCam("error");
        if (err.name === "NotAllowedError" || err.name === "SecurityError") setError(t("camera.denied"));
        else if (err.name === "NotFoundError" || err.name === "OverconstrainedError") setError(t("camera.unavailable"));
        else if (err.name === "NotReadableError" || err.name === "AbortError") setError(t("camera.inUse"));
        else setError(`${err.name}: ${err.message}`);
      }
    },
    [t, videoRef],
  );

  useEffect(() => () => streamRef.current?.getTracks().forEach((tr) => tr.stop()), []);

  return { cam, error, start, stop };
}
