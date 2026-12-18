import type { RotationRun } from "../../api/types";
import { Swatch, C, Plot, T, Legend } from "./base";

export interface Line { label: string; values: number[]; color: string; dash?: boolean }
export function LineChart({ lines, xLabel, height = 250, format = (v) => v.toFixed(2) }: { lines: Line[]; xLabel: string; height?: number; format?: (v: number) => string }) {
  const n = Math.max(...lines.map((l) => l.values.length)), top = 10, base = height - 40, L = 38, R = 10, max = Math.max(1, ...lines.flatMap((l) => l.values));
  return (
    <>
      {lines.length > 1 && <Legend items={lines.map((l) => ({ label: l.label, color: l.color, line: true }))} />}
      <Plot height={height} label={`${lines.map((l) => `${l.label}: starts at ${format(l.values[0])}, ends at ${format(l.values.at(-1) ?? 0)}`).join(". ")}`}>
        {({ w, show, hide }) => {
          const X = (i: number) => L + (i / (n - 1)) * (w - L - R), Y = (v: number) => base - (v / max) * (base - top);
          return (
            <>
              {[0, 0.5, 1].map((f) => <g key={f}><line x1={L} x2={w - R} y1={Y(f * max)} y2={Y(f * max)} stroke={f ? C.grid : C.axis} /><T x={L - 8} y={Y(f * max) + 4} anchor="end" size={12}>{(f * max).toFixed(1)}</T></g>)}
              {[0, Math.floor((n - 1) / 2), n - 1].map((i) => <T key={i} x={X(i)} y={base + 17} anchor={i === n - 1 ? "end" : "middle"} size={12}>{i}</T>)}
              <T x={(L + w) / 2} y={height - 5} anchor="middle" size={12}>{xLabel}</T>
              {lines.map((l) => <path key={l.label} d={l.values.map((v, i) => `${i ? "L" : "M"}${X(i)} ${Y(v)}`).join("")} fill="none" stroke={l.color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />)}
              {lines.map((l) => <circle key={l.label} cx={X(l.values.length - 1)} cy={Y(l.values.at(-1) ?? 0)} r={4.5} fill={l.color} stroke="#fff" strokeWidth={2} />)}
              <rect x={L} y={0} width={Math.max(w - L - R, 1)} height={base} fill="transparent" onPointerLeave={hide}
                onPointerMove={(e) => { const r = e.currentTarget.getBoundingClientRect(); const i = Math.max(0, Math.min(n - 1, Math.round(((e.clientX - r.left) / r.width) * (n - 1)))); show(e, <><b>Cycle {i}</b>{lines.map((l) => <span key={l.label} className="block"><Swatch color={l.color} line /> {l.label} {format(l.values[i] ?? 0)}</span>)}</>); }} />
            </>
          );
        }}
      </Plot>
    </>
  );
}

export const sameRun = (a: RotationRun, b: RotationRun) => a.schedule.join() === b.schedule.join();
export const burdenLines = (rec: RotationRun, mono?: RotationRun | null): Line[] => [
  { label: rec.schedule.length > 1 ? "Recommended rotation" : rec.schedule[0], values: rec.burden_trajectory, color: C.accent },
  ...(mono && !sameRun(rec, mono) ? [{ label: `${mono.schedule[0]} alone`, values: mono.burden_trajectory, color: C.orange }] : []),
];
