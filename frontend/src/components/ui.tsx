import { useEffect, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { X, type LucideIcon } from "lucide-react";
import type { Quality, TrackingStatus } from "../types";

export function cx(...c: (string | false | null | undefined)[]): string {
  return c.filter(Boolean).join(" ");
}

export type Tone = "neutral" | "ok" | "warn" | "danger" | "info" | "gold" | "brand";

const toneText: Record<Tone, string> = {
  neutral: "text-muted",
  ok: "text-brand",
  brand: "text-brand",
  warn: "text-warn",
  danger: "text-danger",
  info: "text-info",
  gold: "text-gold",
};
const toneBadge: Record<Tone, string> = {
  neutral: "bg-surface-3 text-muted border-line",
  ok: "bg-brand-soft text-brand border-transparent",
  brand: "bg-brand-soft text-brand border-transparent",
  warn: "bg-warn-soft text-warn border-transparent",
  danger: "bg-danger-soft text-danger border-transparent",
  info: "bg-info-soft text-info border-transparent",
  gold: "bg-gold-soft text-gold border-transparent",
};
const toneDot: Record<Tone, string> = {
  neutral: "bg-faint",
  ok: "bg-brand",
  brand: "bg-brand",
  warn: "bg-warn",
  danger: "bg-danger",
  info: "bg-info",
  gold: "bg-gold",
};

export function statusTone(s: TrackingStatus | undefined): Tone {
  switch (s) {
    case "tracking":
      return "ok";
    case "partial":
      return "gold";
    case "stale":
      return "warn";
    case "signal_lost":
    case "system_fault":
      return "danger";
    case "searching":
      return "info";
    default:
      return "neutral";
  }
}

export function qualityTone(q: Quality | undefined): Tone {
  return q === "good" ? "ok" : q === "moderate" ? "gold" : q === "low" ? "warn" : "neutral";
}

export function textTone(t: Tone) {
  return toneText[t];
}

export function Card({
  title,
  icon: Icon,
  actions,
  children,
  className,
  bodyClass,
  subtitle,
}: {
  title?: ReactNode;
  icon?: LucideIcon;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClass?: string;
  subtitle?: ReactNode;
}) {
  return (
    <section className={cx("bg-surface border border-line rounded-md shadow-card flex flex-col min-w-0", className)}>
      {(title || actions) && (
        <header className="flex items-center gap-2 px-4 h-11 border-b border-line shrink-0">
          {Icon && <Icon size={15} className="text-muted shrink-0" strokeWidth={1.8} />}
          <div className="min-w-0 flex-1">
            <h2 className="text-[13px] font-semibold text-ink truncate">{title}</h2>
          </div>
          {subtitle && <div className="text-[11.5px] text-faint truncate">{subtitle}</div>}
          {actions && <div className="flex items-center gap-1.5 shrink-0">{actions}</div>}
        </header>
      )}
      <div className={cx("p-4 min-h-0", bodyClass)}>{children}</div>
    </section>
  );
}

type BtnVariant = "primary" | "secondary" | "ghost" | "danger" | "gold";
const btnVariant: Record<BtnVariant, string> = {
  primary: "bg-brand-strong text-white hover:brightness-110 border-transparent dark:bg-brand dark:text-[#04241b]",
  secondary: "bg-surface-2 text-ink border-line hover:bg-surface-3",
  ghost: "bg-transparent text-muted border-transparent hover:bg-surface-3 hover:text-ink",
  danger: "bg-danger text-white border-transparent hover:brightness-110",
  gold: "bg-gold text-[#1d1606] border-transparent hover:brightness-105",
};

export function Button({
  variant = "secondary",
  size = "md",
  icon: Icon,
  children,
  className,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: BtnVariant; size?: "sm" | "md"; icon?: LucideIcon }) {
  return (
    <button
      {...rest}
      className={cx(
        "inline-flex items-center justify-center gap-1.5 rounded-[5px] border font-medium transition disabled:opacity-45 disabled:cursor-not-allowed whitespace-nowrap select-none",
        size === "sm" ? "h-7 px-2.5 text-[12px]" : "h-8.5 px-3.5 text-[13px]",
        btnVariant[variant],
        className,
      )}
    >
      {Icon && <Icon size={size === "sm" ? 13 : 15} strokeWidth={2} />}
      {children}
    </button>
  );
}

export function IconButton({
  label,
  icon: Icon,
  active,
  className,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { label: string; icon: LucideIcon; active?: boolean }) {
  return (
    <button
      {...rest}
      title={label}
      aria-label={label}
      aria-pressed={active}
      className={cx(
        "inline-flex items-center justify-center size-8 rounded-[5px] border transition",
        active ? "bg-brand-soft text-brand border-transparent" : "bg-transparent text-muted border-transparent hover:bg-surface-3 hover:text-ink",
        className,
      )}
    >
      <Icon size={16} strokeWidth={1.9} />
    </button>
  );
}

export function Badge({ tone = "neutral", children, dot, className }: { tone?: Tone; children: ReactNode; dot?: boolean; className?: string }) {
  return (
    <span className={cx("inline-flex items-center gap-1.5 h-5.5 px-2 rounded-[4px] border text-[11.5px] font-medium whitespace-nowrap", toneBadge[tone], className)}>
      {dot && <span className={cx("size-1.5 rounded-full", toneDot[tone])} />}
      {children}
    </span>
  );
}

export function StatusDot({ tone, pulse, className }: { tone: Tone; pulse?: boolean; className?: string }) {
  return (
    <span className={cx("relative inline-flex size-2 shrink-0", className)}>
      {pulse && <span className={cx("absolute inset-0 rounded-full opacity-60 animate-ping", toneDot[tone])} />}
      <span className={cx("relative inline-flex size-2 rounded-full", toneDot[tone])} />
    </span>
  );
}

export function Toggle({ checked, onChange, label, disabled }: { checked: boolean; onChange: (v: boolean) => void; label?: ReactNode; disabled?: boolean }) {
  return (
    <label className={cx("inline-flex items-center gap-2 cursor-pointer select-none", disabled && "opacity-50 cursor-not-allowed")}>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={cx("relative inline-flex h-4.5 w-8 shrink-0 rounded-full transition", checked ? "bg-brand" : "bg-line-strong")}
      >
        <span className={cx("absolute top-0.5 size-3.5 rounded-full bg-white shadow transition-all", checked ? "start-4" : "start-0.5")} />
      </button>
      {label && <span className="text-[12.5px] text-ink">{label}</span>}
    </label>
  );
}

export function Field({ label, hint, children, className }: { label: ReactNode; hint?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <label className={cx("flex flex-col gap-1.5 min-w-0", className)}>
      <span className="text-[12px] font-medium text-muted">{label}</span>
      {children}
      {hint && <span className="text-[11.5px] text-faint leading-snug">{hint}</span>}
    </label>
  );
}

const inputCls =
  "h-8.5 w-full rounded-[5px] border border-line bg-surface-2 px-2.5 text-[13px] text-ink placeholder:text-faint focus:border-brand focus:outline-none disabled:opacity-50";

export function Input(props: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={cx(inputCls, props.className)} />;
}

export function Select({ children, ...props }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select {...props} className={cx(inputCls, "pe-7", props.className)}>
      {children}
    </select>
  );
}

export function Textarea(props: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...props} className={cx(inputCls, "h-auto min-h-18 py-2 leading-snug", props.className)} />;
}

