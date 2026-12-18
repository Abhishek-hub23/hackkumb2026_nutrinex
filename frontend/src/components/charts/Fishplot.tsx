import type { ClonalEvolution } from "../../api/types";
import { human, pct } from "../ui";
import { C, Plot, roleColor, T } from "./base";
import { cloneName } from "./CloneTree";

/**
 * One ribbon per clone on a shared scale; thickness is the cancer cell fraction.
 * Clones are not nested: the model can project a branch above its own parent, so nesting would draw false sizes.
 */
export function Fishplot({ data }: { data: ClonalEvolution["fishplot"] }) {
  const lane = 74, top = 30, H = top + data.series.length * lane, full = 52, n = data.timepoints.length;
  return (
    <Plot height={H} label={data.series.map((s) => `${cloneName(s)}: ${s.fractions.map((f, i) => `${pct(f)} at ${human(data.timepoints[i])}`).join(", ")}`).join(". ")}>
      {({ w, tip }) => {
        const L = 92, R = 46, X = (i: number) => L + (i / Math.max(n - 1, 1)) * (w - L - R);
        return (
          <>
            {data.timepoints.map((t, i) => <g key={t}><line x1={X(i)} x2={X(i)} y1={top - 8} y2={H} stroke={i ? C.soft : C.axis} strokeWidth={i ? 1.5 : 1} strokeDasharray={i ? "6 4" : undefined} /><T x={X(i)} y={14} anchor={i === 0 ? "start" : "end"} size={13} fill={C.ink}>{i ? "Projected (model)" : human(t)}</T></g>)}
            {data.series.map((s, k) => {
              const cy = top + k * lane + lane / 2, h = s.fractions.map((f) => Math.max(f * full, 1.5) / 2);
              let up = `M${X(0)} ${cy - h[0]}`, down = "";
              for (let i = 1; i < n; i++) {
                const m = (X(i - 1) + X(i)) / 2;
                up += `C${m} ${cy - h[i - 1]} ${m} ${cy - h[i]} ${X(i)} ${cy - h[i]}`;
                down = `C${m} ${cy + h[i]} ${m} ${cy + h[i - 1]} ${X(i - 1)} ${cy + h[i - 1]}` + down;
              }
              return (
                <g key={s.clone_id} {...tip(<><b>{cloneName(s)}</b>{s.fractions.map((f, i) => <span key={i}><br />{i ? "Projected" : human(data.timepoints[i])}: {pct(f)} of cells</span>)}</>)}>
                  <rect x={0} y={top + k * lane} width={w} height={lane} fill="transparent" />
                  <path d={`${up}L${X(n - 1)} ${cy + h[n - 1]}${down}Z`} fill={roleColor(s.role)} fillOpacity={0.85} />
                  <T x={0} y={cy - 1} fill={C.ink} weight={600}>{cloneName(s)}</T><T x={0} y={cy + 15} size={12}>{pct(s.fractions[0])}</T>
                  <T x={w} y={cy + 4} anchor="end" fill={C.ink}>{pct(s.fractions[n - 1])}</T>
                </g>
              );
            })}
          </>
        );
      }}
    </Plot>
  );
}
