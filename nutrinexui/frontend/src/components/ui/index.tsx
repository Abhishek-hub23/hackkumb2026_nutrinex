import { motion } from "framer-motion";
import { AlertTriangle, Check, Table2, X } from "lucide-react";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { ApiError } from "../../api/client";

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");
export const pct = (v: number, d = 0) => `${(v * 100).toFixed(d)}%`;
export const int = (v: number) => Math.round(v).toLocaleString("en-IN");
export const human = (s: string) => { const t = s.replace(/_/g, " "); return t.charAt(0).toUpperCase() + t.slice(1); };
export const bytes = (b: number) => (b > 1e6 ? `${(b / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1e3))} KB`);

type Tone = "neutral" | "accent" | "good" | "warn" | "bad";
const TONES: Record<Tone, string> = {
  neutral: "bg-ink/[0.05] text-soft", accent: "bg-accent/10 text-accent", good: "bg-good/10 text-good", warn: "bg-warnbg text-warn", bad: "bg-bad/10 text-bad",
};
export const Chip = ({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) => (
  <span className={cx("inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2.5 py-0.5 text-[13px] font-medium", TONES[tone])}>{children}</span>
);
export const PassChip = ({ ok, yes, no }: { ok: boolean; yes: string; no: string }) => (
  <Chip tone={ok ? "good" : "warn"}>{ok ? <Check size={13} aria-hidden /> : <AlertTriangle size={13} aria-hidden />}{ok ? yes : no}</Chip>
);

export const PageTitle = ({ title, sub, action }: { title: string; sub?: ReactNode; action?: ReactNode }) => (
  <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
    <div className="max-w-2xl"><h1 className="text-[30px] font-semibold leading-tight">{title}</h1>{sub && <p className="mt-1.5 text-soft">{sub}</p>}</div>
    {action}
  </div>
);

export const Stat = ({ label, value, unit, chip, pending }: { label: string; value: ReactNode; unit?: string; chip?: ReactNode; pending?: boolean }) => (
  <div className="min-w-0">
    <div className="text-[14px] text-soft">{label}</div>
    {pending ? <Skeleton className="mt-2 h-9 w-24" /> : (
      <div className="mt-1 text-[32px] font-semibold leading-tight tracking-[-0.03em]">{value}{unit && <span className="ml-1 text-[16px] font-medium tracking-normal text-soft">{unit}</span>}</div>
    )}
    {chip && <div className="mt-2">{chip}</div>}
  </div>
);
export const StatStrip = ({ children }: { children: ReactNode }) => (
  <div className="mb-8 grid grid-cols-2 gap-x-6 gap-y-7 border-y border-line py-6 lg:grid-cols-4">{children}</div>
);

export const Skeleton = ({ className }: { className?: string }) => <div aria-hidden className={cx("animate-pulse rounded-lg bg-ink/[0.06]", className)} />;

export const Notice = ({ tone = "warn", title, children }: { tone?: "warn" | "bad" | "neutral" | "good"; title?: string; children?: ReactNode }) => (
  <div role={tone === "bad" ? "alert" : undefined} className={cx("rounded-card px-5 py-4 text-[15px]", tone === "warn" ? "bg-warnbg" : tone === "bad" ? "bg-bad/[0.07]" : tone === "good" ? "bg-good/[0.07]" : "bg-canvas")}>
    {title && <p className={cx("font-semibold", tone === "warn" ? "text-warn" : tone === "bad" ? "text-bad" : tone === "good" ? "text-good" : "text-ink")}>{title}</p>}
    {children && <div className={cx("text-ink/85", title && "mt-1")}>{children}</div>}
  </div>
);
export const ErrorBox = ({ error }: { error: unknown }) => (
  <Notice tone="bad" title={error instanceof ApiError && error.quality ? "This file cannot be used" : "That did not work"}>{error instanceof Error ? error.message : "Unknown error"}</Notice>
);
export const Empty = ({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) => (
  <div className="rounded-card bg-canvas px-6 py-12 text-center">
    <h2 className="text-[18px] font-semibold">{title}</h2>
    {children && <div className="mx-auto mt-1.5 max-w-md text-soft">{children}</div>}
    {action && <div className="mt-5">{action}</div>}
  </div>
);
export const DeviceNote = () => <p className="mt-10 text-[13px] text-soft">Stored on this device (demo)</p>;

export interface TableData { head: string[]; rows: (string | number)[][] }
export const DataTable = ({ data }: { data: TableData }) => (
  <div className="max-h-80 overflow-auto">
    <table className="num w-full text-left text-[14px]">
      <thead className="sticky top-0 bg-white text-soft"><tr>{data.head.map((h) => <th key={h} className="border-b border-line py-2 pr-4 font-medium">{h}</th>)}</tr></thead>
      <tbody>{data.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className="border-b border-line/70 py-1.5 pr-4">{c}</td>)}</tr>)}</tbody>
    </table>
  </div>
);

