import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../services/api";

export type Route =
  | "overview"
  | "tracking"
  | "children"
  | "reports"
  | "stations"
  | "history"
  | "camera"
  | "diagnostics"
  | "evaluation"
  | "settings";

const ROUTES: Route[] = ["overview", "tracking", "children", "reports", "stations", "history", "camera", "diagnostics", "evaluation", "settings"];

function parse(): Route {
  const h = location.hash.replace(/^#\/?/, "").split("?")[0] as Route;
  return ROUTES.includes(h) ? h : "overview";
}

/** Minimal hash router (no external dependency). */
export function useRoute(): [Route, (r: Route) => void] {
  const [route, setRoute] = useState<Route>(parse);
  useEffect(() => {
    const on = () => setRoute(parse());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const go = useCallback((r: Route) => {
    location.hash = `/${r}`;
  }, []);
  return [route, go];
}

/** Fetch JSON with loading/error state; optional polling interval in ms. */
export function useFetch<T>(path: string | null, pollMs?: number) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(!!path);
  const alive = useRef(true);

  const reload = useCallback(async () => {
    if (!path) return;
    try {
      const d = await api.get<T>(path);
      if (alive.current) {
        setData(d);
        setError(null);
      }
    } catch (e) {
      if (alive.current) setError((e as Error).message);
    } finally {
      if (alive.current) setLoading(false);
    }
  }, [path]);

  useEffect(() => {
    alive.current = true;
    setLoading(true);
    reload();
    let timer: number | undefined;
    if (pollMs) timer = window.setInterval(reload, pollMs);
    return () => {
      alive.current = false;
      window.clearInterval(timer);
    };
  }, [reload, pollMs]);

  return { data, error, loading, reload, setData };
}

/** Current time (seconds) that re-renders every `ms`. */
export function useNow(ms = 1000): number {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now() / 1000), ms);
    return () => window.clearInterval(id);
  }, [ms]);
  return now;
}
