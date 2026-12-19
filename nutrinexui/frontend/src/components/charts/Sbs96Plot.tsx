import { C, column, Plot, T } from "./base";

export const SUBS = ["C>A", "C>G", "C>T", "T>A", "T>C", "T>G"];
const BASES = ["A", "C", "G", "T"];
/** Canonical COSMIC order. The API sends non-zero channels only. */
export const CHANNELS = SUBS.flatMap((s) => BASES.flatMap((a) => BASES.map((b) => `${a}[${s}]${b}`)));
export const profileValues = (p: Record<string, number>) => CHANNELS.map((c) => p[c] ?? 0);
/** The colour blocks every COSMIC figure uses. */
export const SUB_COLORS = ["#1EBFF0", "#1D1D1F", "#E62725", "#C2C2C8", "#8CC63F", "#EDA6BC"];

export function Sbs96Plot({ profile, resolution }: { profile: Record<string, number>; resolution: "SBS96" | "SBS6" }) {
  const six = resolution === "SBS6";
  const keys = six ? SUBS : CHANNELS;
  const vals = keys.map((k) => profile[k] ?? 0);
  const max = Math.max(1, ...vals);
  const per = six ? 1 : 16;
  const H = 230, top = 34, base = H - 8, L = 36;
  return (
    <Plot height={H} label={`${keys.length}-channel mutation profile. Tallest channel ${keys[vals.indexOf(max)] ?? "none"} with ${max} mutations.`}>
      {({ w, tip }) => {
        const bw = (w - L) / keys.length;
        return (
          <>
            {[0.5, 1].map((f) => <g key={f}><line x1={L} x2={w} y1={base - f * (base - top)} y2={base - f * (base - top)} stroke={C.grid} /><T x={L - 8} y={base - f * (base - top) + 4} anchor="end" size={12}>{Math.round(max * f)}</T></g>)}
            <line x1={L} x2={w} y1={base} y2={base} stroke={C.axis} />
            {SUBS.map((s, i) => <g key={s}><rect x={L + i * per * bw + 1} y={20} width={Math.max(per * bw - 3, 1)} height={4} rx={2} fill={SUB_COLORS[i]} /><T x={L + (i + 0.5) * per * bw} y={13} anchor="middle" size={13} fill={C.ink} weight={600}>{s}</T></g>)}
            {vals.map((v, i) => {
              const h = (v / max) * (base - top), x = L + i * bw, bar = Math.min(bw * 0.72, 24);
              return (
                <g key={keys[i]} {...tip(<><b>{keys[i]}</b><br />{v} mutations</>)}>
                  <rect x={x} y={top} width={bw} height={base - top} fill="transparent" />
                  {v > 0 && <path d={column(x + (bw - bar) / 2, base - h, bar, h, six ? 4 : 2)} fill={SUB_COLORS[Math.floor(i / per)]} />}
                </g>
              );
            })}
          </>
        );
      }}
    </Plot>
  );
}