export function Modal({
  open,
  onClose,
  title,
  children,
  footer,
  wide,
}: {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
}) {
  useEffect(() => {
    if (!open) return;
    const on = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/45 p-4 pt-[10vh]" onMouseDown={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        className={cx("bg-surface border border-line rounded-md shadow-2xl w-full slide-in max-h-[80vh] flex flex-col", wide ? "max-w-3xl" : "max-w-lg")}
        onMouseDown={(e) => e.stopPropagation()}
      >
        <header className="flex items-center h-12 px-4 border-b border-line shrink-0">
          <h3 className="flex-1 font-semibold text-[14px]">{title}</h3>
          <IconButton label="Close" icon={X} onClick={onClose} />
        </header>
        <div className="p-4 overflow-auto">{children}</div>
        {footer && <footer className="flex justify-end gap-2 px-4 py-3 border-t border-line shrink-0">{footer}</footer>}
      </div>
    </div>
  );
}

export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: { id: T; label: ReactNode; count?: number }[]; value: T; onChange: (v: T) => void }) {
  return (
    <div className="flex items-center gap-1 border-b border-line">
      {tabs.map((t) => (
        <button
          key={t.id}
          onClick={() => onChange(t.id)}
          className={cx(
            "h-9 px-3 text-[13px] font-medium -mb-px border-b-2 transition",
            value === t.id ? "border-brand text-ink" : "border-transparent text-muted hover:text-ink",
          )}
        >
          {t.label}
          {t.count !== undefined && <span className="ms-1.5 text-[11px] text-faint tabular">{t.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function Segmented<T extends string>({ options, value, onChange, size = "md" }: { options: { id: T; label: ReactNode }[]; value: T; onChange: (v: T) => void; size?: "sm" | "md" }) {
  return (
    <div className="inline-flex p-0.5 rounded-[6px] bg-surface-3 border border-line">
      {options.map((o) => (
        <button
          key={o.id}
          onClick={() => onChange(o.id)}
          className={cx(
            "rounded-[4px] font-medium transition whitespace-nowrap",
            size === "sm" ? "h-6 px-2 text-[11.5px]" : "h-7 px-3 text-[12.5px]",
            value === o.id ? "bg-surface text-ink shadow-card" : "text-muted hover:text-ink",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Empty({ icon: Icon, title, children }: { icon?: LucideIcon; title: ReactNode; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center text-center py-10 px-4 gap-2">
      {Icon && <Icon size={22} className="text-faint" strokeWidth={1.6} />}
      <div className="text-[13px] font-medium text-muted">{title}</div>
      {children && <div className="text-[12px] text-faint max-w-sm">{children}</div>}
    </div>
  );
}

export function Notice({ tone = "info", icon: Icon, children, className }: { tone?: Tone; icon?: LucideIcon; children: ReactNode; className?: string }) {
  return (
    <div className={cx("flex gap-2.5 rounded-[5px] px-3 py-2.5 text-[12.5px] leading-snug border", toneBadge[tone], className)}>
      {Icon && <Icon size={15} className="shrink-0 mt-px" strokeWidth={2} />}
      <div className="min-w-0 text-ink/90">{children}</div>
    </div>
  );
}

export function KV({ label, children, mono }: { label: ReactNode; children: ReactNode; mono?: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-1.5 border-b border-line/70 last:border-0 min-w-0">
      <span className="text-[12px] text-muted shrink-0">{label}</span>
      <span className={cx("text-[13px] text-ink text-end min-w-0 truncate tabular", mono && "font-mono text-[12px]")}>{children}</span>
    </div>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end gap-3 mb-4">
      <div className="min-w-0 flex-1">
        <h1 className="text-[18px] font-semibold tracking-tight">{title}</h1>
        {subtitle && <p className="text-[12.5px] text-muted mt-0.5 max-w-3xl">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Table({ head, children, empty }: { head: ReactNode[]; children: ReactNode; empty?: boolean }) {
  return (
    <div className="overflow-auto border border-line rounded-md">
      <table className="w-full text-[12.5px]">
        <thead className="bg-surface-2 text-muted">
          <tr>
            {head.map((h, i) => (
              <th key={i} className="text-start font-medium px-3 h-8.5 whitespace-nowrap border-b border-line">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="[&>tr]:border-b [&>tr]:border-line/70 [&>tr:last-child]:border-0 [&_td]:px-3 [&_td]:py-2">{children}</tbody>
      </table>
      {empty && <div className="text-center text-faint py-8 text-[12.5px]">-</div>}
    </div>
  );
}
