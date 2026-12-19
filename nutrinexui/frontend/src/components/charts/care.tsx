import { addDays, dateKey, startOfDay, type DoseState, type TrackedDose } from "../../reminders/scheduler";
import { C, column, Legend, Plot, T } from "./base";

export const DOSE_STYLE: Record<DoseState, { label: string; color: string; hollow?: boolean }> = {
  taken: { label: "Taken", color: "#2E7D32" }, taken_late: { label: "Snoozed, then taken", color: "#F2A600" }, skipped: { label: "Skipped", color: "#A9AAB2" }, missed: { label: "Missed", color: "#C62828", hollow: true },
  due: { label: "Due now", color: "#1D1D1F", hollow: true }, snoozed: { label: "Snoozed", color: "#F2A600", hollow: true }, upcoming: { label: "Later today", color: "#C6C6CC", hollow: true },
};
const SETTLED: DoseState[] = ["taken", "taken_late", "skipped", "missed"];
const days = (n: number, now: Date) => Array.from({ length: n }, (_, i) => addDays(startOfDay(now), i - n + 1));
const short = (d: Date) => d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
const byDay = (doses: TrackedDose[]) => { const m = new Map<string, TrackedDose[]>(); doses.forEach((d) => { const k = dateKey(d.at); m.set(k, [...(m.get(k) ?? []), d]); }); return m; };

/** One dot per dose, one column per day. Missed is hollow, so it reads without colour. */
export function DoseCalendar({ doses, now, n = 30 }: { doses: TrackedDose[]; now: Date; n?: number }) {
  const map = byDay(doses), list = days(n, now), most = Math.max(1, ...[...map.values()].map((d) => d.length)), gap = 15, H = most * gap + 24;
  return (
    <>
      <Legend items={SETTLED.map((s) => ({ label: DOSE_STYLE[s].label, color: DOSE_STYLE[s].color }))} />
      <Plot height={H} label={`Doses over ${n} days: ${SETTLED.map((s) => `${doses.filter((d) => d.state === s).length} ${DOSE_STYLE[s].label.toLowerCase()}`).join(", ")}`}>
        {({ w, tip }) => {
          const bw = w / n, r = Math.min(4.6, bw / 2 - 0.8);
          return list.map((day, i) => (
            <g key={+day}>
              {(map.get(dateKey(day)) ?? []).map((d, k) => {
                const s = DOSE_STYLE[d.state], y = H - 26 - k * gap;
                return <g key={k} {...tip(<><b>{d.med.name}</b><br />{short(day)}, {d.at.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" })}<br />{s.label}{d.note && ` (${d.note})`}</>)}><rect x={i * bw} y={y - gap / 2} width={bw} height={gap} fill="transparent" /><circle cx={(i + 0.5) * bw} cy={y} r={s.hollow ? r - 1 : r} fill={s.hollow ? "#fff" : s.color} stroke={s.color} strokeWidth={s.hollow ? 2 : 0} /></g>;
              })}
              {(i === 0 || i === n - 1 || i === Math.floor(n / 2)) && <T x={i === 0 ? 0 : i === n - 1 ? w : (i + 0.5) * bw} y={H - 3} anchor={i === 0 ? "start" : i === n - 1 ? "end" : "middle"} size={12}>{i === n - 1 ? "Today" : short(day)}</T>}
            </g>
          ));
        }}
      </Plot>
    </>
  );
}

export const dailyCounts = (doses: TrackedDose[], now: Date, n = 14) => {
  const map = byDay(doses);
  return days(n, now).map((day) => { const d = map.get(dateKey(day)) ?? []; return { day: short(day), taken: d.filter((x) => x.state.startsWith("taken")).length, skipped: d.filter((x) => x.state === "skipped").length, missed: d.filter((x) => x.state === "missed").length }; });
};
export function DailyDoses({ doses, now }: { doses: TrackedDose[]; now: Date }) {
  const rows = dailyCounts(doses, now), max = Math.max(1, ...rows.map((r) => r.taken + r.skipped + r.missed)), H = 200, base = H - 24, top = 8, L = 24;
  const parts = [["taken", DOSE_STYLE.taken.color], ["skipped", DOSE_STYLE.skipped.color], ["missed", DOSE_STYLE.missed.color]] as const;
  return (
    <>
      <Legend items={parts.map(([k, color]) => ({ label: k.charAt(0).toUpperCase() + k.slice(1), color }))} />
      <Plot height={H} label={rows.map((r) => `${r.day}: ${r.taken} taken, ${r.skipped} skipped, ${r.missed} missed`).join(". ")}>
        {({ w, tip }) => {
          const bw = (w - L) / rows.length, bar = Math.min(bw * 0.6, 24);
          return (
            <>
              <line x1={L} x2={w} y1={top} y2={top} stroke={C.grid} /><T x={L - 8} y={top + 4} anchor="end" size={12}>{max}</T><T x={L - 8} y={base + 4} anchor="end" size={12}>0</T>
              {rows.map((r, i) => {
                let y = base; const x = L + i * bw + (bw - bar) / 2, shown = parts.filter(([k]) => r[k] > 0);
                return (
                  <g key={i} {...tip(<><b>{r.day}</b><br />{r.taken} taken, {r.skipped} skipped, {r.missed} missed</>)}>
                    <rect x={L + i * bw} y={top} width={bw} height={base - top} fill="transparent" />
                    {shown.map(([k, color], j) => { const h = (r[k] / max) * (base - top); y -= h; return <path key={k} d={column(x, y, bar, Math.max(h - (j ? 2 : 0), 1), j === shown.length - 1 ? 4 : 0)} fill={color} />; })}
                    {i % Math.ceil(44 / bw) === 0 && <T x={x + bar / 2} y={H - 6} anchor="middle" size={12}>{r.day}</T>}
                  </g>
                );
              })}
              <line x1={L} x2={w} y1={base} y2={base} stroke={C.axis} />
            </>
          );
        }}
      </Plot>
    </>
  );
}
