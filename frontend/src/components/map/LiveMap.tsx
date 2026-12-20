import { useCallback, useEffect, useMemo, useRef, useState, type PointerEvent as RPointerEvent } from "react";
import {
  Baby,
  Crosshair,
  Eye,
  Layers,
  LocateFixed,
  Maximize2,
  Minimize2,
  Move,
  RotateCcw,
  Save,
  TriangleAlert,
  X,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { FloorPlan, MAP_H, MAP_W } from "./FloorPlan";
import { CameraMarkers } from "./CameraMarkers";
import { useI18n } from "../../i18n";
import { useLive } from "../../hooks/useLive";
import { usePrefs, type MapLayers } from "../../hooks/usePrefs";
import { api } from "../../services/api";
import { formatAgo, formatTime, rssiStrength } from "../../services/format";
import type { EstimateView, SimulationState, StationView, TrackingSnapshot } from "../../types";
import { Badge, Button, IconButton, Input, Toggle, cx, statusTone } from "../ui";
import { useToast } from "../Toast";

const STATION_COLORS = ["var(--brand)", "var(--gold)", "#a78bfa", "var(--info)"];

export function stationColor(stations: { station_id: string }[], id: string): string {
  const i = stations.findIndex((s) => s.station_id === id);
  return STATION_COLORS[(i < 0 ? 0 : i) % STATION_COLORS.length];
}

interface View {
  k: number;
  tx: number;
  ty: number;
}
const IDENTITY: View = { k: 1, tx: 0, ty: 0 };

const ease = (t: number) => 1 - Math.pow(1 - t, 3);

/** Smoothly animates a point towards its target (no invented data: only the display tweens). */
function useTweenPoint(target: { x: number; y: number } | null, duration = 900) {
  const [pt, setPt] = useState(target);
  const from = useRef(target);
  const cur = useRef(target);
  useEffect(() => {
    if (!target) {
      setPt(null);
      cur.current = null;
      return;
    }
    if (!cur.current) {
      cur.current = target;
      setPt(target);
      return;
    }
    from.current = cur.current;
    const start = performance.now();
    let raf = 0;
    const step = (now: number) => {
      const t = Math.min(1, (now - start) / duration);
      const e = ease(t);
      const p = { x: from.current!.x + (target.x - from.current!.x) * e, y: from.current!.y + (target.y - from.current!.y) * e };
      cur.current = p;
      setPt(p);
      if (t < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [target?.x, target?.y]); // eslint-disable-line react-hooks/exhaustive-deps
  return pt;
}

function StationMarker({
  s,
  color,
  showLabel,
  editing,
  highlight,
  onPointerDown,
  t,
}: {
  s: StationView;
  color: string;
  showLabel: boolean;
  editing: boolean;
  highlight: boolean;
  onPointerDown?: (e: RPointerEvent<SVGGElement>) => void;
  t: ReturnType<typeof useI18n>["t"];
}) {
  const statusColor = s.online ? "var(--brand)" : s.link_state === "error" || s.link_state === "silent" ? "var(--warn)" : "var(--danger)";
  const receiving = s.online && s.freshness === "fresh";
  return (
    <g transform={`translate(${s.map_x} ${s.map_y})`} onPointerDown={onPointerDown} style={{ cursor: editing ? "grab" : "default" }}>
      {highlight && (
        <circle r={34} fill="none" stroke="var(--danger)" strokeWidth={2.5} className="blink">
          <title>Detected by this station</title>
        </circle>
      )}
      {editing && <circle r={30} fill="none" stroke="var(--gold)" strokeWidth={1.5} strokeDasharray="4 4" />}
      <rect x={-17} y={-17} width={34} height={34} rx={7} fill="var(--surface)" stroke={color} strokeWidth={2} />
      {/* custom radio-tower glyph */}
      <g stroke={receiving ? color : "var(--muted)"} strokeWidth={1.8} fill="none" strokeLinecap="round" strokeLinejoin="round">
        <path d="M0 -4 L-5 10 M0 -4 L5 10 M-3.3 5 L3.3 5" />
        <circle cx={0} cy={-6} r={2.2} fill={receiving ? color : "var(--muted)"} stroke="none" />
        <path d="M-6 -11 A8 8 0 0 0 -6 -1" opacity={receiving ? 1 : 0.5} />
        <path d="M6 -11 A8 8 0 0 1 6 -1" opacity={receiving ? 1 : 0.5} />
      </g>
      <circle cx={13} cy={-13} r={4.5} fill={statusColor} stroke="var(--surface)" strokeWidth={2} />
      {showLabel && (
        <g transform="translate(0 32)">
          <text textAnchor="middle" fontSize={12.5} fontWeight={600} fill="var(--ink)" style={{ paintOrder: "stroke" }} stroke="var(--map-floor)" strokeWidth={4}>
            {s.name}
          </text>
          <text y={15} textAnchor="middle" fontSize={11} fill={s.online ? "var(--muted)" : "var(--danger)"} style={{ paintOrder: "stroke" }} stroke="var(--map-floor)" strokeWidth={4} className="tabular">
            {s.online
              ? s.raw_rssi !== null && s.freshness !== "none"
                ? `${s.raw_rssi} dBm${s.freshness !== "fresh" ? ` · ${t(`fresh.${s.freshness}` as never)}` : ""}`
                : t("link.online")
              : t(`link.${s.link_state}` as never)}
          </text>
        </g>
      )}
    </g>
  );
}

function SignalWaves({ s, color, active }: { s: StationView; color: string; active: boolean }) {
  if (!s.online) return null;
  return (
    <g transform={`translate(${s.map_x} ${s.map_y})`} pointerEvents="none">
      {[0, 0.85, 1.7].map((d) => (
        <circle key={d} r={78} fill="none" stroke={active ? color : "var(--faint)"} strokeWidth={1.4} className="signal-wave" style={{ animationDelay: `${d}s` }} />
      ))}
    </g>
  );
}

export function LiveMap({
  snapshot,
  simulation,
  height = "100%",
  highlightStation,
  className,
}: {
  snapshot: TrackingSnapshot | null;
  simulation: SimulationState | null;
  height?: number | string;
  highlightStation?: string | null;
  className?: string;
}) {
  const { t, lang } = useI18n();
  const { layers, setLayer } = usePrefs();
  const { focus, mode } = useLive();
  const toast = useToast();
  const svgRef = useRef<SVGSVGElement>(null);
  const wrapRef = useRef<HTMLDivElement>(null);
  const [view, setView] = useState<View>(IDENTITY);
  const [fullscreen, setFullscreen] = useState(false);
  const [showLayers, setShowLayers] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<Record<string, { x: number; y: number }>>({});
  const [distanceDraft, setDistanceDraft] = useState<string>("");
  const [simDrag, setSimDrag] = useState<{ x: number; y: number } | null>(null);
  const drag = useRef<{ kind: "pan" | "station" | "sim"; id?: string; startX: number; startY: number; view: View; moved: boolean } | null>(null);
  const lastSimSend = useRef(0);

  const stations = useMemo(() => {
    const list = snapshot?.stations ?? [];
    return list.map((s) => (draft[s.station_id] ? { ...s, map_x: draft[s.station_id].x, map_y: draft[s.station_id].y } : s));
  }, [snapshot?.stations, draft]);

  const pair = snapshot?.pair ?? [];
  const A = stations.find((s) => s.station_id === pair[0]);
  const B = stations.find((s) => s.station_id === pair[1]);
  const D = snapshot?.physical_distance_m ?? 4;
  const span = A && B ? Math.hypot(B.map_x - A.map_x, B.map_y - A.map_y) : 600;
  const upm = span / Math.max(D, 0.1); // map units per meter
  const angle = A && B ? (Math.atan2(B.map_y - A.map_y, B.map_x - A.map_x) * 180) / Math.PI : 0;

  // Estimate position: 2-D estimates come from the backend in map units; line
  // estimates are recomputed from (possibly edited) station positions.
  const project = useCallback(
    (e: EstimateView | null) => {
      if (!e) return null;
      if (e.method === "2d" && e.x != null && e.y != null) return { x: e.x, y: e.y };
      if (!A || !B) return null;
      return { x: A.map_x + e.rel * (B.map_x - A.map_x), y: A.map_y + e.rel * (B.map_y - A.map_y) };
    },
    [A, B],
  );
  const estimate = snapshot?.estimate ?? null;
  const target = project(estimate);
  const childPt = useTweenPoint(target);
  const lastKnownPt = !estimate ? project(snapshot?.last_known ?? null) : null;

  // --------------------------------------------------------------- view ops
  const toWorld = useCallback(
    (clientX: number, clientY: number, v: View = view) => {
      const svg = svgRef.current;
      if (!svg) return { x: 0, y: 0 };
      const pt = svg.createSVGPoint();
      pt.x = clientX;
      pt.y = clientY;
      const p = pt.matrixTransform(svg.getScreenCTM()!.inverse());
      return { x: (p.x - v.tx) / v.k, y: (p.y - v.ty) / v.k, rootX: p.x, rootY: p.y };
    },
    [view],
  );

  const animateView = useCallback((to: View) => {
    const fromV = { ...viewRef.current };
    const start = performance.now();
    const step = (now: number) => {
      const p = ease(Math.min(1, (now - start) / 450));
      setView({ k: fromV.k + (to.k - fromV.k) * p, tx: fromV.tx + (to.tx - fromV.tx) * p, ty: fromV.ty + (to.ty - fromV.ty) * p });
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }, []);
  const viewRef = useRef(view);
  viewRef.current = view;

  const zoomAt = useCallback((factor: number, cx = MAP_W / 2, cy = MAP_H / 2) => {
    setView((v) => {
      const k = Math.min(5, Math.max(0.6, v.k * factor));
      return { k, tx: cx - ((cx - v.tx) * k) / v.k, ty: cy - ((cy - v.ty) * k) / v.k };
    });
  }, []);

  const centerOn = useCallback(
    (x: number, y: number, k = 1.8) => animateView({ k, tx: MAP_W / 2 - x * k, ty: MAP_H / 2 - y * k }),
    [animateView],
  );

  useEffect(() => {
    if (focus) centerOn(focus.x, focus.y, 1.9);
  }, [focus?.n]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const pt = svg.createSVGPoint();
      pt.x = e.clientX;
      pt.y = e.clientY;
      const p = pt.matrixTransform(svg.getScreenCTM()!.inverse());
      zoomAt(e.deltaY < 0 ? 1.15 : 1 / 1.15, p.x, p.y);
    };
    svg.addEventListener("wheel", onWheel, { passive: false });
    return () => svg.removeEventListener("wheel", onWheel);
  }, [zoomAt]);

  useEffect(() => {
    const on = () => setFullscreen(document.fullscreenElement === wrapRef.current);
    document.addEventListener("fullscreenchange", on);
    return () => document.removeEventListener("fullscreenchange", on);
  }, []);

  const toggleFullscreen = () => {
    if (document.fullscreenElement) document.exitFullscreen();
    else wrapRef.current?.requestFullscreen?.();
  };

  // -------------------------------------------------------------- pointers
  const onBgPointerDown = (e: RPointerEvent<SVGSVGElement>) => {
    if (e.button !== 0) return;
    (e.target as Element).setPointerCapture?.(e.pointerId);
    drag.current = { kind: "pan", startX: e.clientX, startY: e.clientY, view, moved: false };
  };

  const onStationPointerDown = (id: string) => (e: RPointerEvent<SVGGElement>) => {
    if (!editing) return;
    e.stopPropagation();
    svgRef.current?.setPointerCapture(e.pointerId);
    drag.current = { kind: "station", id, startX: e.clientX, startY: e.clientY, view, moved: false };
  };

  const onSimPointerDown = (e: RPointerEvent<SVGGElement>) => {
    if (mode !== "simulation" || editing) return;
    e.stopPropagation();
    svgRef.current?.setPointerCapture(e.pointerId);
    drag.current = { kind: "sim", startX: e.clientX, startY: e.clientY, view, moved: false };
  };

  const sendSim = (x: number, y: number, force = false) => {
    const now = performance.now();
    if (!force && now - lastSimSend.current < 150) return;
    lastSimSend.current = now;
    api.post("/api/simulation/position", { x: Math.round(x), y: Math.round(y) }).catch(() => undefined);
  };

  const onPointerMove = (e: RPointerEvent<SVGSVGElement>) => {
    const d = drag.current;
    if (!d) return;
    d.moved = d.moved || Math.abs(e.clientX - d.startX) + Math.abs(e.clientY - d.startY) > 3;
    if (d.kind === "pan") {
      const svg = svgRef.current!;
      const m = svg.getScreenCTM()!;
      setView({ ...d.view, tx: d.view.tx + (e.clientX - d.startX) / m.a, ty: d.view.ty + (e.clientY - d.startY) / m.d });
    } else if (d.kind === "station" && d.id) {
      const w = toWorld(e.clientX, e.clientY, d.view);
      const x = Math.min(MAP_W - 20, Math.max(20, w.x));
      const y = Math.min(MAP_H - 20, Math.max(20, w.y));
      setDraft((prev) => ({ ...prev, [d.id!]: { x, y } }));
    } else if (d.kind === "sim") {
      const w = toWorld(e.clientX, e.clientY, d.view);
      setSimDrag({ x: w.x, y: w.y });
      sendSim(w.x, w.y);
    }
  };

  const onPointerUp = (e: RPointerEvent<SVGSVGElement>) => {
    const d = drag.current;
    drag.current = null;
    if (d?.kind === "sim") {
      const w = toWorld(e.clientX, e.clientY, d.view);
      sendSim(w.x, w.y, true);
      window.setTimeout(() => setSimDrag(null), 400);
    }
  };

  // ------------------------------------------------------------ edit mode
  const startEdit = () => {
    setDraft({});
    setDistanceDraft(String(D));
    setEditing(true);
  };
  const cancelEdit = () => {
    setDraft({});
    setEditing(false);
  };
  const saveEdit = async () => {
    const dist = parseFloat(distanceDraft);
    if (!(dist > 0.1 && dist <= 500)) {
      toast.error("Distance must be between 0.1 and 500 m");
      return;
    }
    try {
      await api.put("/api/map", {
        physical_distance_m: dist,
        stations: stations.map((s) => ({ id: s.station_id, map_x: Math.round(s.map_x), map_y: Math.round(s.map_y) })),
      });
      toast.success(lang === "ar" ? "تم حفظ مواقع المحطات" : "Station positions saved");
      setEditing(false);
      setDraft({});
    } catch (err) {
      toast.error((err as Error).message);
    }
  };

  // ------------------------------------------------------------ rendering
  const status = snapshot?.status;
  const showChild = !!childPt && !!estimate;
  const simPt = simDrag ?? (simulation && simulation.child_x !== null ? { x: simulation.child_x, y: simulation.child_y! } : null);
  const coverage = snapshot?.coverage;
  const coverageStation = coverage ? stations.find((s) => s.station_id === coverage.station_id) : undefined;

  const sigmaAlong = estimate?.sigma_along_m != null ? Math.max(estimate.sigma_along_m * upm, 14) : 0;
  const crossBand = Math.max(span * 0.16, 36);
  const is2d = estimate?.method === "2d";
  const sigma2d = is2d && estimate?.sigma_xy_m != null ? Math.max(estimate.sigma_xy_m * upm, 14) : 0;
  const shownStations = stations.filter((s) => s.in_use !== false || editing);
  const triangle = shownStations.length >= 3 && snapshot?.can_locate_2d ? shownStations : [];

  // Backend positions are authoritative; while stations are being dragged, line points follow the draft.
  const editingDraft = Object.keys(draft).length > 0;
  const trail =
    layers.trail && snapshot
      ? snapshot.trail.map((p) => (editingDraft ? project({ rel: p.rel } as EstimateView) : { x: p.x, y: p.y })).filter((p): p is { x: number; y: number } => !!p)
      : [];

  const layerDefs: { key: keyof MapLayers; label: string }[] = [
    { key: "signals", label: t("map.signals") },
    { key: "trail", label: t("map.trail") },
    { key: "labels", label: t("map.labels") },
    { key: "uncertainty", label: t("map.uncertainty") },
    { key: "coverage", label: t("map.coverage") },
  ];

  const meterTicks = A && B && D <= 30 ? Array.from({ length: Math.floor(D) + 1 }, (_, i) => i) : [];

  return (
    <div
      ref={wrapRef}
      className={cx("relative overflow-hidden rounded-md border border-line bg-[var(--map-bg)] select-none", fullscreen && "rounded-none border-0", className)}
      style={{ height: fullscreen ? "100vh" : height }}
      dir="ltr"
    >
      <svg
        ref={svgRef}
        viewBox={`0 0 ${MAP_W} ${MAP_H}`}
        preserveAspectRatio="xMidYMid meet"
        className={cx("w-full h-full touch-none", drag.current?.kind === "pan" ? "cursor-grabbing" : "cursor-grab")}
        onPointerDown={onBgPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        role="img"
        aria-label={t("map.title")}
      >
        <g transform={`translate(${view.tx} ${view.ty}) scale(${view.k})`}>
          <FloorPlan />

          {/* Estimation axis A-B with meter ticks: the estimate can only lie on this line */}
          {A && B && (
            <g pointerEvents="none">
              <line x1={A.map_x} y1={A.map_y} x2={B.map_x} y2={B.map_y} stroke="var(--map-pattern)" strokeOpacity={0.55} strokeWidth={1.5} strokeDasharray="2 6" />
              {meterTicks.map((m) => {
                const r = m / D;
                const x = A.map_x + r * (B.map_x - A.map_x);
                const y = A.map_y + r * (B.map_y - A.map_y);
                return (
                  <g key={m} transform={`translate(${x} ${y}) rotate(${angle})`}>
                    <line y1={-5} y2={5} stroke="var(--map-pattern)" strokeOpacity={0.6} strokeWidth={1.2} />
                    {layers.labels && m > 0 && m < Math.floor(D) + (D % 1 === 0 ? 0 : 1) && (
                      <text y={-9} textAnchor="middle" fontSize={9.5} fill="var(--map-text)">
                        {m} m
                      </text>
                    )}
                  </g>
                );
              })}
              {layers.labels && (
                <g transform={`translate(${(A.map_x + B.map_x) / 2} ${(A.map_y + B.map_y) / 2}) rotate(${angle})`}>
                  <text y={22} textAnchor="middle" fontSize={10.5} fill="var(--map-text)" letterSpacing={0.6}>
                    {`${t("map.distance")}: ${D.toFixed(1)} m`}
                  </text>
                </g>
              )}
            </g>
          )}

          {/* 2-D layout: triangle between the receivers */}
          {triangle.length >= 3 && (
            <polygon
              points={triangle.map((s) => `${s.map_x},${s.map_y}`).join(" ")}
              fill="var(--brand)"
              fillOpacity={is2d ? 0.035 : 0.015}
              stroke="var(--map-pattern)"
              strokeOpacity={0.5}
              strokeWidth={1.2}
              strokeDasharray="2 6"
              pointerEvents="none"
            />
          )}

          {/* Coverage visualisation */}
          {layers.coverage &&
            shownStations.map((s) => (
              <circle
                key={`cov-${s.station_id}`}
                cx={s.map_x}
                cy={s.map_y}
                r={Math.max(s.coverage_radius_m * upm, 20)}
                fill={stationColor(stations, s.station_id)}
                fillOpacity={s.online ? 0.035 : 0.01}
                stroke={stationColor(stations, s.station_id)}
                strokeOpacity={s.online ? 0.3 : 0.12}
                strokeDasharray="3 5"
                pointerEvents="none"
              />
            ))}

          {/* Single-station coverage highlight (no position estimate) */}
          {coverageStation && (
            <g pointerEvents="none">
              <circle
                cx={coverageStation.map_x}
                cy={coverageStation.map_y}
                r={Math.min(Math.max((coverage?.distance_m ?? 1) * upm, 40), Math.max(coverageStation.coverage_radius_m * upm, 60))}
                fill="var(--gold)"
                fillOpacity={0.1}
                stroke="var(--gold)"
                strokeWidth={2}
                strokeDasharray="8 6"
                className="signal-flow"
              />
              <text
                x={coverageStation.map_x}
                y={coverageStation.map_y - 48}
                textAnchor="middle"
                fontSize={12}
                fontWeight={600}
                fill="var(--gold)"
                style={{ paintOrder: "stroke" }}
                stroke="var(--map-floor)"
                strokeWidth={4}
              >
                {t("status.partial")}
              </text>
            </g>
          )}

          {/* Signal waves */}
          {layers.signals && shownStations.map((s) => <SignalWaves key={`w-${s.station_id}`} s={s} color={stationColor(stations, s.station_id)} active={s.freshness === "fresh"} />)}

          {/* Uncertainty: along-axis from RSSI variance; cross-axis band is unknown with 2 receivers */}
          {layers.uncertainty && showChild && childPt && is2d && (
            <g transform={`translate(${childPt.x} ${childPt.y})`} pointerEvents="none">
              <circle r={sigma2d} fill="var(--brand)" fillOpacity={0.08} stroke="var(--brand)" strokeOpacity={0.5} strokeDasharray="5 5" />
            </g>
          )}
          {layers.uncertainty && showChild && childPt && !is2d && (
            <g transform={`translate(${childPt.x} ${childPt.y}) rotate(${angle})`} pointerEvents="none">
              <ellipse rx={sigmaAlong} ry={crossBand} fill="var(--brand)" fillOpacity={0.07} stroke="var(--brand)" strokeOpacity={0.45} strokeDasharray="5 5" />
              <line x1={-sigmaAlong} x2={sigmaAlong} stroke="var(--brand)" strokeOpacity={0.6} strokeWidth={1.5} />
              <line x1={-sigmaAlong} x2={-sigmaAlong} y1={-6} y2={6} stroke="var(--brand)" strokeOpacity={0.6} strokeWidth={1.5} />
              <line x1={sigmaAlong} x2={sigmaAlong} y1={-6} y2={6} stroke="var(--brand)" strokeOpacity={0.6} strokeWidth={1.5} />
            </g>
          )}

          {/* Movement history trail (only real estimates) */}
          {trail.length > 1 && (
            <g pointerEvents="none">
              <polyline points={trail.map((p) => `${p.x},${p.y}`).join(" ")} fill="none" stroke="var(--brand)" strokeOpacity={0.35} strokeWidth={2} strokeLinejoin="round" />
              {trail.map((p, i) => (
                <circle key={i} cx={p.x} cy={p.y} r={2.6} fill="var(--brand)" opacity={0.15 + (0.6 * i) / trail.length} />
              ))}
            </g>
          )}

          {/* Signal connections station -> child */}
          {layers.signals &&
            showChild &&
            childPt &&
            stations
              .filter((s) => s.online && s.freshness === "fresh" && (is2d ? !!estimate?.stations_used?.includes(s.station_id) : s.is_pair_member))
              .map((s) => {
                const strength = rssiStrength(s.smoothed_rssi);
                const color = stationColor(stations, s.station_id);
                const mx = (s.map_x + childPt.x) / 2;
                const my = (s.map_y + childPt.y) / 2;
                return (
                  <g key={`sig-${s.station_id}`} pointerEvents="none">
                    <line
                      x1={s.map_x}
                      y1={s.map_y}
                      x2={childPt.x}
                      y2={childPt.y}
                      stroke={color}
                      strokeWidth={1 + strength * 3.5}
                      strokeOpacity={0.3 + strength * 0.6}
                      strokeDasharray="8 4"
                      strokeLinecap="round"
                      className="signal-flow"
                    />
                    {layers.labels && (
                      <g transform={`translate(${mx} ${my - 14})`}>
                        <rect x={-30} y={-10} width={60} height={19} rx={4} fill="var(--surface)" stroke={color} strokeOpacity={0.6} />
                        <text textAnchor="middle" y={4} fontSize={11} fontWeight={600} fill="var(--ink)" className="tabular">
                          {s.smoothed_rssi?.toFixed(0)} dBm
                        </text>
                      </g>
                    )}
                  </g>
                );
              })}

          {/* Last known position (preserved while signal is lost) */}
          {lastKnownPt && (
            <g transform={`translate(${lastKnownPt.x} ${lastKnownPt.y})`} pointerEvents="none">
              <circle r={15} fill="none" stroke="var(--danger)" strokeWidth={2} strokeDasharray="4 3" />
              <circle r={4} fill="var(--danger)" opacity={0.75} />
              {layers.labels && (
                <text y={-24} textAnchor="middle" fontSize={11.5} fontWeight={600} fill="var(--danger)" style={{ paintOrder: "stroke" }} stroke="var(--map-floor)" strokeWidth={4}>
                  {`${t("map.lastKnown")} · ${formatTime(snapshot?.last_known?.t, lang)}`}
                </text>
              )}
            </g>
          )}

          {/* Cameras A/B/C (face recognition MVP, all use the laptop webcam) */}
          <CameraMarkers showLabel={layers.labels} disabled={editing} />

          {/* Stations */}
          {shownStations.map((s) => (
            <StationMarker
              key={s.station_id}
              s={s}
              color={stationColor(stations, s.station_id)}
              showLabel={layers.labels}
              editing={editing}
              highlight={!!highlightStation && highlightStation === s.station_id}
              onPointerDown={onStationPointerDown(s.station_id)}
              t={t}
            />
          ))}

          {/* Simulation: true position of the virtual transmitter (draggable) */}
          {mode === "simulation" && simPt && (
            <g transform={`translate(${simPt.x} ${simPt.y})`} onPointerDown={onSimPointerDown} style={{ cursor: "move" }}>
              <circle r={18} fill="var(--info)" fillOpacity={0.08} stroke="var(--info)" strokeDasharray="3 3" />
              <path d="M-9 0 H9 M0 -9 V9" stroke="var(--info)" strokeWidth={1.6} />
              <circle r={3} fill={simulation?.transmitter_on ? "var(--info)" : "var(--faint)"} />
              {layers.labels && (
                <text y={30} textAnchor="middle" fontSize={10.5} fill="var(--info)" style={{ paintOrder: "stroke" }} stroke="var(--map-floor)" strokeWidth={4}>
                  {t("map.truePos")}
                </text>
              )}
            </g>
          )}

          {/* Child marker */}
          {showChild && childPt && (
            <g transform={`translate(${childPt.x} ${childPt.y})`} pointerEvents="none">
              <circle r={16} fill="var(--danger)" opacity={0.4} className="child-pulse" />
              <circle r={15} fill="var(--danger)" stroke="var(--surface)" strokeWidth={3} />
              <Baby x={-9} y={-9} width={18} height={18} color="#fff" strokeWidth={2.2} />
              {layers.labels && (
                <g transform="translate(0 -30)">
                  <rect x={-78} y={-13} width={156} height={22} rx={4} fill="var(--surface)" stroke="var(--danger)" strokeOpacity={0.5} />
                  <text textAnchor="middle" y={2.5} fontSize={11} fontWeight={600} fill="var(--ink)" className="tabular">
                    {`${snapshot?.child_id ?? ""} · ${formatTime(snapshot?.last_seen, lang)}`}
                  </text>
                </g>
              )}
            </g>
          )}
        </g>
      </svg>

      {/* ------------------------------------------------ overlays */}
      <div className="absolute top-3 start-3 flex flex-col gap-2 pointer-events-none max-w-[60%]">
        <div className="flex flex-wrap items-center gap-2 pointer-events-auto">
          <Badge tone={statusTone(status)} dot>
            {status ? t(`status.${status}` as never) : t("common.loading")}
          </Badge>
          {mode === "simulation" && <Badge tone="info">{t("mode.simulation.short")}</Badge>}
          {estimate && is2d && (
            <Badge tone="ok" className="tabular">
              {t("map.badge2d", { s: `${(estimate.sigma_xy_m ?? 0).toFixed(1)} m` })}
            </Badge>
          )}
          {estimate && !is2d && (
            <Badge tone="neutral" className="tabular">
              {`${estimate.distance_from_a_m.toFixed(2)} m ${t("panel.fromA", { a: A?.name ?? "A" })}`}
            </Badge>
          )}
        </div>
        {status === "signal_lost" && (
          <div className="pointer-events-auto bg-danger-soft text-danger border border-danger/30 rounded-[5px] px-2.5 py-1.5 text-[12px] font-medium flex items-center gap-1.5">
            <TriangleAlert size={14} />
            {t("status.signal_lost")} · {formatAgo(snapshot?.seconds_since_seen, lang)}
          </div>
        )}
      </div>

      <div className="absolute top-3 end-3 flex items-center gap-1 bg-surface/90 backdrop-blur border border-line rounded-md p-1 shadow-card">
        <IconButton label={t("map.zoomIn")} icon={ZoomIn} onClick={() => zoomAt(1.3)} />
        <IconButton label={t("map.zoomOut")} icon={ZoomOut} onClick={() => zoomAt(1 / 1.3)} />
        <IconButton label={t("map.reset")} icon={RotateCcw} onClick={() => animateView(IDENTITY)} />
        {(childPt || lastKnownPt) && (
          <IconButton label={t("map.focus")} icon={LocateFixed} onClick={() => (childPt ? centerOn(childPt.x, childPt.y) : lastKnownPt && centerOn(lastKnownPt.x, lastKnownPt.y))} />
        )}
        <span className="w-px h-5 bg-line mx-0.5" />
        <IconButton label={t("map.signals")} icon={Layers} active={showLayers} onClick={() => setShowLayers((v) => !v)} />
        <IconButton label={t("map.edit")} icon={Move} active={editing} onClick={() => (editing ? cancelEdit() : startEdit())} />
        <IconButton label={fullscreen ? t("map.exitFullscreen") : t("map.fullscreen")} icon={fullscreen ? Minimize2 : Maximize2} onClick={toggleFullscreen} />
      </div>

      {showLayers && (
        <div className="absolute top-14 end-3 w-52 bg-surface border border-line rounded-md shadow-xl p-3 flex flex-col gap-2.5 slide-in z-10" dir={lang === "ar" ? "rtl" : "ltr"}>
          <div className="flex items-center gap-1.5 text-[11.5px] font-semibold text-muted">
            <Eye size={13} /> {t("map.labels")} / {t("map.signals")}
          </div>
          {layerDefs.map((l) => (
            <Toggle key={l.key} checked={layers[l.key]} onChange={(v) => setLayer(l.key, v)} label={l.label} />
          ))}
        </div>
      )}

      {editing && (
        <div className="absolute top-14 start-1/2 -translate-x-1/2 bg-surface border border-gold/50 rounded-md shadow-xl p-3 flex flex-wrap items-end gap-3 slide-in z-10" dir={lang === "ar" ? "rtl" : "ltr"}>
          <div className="text-[12px] text-muted max-w-56">{t("map.editHint")}</div>
          <label className="flex flex-col gap-1">
            <span className="text-[11.5px] text-muted">{t("map.distance")} (m)</span>
            <Input type="number" step="0.1" min="0.2" max="500" value={distanceDraft} onChange={(e) => setDistanceDraft(e.target.value)} className="w-24" />
          </label>
          <Button size="sm" variant="primary" icon={Save} onClick={saveEdit}>
            {t("map.save")}
          </Button>
          <Button size="sm" variant="ghost" icon={X} onClick={cancelEdit}>
            {t("map.cancel")}
          </Button>
        </div>
      )}

      <div className="absolute bottom-2.5 start-3 end-3 flex items-end justify-between gap-3 pointer-events-none" dir={lang === "ar" ? "rtl" : "ltr"}>
        <div className="flex flex-col gap-1 max-w-[70%]">
          <div className="text-[11px] text-muted bg-surface/85 backdrop-blur border border-line rounded px-2 py-1 leading-snug pointer-events-auto">
            <Crosshair size={11} className="inline -mt-0.5 me-1" />
            {is2d
              ? t("map.limit2d", { n: estimate?.stations_used?.length ?? 3 })
              : snapshot?.can_locate_2d && status === "tracking"
                ? t("map.limit2dWaiting")
                : t("map.limit")}
            {layers.uncertainty && showChild && !is2d && <span className="text-faint"> · {t("map.uncertaintyNote")}</span>}
          </div>
          <div className="text-[10.5px] text-faint px-1">{t("map.conceptual")}</div>
        </div>
        <div className="flex flex-col items-end gap-1 pointer-events-none">
          {mode === "simulation" && <div className="text-[10.5px] text-info bg-surface/85 border border-line rounded px-2 py-0.5">{t("map.simDrag")}</div>}
          <ScaleBar upm={upm * view.k} svgRef={svgRef} />
        </div>
      </div>

      {(status === "no_receivers" || status === "system_fault") && (
        <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
          <div
            className={cx(
              "pointer-events-auto max-w-sm text-center bg-surface/95 backdrop-blur border rounded-md shadow-xl px-5 py-4",
              status === "system_fault" ? "border-danger/40" : "border-line",
            )}
            dir={lang === "ar" ? "rtl" : "ltr"}
          >
            <div className={cx("font-semibold text-[14px] mb-1", status === "system_fault" ? "text-danger" : "text-ink")}>{t(`status.${status}` as never)}</div>
            <div className="text-[12.5px] text-muted">{t(`status.desc.${status}` as never)}</div>
            {status === "no_receivers" && (
              <a href="#/stations" className="inline-block mt-3">
                <Button size="sm" variant="primary">
                  {t("nav.stations")}
                </Button>
              </a>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

/** Scale bar of one meter (or a round number of meters), in screen space. */
function ScaleBar({ upm, svgRef }: { upm: number; svgRef: React.RefObject<SVGSVGElement | null> }) {
  const [pxPerUnit, setPxPerUnit] = useState(1);
  useEffect(() => {
    const update = () => {
      const svg = svgRef.current;
      if (!svg) return;
      const r = svg.getBoundingClientRect();
      setPxPerUnit(Math.min(r.width / MAP_W, r.height / MAP_H));
    };
    update();
    const ro = new ResizeObserver(update);
    if (svgRef.current) ro.observe(svgRef.current);
    return () => ro.disconnect();
  }, [svgRef]);
  const pxPerMeter = upm * pxPerUnit;
  const candidates = [0.25, 0.5, 1, 2, 5, 10, 20, 50];
  const meters = candidates.find((m) => m * pxPerMeter >= 50) ?? 50;
  const width = meters * pxPerMeter;
  return (
    <div className="flex flex-col items-end bg-surface/85 border border-line rounded px-2 py-1">
      <div className="text-[10.5px] text-muted tabular">{meters} m</div>
      <div className="h-1.5 border-x border-b border-muted" style={{ width }} />
    </div>
  );
}
