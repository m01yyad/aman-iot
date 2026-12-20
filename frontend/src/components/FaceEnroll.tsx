import { useEffect, useRef, useState } from "react";
import { CameraOff, ScanFace, ShieldCheck, Trash2 } from "lucide-react";
import { useI18n } from "../i18n";
import { useWebcam } from "../hooks/useWebcam";
import { api } from "../services/api";
import { averageDescriptor, detectFaces, loadFaceApi } from "../services/face";
import type { Child } from "../types";
import { Button, Modal, Notice } from "./ui";
import { useToast } from "./Toast";

const SAMPLES = 5;

/** Register a child's face: 5 webcam samples -> one averaged descriptor (no photo kept). */
export default function FaceEnroll({ child, onClose, onSaved }: { child: Child; onClose: () => void; onSaved: () => void }) {
  const { t } = useI18n();
  const toast = useToast();
  const videoRef = useRef<HTMLVideoElement>(null);
  const { cam, error, start } = useWebcam(videoRef);
  const [models, setModels] = useState<"loading" | "ready" | "error">("loading");
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    start();
    loadFaceApi()
      .then(() => setModels("ready"))
      .catch(() => setModels("error"));
  }, [start]);

  const scan = async () => {
    const video = videoRef.current;
    if (!video) return;
    setBusy(true);
    const samples: Float32Array[] = [];
    try {
      for (let tries = 0; samples.length < SAMPLES && tries < SAMPLES * 4; tries++) {
        setMsg(t("face.sampling", { n: samples.length, total: SAMPLES }));
        const faces = await detectFaces(video);
        if (faces.length === 1) samples.push(faces[0].descriptor);
        else setMsg(faces.length === 0 ? t("face.noFace") : t("face.manyFaces"));
        await new Promise((r) => setTimeout(r, 250));
      }
      if (samples.length < SAMPLES) {
        setMsg(t("face.failed"));
        return;
      }
      await api.put(`/api/children/${child.id}/face`, { descriptor: averageDescriptor(samples), samples: samples.length, consent });
      toast.success(t("face.saved", { name: child.display_name }));
      onSaved();
      onClose();
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    if (!confirm(t("face.deleteConfirm", { name: child.display_name }))) return;
    try {
      await api.del(`/api/children/${child.id}/face`);
      toast.success(t("face.deleted"));
      onSaved();
      onClose();
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const ready = cam === "live" && models === "ready";

  return (
    <Modal
      open
      onClose={onClose}
      title={`${t("face.scanTitle")} · ${child.display_name}`}
      footer={
        <>
          {child.has_face && (
            <Button variant="ghost" icon={Trash2} onClick={remove} disabled={busy}>
              {t("face.delete")}
            </Button>
          )}
          <span className="flex-1" />
          <Button variant="ghost" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button variant="primary" icon={ScanFace} onClick={scan} disabled={!ready || !consent || busy}>
            {busy ? t("face.scanning") : child.has_face ? t("face.rescan") : t("face.scan")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <div className="relative bg-black aspect-video w-full overflow-hidden rounded-md">
          <video ref={videoRef} playsInline muted className="w-full h-full object-contain" />
          {cam !== "live" && (
            <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 text-center p-4 text-[#b9cbd3] text-[13px]">
              <CameraOff size={26} className="text-[#5f7480]" />
              {cam === "error" ? error : t("common.loading")}
            </div>
          )}
          {cam === "live" && (
            <div className="absolute bottom-2 start-2 end-2 bg-black/60 text-white text-[12px] rounded px-2 py-1">
              {models === "loading" ? t("face.loadingModels") : models === "error" ? t("face.modelsError") : msg ?? t("face.lookHint")}
            </div>
          )}
        </div>
        <label className="flex items-start gap-2 text-[12.5px] cursor-pointer">
          <input type="checkbox" className="mt-0.5" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
          <span>{t("face.consent")}</span>
        </label>
        <Notice tone="gold" icon={ShieldCheck}>
          {t("face.privacy")}
        </Notice>
      </div>
    </Modal>
  );
}
