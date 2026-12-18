import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

export interface MapLayers {
  signals: boolean;
  trail: boolean;
  labels: boolean;
  uncertainty: boolean;
  coverage: boolean;
}

interface Prefs {
  theme: "dark" | "light";
  setTheme: (t: "dark" | "light") => void;
  muted: boolean;
  setMuted: (m: boolean) => void;
  layers: MapLayers;
  setLayer: (k: keyof MapLayers, v: boolean) => void;
}

const Ctx = createContext<Prefs | null>(null);

function load<T>(key: string, fallback: T): T {
  try {
    const v = localStorage.getItem(key);
    return v ? (JSON.parse(v) as T) : fallback;
  } catch {
    return fallback;
  }
}

export function PrefsProvider({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useState<"dark" | "light">(() => load("aman.theme", "dark"));
  const [muted, setMuted] = useState<boolean>(() => load("aman.muted", false));
  const [layers, setLayers] = useState<MapLayers>(() => ({
    signals: true,
    trail: true,
    labels: true,
    uncertainty: true,
    coverage: true,
    ...load<Partial<MapLayers>>("aman.layers", {}),
  }));

  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
    localStorage.setItem("aman.theme", JSON.stringify(theme));
  }, [theme]);
  useEffect(() => localStorage.setItem("aman.muted", JSON.stringify(muted)), [muted]);
  useEffect(() => localStorage.setItem("aman.layers", JSON.stringify(layers)), [layers]);

  const value = useMemo<Prefs>(
    () => ({ theme, setTheme, muted, setMuted, layers, setLayer: (k, v) => setLayers((l) => ({ ...l, [k]: v })) }),
    [theme, muted, layers],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function usePrefs(): Prefs {
  const c = useContext(Ctx);
  if (!c) throw new Error("usePrefs outside provider");
  return c;
}
