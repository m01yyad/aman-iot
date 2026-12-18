import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { CircleAlert, CircleCheck, Info, X } from "lucide-react";
import { cx } from "./ui";

type Kind = "success" | "error" | "info";
interface Toast {
  id: number;
  kind: Kind;
  text: string;
}
interface ToastApi {
  success: (t: string) => void;
  error: (t: string) => void;
  info: (t: string) => void;
}

const Ctx = createContext<ToastApi | null>(null);
let seq = 0;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((kind: Kind, text: string) => {
    const id = ++seq;
    setItems((p) => [...p.slice(-3), { id, kind, text }]);
    window.setTimeout(() => setItems((p) => p.filter((x) => x.id !== id)), kind === "error" ? 7000 : 3500);
  }, []);
  const api = useMemo<ToastApi>(() => ({ success: (t) => push("success", t), error: (t) => push("error", t), info: (t) => push("info", t) }), [push]);
  return (
    <Ctx.Provider value={api}>
      {children}
      <div className="fixed bottom-4 end-4 z-[60] flex flex-col gap-2 w-80 max-w-[calc(100vw-2rem)]">
        {items.map((t) => {
          const Icon = t.kind === "success" ? CircleCheck : t.kind === "error" ? CircleAlert : Info;
          return (
            <div
              key={t.id}
              role="status"
              className={cx(
                "slide-in flex items-start gap-2 rounded-md border bg-surface shadow-xl px-3 py-2.5 text-[12.5px]",
                t.kind === "error" ? "border-danger/40" : t.kind === "success" ? "border-brand/40" : "border-line",
              )}
            >
              <Icon size={15} className={cx("shrink-0 mt-px", t.kind === "error" ? "text-danger" : t.kind === "success" ? "text-brand" : "text-info")} />
              <div className="flex-1 min-w-0 text-ink">{t.text}</div>
              <button className="text-faint hover:text-ink" onClick={() => setItems((p) => p.filter((x) => x.id !== t.id))} aria-label="Dismiss">
                <X size={14} />
              </button>
            </div>
          );
        })}
      </div>
    </Ctx.Provider>
  );
}

export function useToast(): ToastApi {
  const c = useContext(Ctx);
  if (!c) throw new Error("useToast outside provider");
  return c;
}
