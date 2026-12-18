import { useEffect } from "react";
import { BellRing, LocateFixed, X } from "lucide-react";
import { useI18n } from "../i18n";
import { useLive } from "../hooks/useLive";
import { usePrefs } from "../hooks/usePrefs";
import { formatTime } from "../services/format";
import { Button } from "./ui";

let audioCtx: AudioContext | null = null;

/** Short two-tone alert generated with Web Audio (no audio files, works offline). */
export function playAlertTone() {
  try {
    audioCtx = audioCtx ?? new AudioContext();
    const ctx = audioCtx;
    const now = ctx.currentTime;
    [0, 0.32, 0.64].forEach((offset, i) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = i % 2 === 0 ? 880 : 660;
      gain.gain.setValueAtTime(0.0001, now + offset);
      gain.gain.exponentialRampToValueAtTime(0.25, now + offset + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + offset + 0.26);
      osc.connect(gain).connect(ctx.destination);
      osc.start(now + offset);
      osc.stop(now + offset + 0.28);
    });
  } catch {
    /* audio unavailable */
  }
}

/** Prominent notifications for missing-child detections. */
export function AlertCenter() {
  const { alerts, dismissAlert, requestFocus } = useLive();
  const { t, lang } = useI18n();
  const prominent = alerts.filter((a) => a.prominent);

  useEffect(() => {
    if (!prominent.length) return;
    const timer = window.setTimeout(() => prominent.slice(3).forEach(dismissAlert), 100);
    return () => window.clearTimeout(timer);
  }, [prominent, dismissAlert]);

  if (!prominent.length) return null;
  return (
    <div className="fixed top-16 start-1/2 -translate-x-1/2 z-50 flex flex-col gap-2 w-[min(560px,calc(100vw-2rem))]">
      {prominent.slice(0, 3).map((a, i) => (
        <div key={`${a.ts}-${i}`} role="alert" className="slide-in bg-surface border-2 border-danger rounded-md shadow-2xl overflow-hidden">
          <div className="bg-danger text-white px-4 h-9 flex items-center gap-2 text-[12.5px] font-semibold tracking-wide">
            <BellRing size={15} className="blink" />
            {t("alert.detected").toUpperCase()}
            <span className="ms-auto font-mono font-normal opacity-90">{formatTime(a.ts, lang)}</span>
          </div>
          <div className="px-4 py-3 flex items-start gap-3">
            <div className="flex-1 min-w-0">
              <div className="font-semibold text-[14px]">
                {a.child_name} <span className="text-muted font-normal">· {a.child_code}</span>
              </div>
              <div className="text-[12.5px] text-muted mt-0.5">{a.message}</div>
              {a.mode === "simulation" && <div className="text-[11.5px] text-info mt-1">{t("mode.simulation")}</div>}
            </div>
            <div className="flex flex-col gap-1.5 shrink-0">
              {a.position?.x != null && (
                <Button
                  size="sm"
                  variant="primary"
                  icon={LocateFixed}
                  onClick={() => {
                    requestFocus(a.position!.x!, a.position!.y!);
                    if (!location.hash.includes("tracking") && !location.hash.includes("overview") && location.hash) location.hash = "/tracking";
                  }}
                >
                  {t("alert.focus")}
                </Button>
              )}
              <Button size="sm" variant="ghost" icon={X} onClick={() => dismissAlert(a)}>
                {t("alert.dismiss")}
              </Button>
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

/** Hook used by the root to play a sound for prominent alerts (respects mute). */
export function useAlertSound() {
  const { muted } = usePrefs();
  return (prominent: boolean) => {
    if (prominent && !muted) playAlertTone();
  };
}
