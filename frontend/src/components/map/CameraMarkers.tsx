import { useEffect, useState } from "react";
import { useLive } from "../../hooks/useLive";
import { useI18n } from "../../i18n";
import { formatTime } from "../../services/format";
import { CAMERAS, setSelectedCamera } from "../../services/face";
import type { ActivityEvent } from "../../types";

const RECENT_S = 60; // a sighting highlights its camera for one minute

/** Camera A/B/C markers on the map; a recent face sighting lights its camera up. */
export function CameraMarkers({ showLabel, disabled }: { showLabel: boolean; disabled?: boolean }) {
  const { activity, serverOffset } = useLive();
  const { t, lang } = useI18n();
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now() / 1000), 5000);
    return () => window.clearInterval(id);
  }, []);

  const latest: Record<string, ActivityEvent> = {};
  for (const e of activity) {
    const camId = e.event_type === "camera_sighting" ? (e.details?.camera as string | undefined) : undefined;
    if (camId && !latest[camId] && now + serverOffset - e.ts < RECENT_S) latest[camId] = e;
  }

  return (
    <g>
      {CAMERAS.map((c) => {
        const seen = latest[c.id];
        const color = seen ? "var(--danger)" : "var(--muted)";
        const open = () => {
          if (disabled) return;
          setSelectedCamera(c.id);
          location.hash = "/camera";
        };
        return (
          <g
            key={c.id}
            transform={`translate(${c.x} ${c.y})`}
            onClick={open}
            style={{ cursor: disabled ? "default" : "pointer" }}
            role="button"
            aria-label={t("face.cameraName", { cam: c.id })}
          >
            <title>{`${t("face.cameraName", { cam: c.id })} · ${c.place}`}</title>
            {seen && <circle r={26} fill="none" stroke="var(--danger)" strokeWidth={2.5} className="child-pulse" />}
            <rect x={-16} y={-12} width={32} height={24} rx={6} fill="var(--surface)" stroke={color} strokeWidth={1.8} strokeDasharray={seen ? undefined : "3 2"} />
            {/* camera glyph */}
            <g stroke={color} strokeWidth={1.6} fill="none" strokeLinejoin="round">
              <rect x={-9} y={-6} width={13} height={12} rx={2} />
              <path d="M4 -2 L10 -5 L10 5 L4 2 Z" />
            </g>
            {showLabel && (
              <text y={26} textAnchor="middle" fontSize={11} fontWeight={600} fill={seen ? "var(--danger)" : "var(--muted)"}>
                {t("face.cameraName", { cam: c.id })}
              </text>
            )}
            {seen && (
              <g transform="translate(0 -24)">
                <rect x={-90} y={-20} width={180} height={20} rx={4} fill="var(--danger)" />
                <text y={-6} textAnchor="middle" fontSize={11} fontWeight={600} fill="#fff">
                  {`${String(seen.details?.display_name ?? "")} · ${formatTime(seen.ts, lang)}`}
                </text>
              </g>
            )}
          </g>
        );
      })}
    </g>
  );
}