/** A titled figure. Passing `table` adds a switch to the same numbers as text. */
export function Figure({ title, sub, table, children, className, aside }: { title: string; sub?: ReactNode; table?: TableData; children: ReactNode; className?: string; aside?: ReactNode }) {
  const [asTable, setAsTable] = useState(false);
  return (
    <section className={cx("card min-w-0", className)} aria-label={title}>
      <div className="mb-4 flex items-start justify-between gap-3">
        <div><h2 className="text-[17px] font-semibold">{title}</h2>{sub && <p className="mt-0.5 text-[14px] text-soft">{sub}</p>}</div>
        <div className="flex shrink-0 items-center gap-2">
          {aside}
          {table && (
            <button type="button" onClick={() => setAsTable(!asTable)} aria-pressed={asTable} title={asTable ? "Show chart" : "Show as table"} aria-label={`${title}: show as table`}
              className={cx("grid h-9 w-9 place-items-center rounded-full transition-colors", asTable ? "bg-accent/10 text-accent" : "text-soft hover:bg-ink/[0.05]")}><Table2 size={17} /></button>
          )}
        </div>
      </div>
      {asTable && table ? <DataTable data={table} /> : children}
    </section>
  );
}

export function Segmented<T extends string>({ options, value, onChange, label }: { options: { value: T; label: string }[]; value: T; onChange: (v: T) => void; label: string }) {
  const id = useId();
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-full bg-ink/[0.06] p-1">
      {options.map((o) => (
        <button key={o.value} type="button" role="radio" aria-checked={o.value === value} onClick={() => onChange(o.value)} className="relative min-h-[34px] rounded-full px-4 text-[15px] font-medium sm:px-5">
          {o.value === value && <motion.span layoutId={id} className="absolute inset-0 rounded-full bg-white shadow-sm" transition={{ type: "spring", stiffness: 500, damping: 38 }} />}
          <span className={cx("relative", o.value === value ? "text-accent" : "text-soft")}>{o.label}</span>
        </button>
      ))}
    </div>
  );
}

export function Drawer({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { const d = ref.current; if (!d) return; if (open && !d.open) d.showModal(); if (!open && d.open) d.close(); }, [open]);
  return (
    <dialog ref={ref} onClose={onClose} onClick={(e) => e.target === ref.current && onClose()} aria-label={title}
      className="m-0 ml-auto h-dvh max-h-none w-full max-w-xl bg-white p-0 text-ink shadow-2xl backdrop:bg-ink/25">
      {open && (
        <div className="flex h-full flex-col">
          <div className="flex items-center justify-between border-b border-line px-6 py-4"><h2 className="text-[18px] font-semibold">{title}</h2>
            <button type="button" onClick={onClose} aria-label="Close" className="grid h-9 w-9 place-items-center rounded-full hover:bg-ink/[0.05]"><X size={18} /></button></div>
          <div className="flex-1 overflow-y-auto px-6 py-5">{children}</div>
        </div>
      )}
    </dialog>
  );
}

export const Field = ({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) => (
  <label className="block"><span className="mb-1.5 block text-[14px] font-medium">{label}</span>{children}{hint && <span className="mt-1 block text-[13px] text-soft">{hint}</span>}</label>
);
export const Toggle = ({ on, onClick, children }: { on: boolean; onClick: () => void; children: ReactNode }) => (
  <button type="button" aria-pressed={on} onClick={onClick} className={cx("min-h-[40px] rounded-full border px-4 text-[15px] transition-colors", on ? "border-accent bg-accent/10 font-medium text-accent" : "border-line hover:bg-canvas")}>{children}</button>
);
export const Disclosure = ({ label, children }: { label: string; children: ReactNode }) => (
  <details className="group"><summary className="cursor-pointer list-none text-[15px] font-medium text-accent">{label}<span aria-hidden className="ml-1 inline-block transition-transform group-open:rotate-90">›</span></summary><div className="pt-3">{children}</div></details>
);
