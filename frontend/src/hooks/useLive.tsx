import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api } from "../services/api";
import type { ActivityEvent, AlertEvent, CalibrationStatus, EvalCollection, LatencyTrial, Measurement, Mode, StateMessage } from "../types";

type ConnState = "connecting" | "open" | "closed";

interface LiveCtx {
  conn: ConnState;
  state: StateMessage | null;
  mode: Mode | null;
  measurements: Measurement[];
  activity: ActivityEvent[];
  alerts: AlertEvent[];
  dismissAlert: (a: AlertEvent) => void;
  calibration: CalibrationStatus | null;
  evalCollection: EvalCollection | null;
  lastTrial: LatencyTrial | null;
  focus: { x: number; y: number; n: number } | null;
  requestFocus: (x: number, y: number) => void;
  serverOffset: number;
}

const Ctx = createContext<LiveCtx | null>(null);
const HISTORY_S = 180;

export function LiveProvider({ children, onAlert }: { children: ReactNode; onAlert?: (a: AlertEvent) => void }) {
  const [conn, setConn] = useState<ConnState>("connecting");
  const [state, setState] = useState<StateMessage | null>(null);
  const [measurements, setMeasurements] = useState<Measurement[]>([]);
  const [activity, setActivity] = useState<ActivityEvent[]>([]);
  const [alerts, setAlerts] = useState<AlertEvent[]>([]);
  const [calibration, setCalibration] = useState<CalibrationStatus | null>(null);
  const [evalCollection, setEvalCollection] = useState<EvalCollection | null>(null);
  const [lastTrial, setLastTrial] = useState<LatencyTrial | null>(null);
  const [focus, setFocus] = useState<LiveCtx["focus"]>(null);
  const [serverOffset, setServerOffset] = useState(0);
  const modeRef = useRef<Mode | null>(null);
  const onAlertRef = useRef(onAlert);
  onAlertRef.current = onAlert;

  const loadHistory = useCallback(async () => {
    try {
      const r = await api.get<{ mode: Mode; measurements: Measurement[] }>(`/api/tracking/rssi-history?seconds=${HISTORY_S}`);
      setMeasurements(r.measurements);
    } catch {
      /* backend not ready yet */
    }
  }, []);

  const requestFocus = useCallback((x: number, y: number) => setFocus((f) => ({ x, y, n: (f?.n ?? 0) + 1 })), []);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let closed = false;
    let retry = 0;
    let retryTimer: number | undefined;
    let pingTimer: number | undefined;

    const connect = () => {
      setConn("connecting");
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${location.host}/ws`);
      ws.onopen = () => {
        retry = 0;
        setConn("open");
        loadHistory();
        pingTimer = window.setInterval(() => ws?.readyState === WebSocket.OPEN && ws.send("ping"), 15000);
      };
      ws.onmessage = (ev) => {
        let msg: any;
        try {
          msg = JSON.parse(ev.data);
        } catch {
          return;
        }
        switch (msg.type) {
          case "state": {
            const s = msg as StateMessage;
            if (modeRef.current && modeRef.current !== s.mode) {
              // Mode switched: drop data of the previous mode (never mix).
              setMeasurements([]);
              setAlerts([]);
              loadHistory();
            }
            modeRef.current = s.mode;
            setServerOffset(s.server_time - Date.now() / 1000);
            setState(s);
            setCalibration(s.calibration);
            setEvalCollection(s.evaluation?.collection ?? null);
            break;
          }
          case "measurement": {
            if (msg.mode !== modeRef.current) break;
            const m = msg.measurement as Measurement;
            setMeasurements((prev) => {
              const cutoff = m.t - HISTORY_S;
              const next = prev.length > 2000 ? prev.slice(-1500) : prev.slice();
              next.push(m);
              return next.filter((x) => x.t >= cutoff);
            });
            break;
          }
          case "activity_snapshot":
            setActivity(msg.events);
            break;
          case "activity":
            setActivity((prev) => [msg.event as ActivityEvent, ...prev].slice(0, 120));
            break;
          case "alert": {
            const a = msg.alert as AlertEvent;
            setAlerts((prev) => [a, ...prev].slice(0, 20));
            if (a.prominent && a.position?.x != null && a.position?.y != null) {
              setFocus((f) => ({ x: a.position!.x!, y: a.position!.y!, n: (f?.n ?? 0) + 1 }));
            }
            onAlertRef.current?.(a);
            break;
          }
          case "calibration":
            setCalibration(msg.calibration);
            break;
          case "evaluation":
            if ("collection" in msg) setEvalCollection(msg.collection);
            if ("trial" in msg) setLastTrial(msg.trial);
            break;
        }
      };
      ws.onclose = () => {
        window.clearInterval(pingTimer);
        if (closed) return;
        setConn("closed");
        retry += 1;
        retryTimer = window.setTimeout(connect, Math.min(1000 * retry, 5000));
      };
      ws.onerror = () => ws?.close();
    };
    connect();
    return () => {
      closed = true;
      window.clearTimeout(retryTimer);
      window.clearInterval(pingTimer);
      ws?.close();
    };
  }, [loadHistory]);

  const dismissAlert = useCallback((a: AlertEvent) => setAlerts((prev) => prev.filter((x) => x !== a)), []);

  const value = useMemo<LiveCtx>(
    () => ({
      conn,
      state,
      mode: state?.mode ?? null,
      measurements,
      activity,
      alerts,
      dismissAlert,
      calibration,
      evalCollection,
      lastTrial,
      focus,
      requestFocus,
      serverOffset,
    }),
    [conn, state, measurements, activity, alerts, dismissAlert, calibration, evalCollection, lastTrial, focus, requestFocus, serverOffset],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useLive(): LiveCtx {
  const c = useContext(Ctx);
  if (!c) throw new Error("useLive outside provider");
  return c;
}
