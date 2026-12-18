import { motion, type TargetAndTransition } from "framer-motion";
import type { ReactNode } from "react";

/** Small silent loops, drawn in code so they work offline. `on` false shows the first frame. */
type P = { on: boolean };
const A = "rgb(var(--accent))", INK = "#1D1D1F", PALE = "#D3E9E5", WARM = "#F2A65A";
const loop = (on: boolean, frames: Record<string, number[]>, duration = 4, delay = 0) => (on ? { animate: frames as TargetAndTransition, transition: { duration, delay, repeat: Infinity, ease: "easeInOut" as const } } : {});
const line = { fill: "none", strokeWidth: 3, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };
const origin = { transformBox: "fill-box" as const, transformOrigin: "center" };

/** An upright double helix, two turns long. */
function Strand({ x = 48, color = A, children }: { x?: number; color?: string; children?: ReactNode }) {
  const pts = Array.from({ length: 33 }, (_, i) => ({ y: 10 + i * 2.4, o: Math.sin((i / 32) * Math.PI * 3) * 13 }));
  const d = (s: number) => pts.map((p, i) => `${i ? "L" : "M"}${(x + s * p.o).toFixed(1)} ${p.y}`).join("");
  return <g>{pts.filter((p, i) => i % 3 === 0 && Math.abs(p.o) > 4).map((p) => <line key={p.y} x1={x - p.o} x2={x + p.o} y1={p.y} y2={p.y} stroke={PALE} strokeWidth={3} />)}<path d={d(1)} {...line} stroke={color} /><path d={d(-1)} {...line} stroke={INK} />{children}</g>;
}

const Magnifier = ({ on }: P) => (
  <><clipPath id="nx-lens"><rect x={4} y={18} width={88} height={60} rx={10} /></clipPath>
    <g clipPath="url(#nx-lens)"><motion.g {...loop(on, { x: [0, -44] }, 5)}>{Array.from({ length: 13 }, (_, i) => <g key={i}><line x1={8 + i * 11} x2={8 + i * 11} y1={34} y2={62} stroke={PALE} strokeWidth={4} /><circle cx={8 + i * 11} cy={34} r={4} fill={i % 4 === 2 ? WARM : A} /><circle cx={8 + i * 11} cy={62} r={4} fill={INK} /></g>)}</motion.g></g>
    <motion.g {...loop(on, { scale: [1, 1.06, 1] }, 2.5)} style={origin}><circle cx={48} cy={46} r={21} {...line} stroke={INK} fill="#fff" fillOpacity={0.35} /><path d="M63 61l14 15" {...line} strokeWidth={6} stroke={INK} /></motion.g></>
);
const Fingerprint = ({ on }: P) => (
  <>{[7, 14, 21, 28, 35].flatMap((r, ring) => Array.from({ length: 6 + ring * 4 }, (_, i, ) => { const a = Math.PI * (0.85 + (1.3 * i) / (5 + ring * 4)); return <motion.circle key={`${r}-${i}`} cx={48 + r * 0.82 * Math.cos(a)} cy={54 + r * 1.1 * Math.sin(a)} r={2} fill={ring % 2 ? INK : A} {...loop(on, { opacity: [0.15, 1, 1, 0.15] }, 4.5, ring * 0.22)} />; }))}
    {[0, 1, 2, 3].map((k) => <motion.path key={k} d={`M${42 - k * 7} ${58 + k * 2}q${6 + k * 7} ${16 + k * 2} ${12 + k * 14} 0`} {...line} strokeWidth={2.5} stroke={k % 2 ? INK : A} strokeDasharray="1 6" {...loop(on, { opacity: [0.15, 1, 1, 0.15] }, 4.5, k * 0.22)} />)}</>
);
const Repair = ({ on }: P) => (
  <><motion.g {...loop(on, { y: [0, -3, 0, 0] }, 4)}><path d="M36 8v30M60 8v30" {...line} stroke={A} strokeWidth={4} />{[14, 22, 30].map((y) => <line key={y} x1={38} x2={58} y1={y} y2={y} stroke={PALE} strokeWidth={4} />)}</motion.g>
    <motion.g {...loop(on, { y: [0, 3, 0, 0] }, 4)}><path d="M36 58v30M60 58v30" {...line} stroke={A} strokeWidth={4} />{[66, 74, 82].map((y) => <line key={y} x1={38} x2={58} y1={y} y2={y} stroke={PALE} strokeWidth={4} />)}</motion.g>
    <motion.g {...loop(on, { x: [22, 0, 0, 22] }, 4)}><rect x={52} y={41} width={22} height={14} rx={5} fill={INK} /><path d="M52 45h-6M52 51h-6" {...line} stroke={INK} /></motion.g>
    <motion.circle cx={63} cy={48} r={3.5} fill={WARM} {...loop(on, { opacity: [1, 1, 0.2, 1, 0.2, 1] }, 4)} /></>
);
const Spellcheck = ({ on }: P) => (
  <>{[0, 1].flatMap((row) => "ACGTGA".split("").map((ch, i) => { const bad = (row === 0 && i === 2) || (row === 1 && i === 4), x = 12 + i * 14, y = 38 + row * 30; return <motion.g key={`${row}${i}`} {...loop(on, { opacity: [0.12, 1, 1, 1] }, 5, (row * 6 + i) * 0.14)}><text x={x} y={y} fontSize={16} fontWeight={600} textAnchor="middle" fill={INK}>{ch}</text><path d={`M${x - 5} ${y + 7}h10`} {...line} stroke={bad ? WARM : A} /></motion.g>; }))}</>
);
const Copier = ({ on }: P) => (
  <><motion.g {...loop(on, { y: [0, 24, 24], opacity: [0.4, 1, 0] }, 3.2)}><rect x={30} y={40} width={36} height={26} rx={3} fill="#fff" stroke={INK} strokeWidth={2.5} /><path d="M36 48h16M36 55h22" {...line} stroke={PALE} /><path d="M58 45l1.4 3 3.2.4-2.3 2.2.6 3.2-2.9-1.5-2.9 1.5.6-3.2-2.3-2.2 3.2-.4z" fill={WARM} /></motion.g>
    <rect x={16} y={22} width={64} height={26} rx={7} fill={A} /><rect x={26} y={12} width={44} height={10} rx={3} fill={PALE} /><motion.circle cx={70} cy={31} r={3} fill="#fff" {...loop(on, { opacity: [1, 0.2, 1] }, 1.6)} /><path d="M26 42h44" {...line} stroke={INK} /></>
);
const Stamp = ({ on }: P) => (
  <><path d="M10 76h76" {...line} stroke={PALE} strokeWidth={10} /><path d="M10 76h76" {...line} stroke={A} /><motion.ellipse cx={48} cy={76} rx={11} ry={4} fill={WARM} {...loop(on, { opacity: [0, 0, 1, 1, 0] }, 4)} />
    <motion.g {...loop(on, { y: [0, 0, 16, 0, 0] }, 4)}><circle cx={48} cy={18} r={9} fill={INK} /><path d="M44 24h8l3 18H41z" fill={INK} /><rect x={32} y={41} width={32} height={11} rx={3} fill={A} /></motion.g></>
);
const Clock = ({ on }: P) => (
  <><circle cx={48} cy={48} r={36} {...line} stroke={INK} />{Array.from({ length: 12 }, (_, i) => { const a = (i * Math.PI) / 6; return <circle key={i} cx={48 + 29 * Math.cos(a)} cy={48 + 29 * Math.sin(a)} r={1.8} fill={A} />; })}
    <motion.g {...loop(on, { rotate: [0, 360] }, 6)} style={{ transformBox: "view-box", transformOrigin: "48px 48px" }}><path d="M45 46h6M45 33h6" {...line} strokeWidth={2} stroke={PALE} /><path d="M43 48c0-7 10-7 10-13s-10-6-10-13" {...line} stroke={A} /><path d="M53 48c0-7-10-7-10-13s10-6 10-13" {...line} stroke={INK} /></motion.g><circle cx={48} cy={48} r={4} fill={INK} /></>
);
const Scissors = ({ on }: P) => (
  <><path d="M8 66h80" {...line} stroke={PALE} strokeWidth={14} />{["A", "C", "G", "T"].map((c, i) => <text key={c} x={18 + i * 20} y={71} fontSize={14} fontWeight={600} textAnchor="middle" fill={INK}>{c}</text>)}
    <motion.g {...loop(on, { y: [0, -14, -14, 0], rotate: [0, 8, 8, 0] }, 4)} style={origin}><rect x={50} y={56} width={16} height={20} rx={4} fill={A} /><text x={58} y={71} fontSize={14} fontWeight={600} textAnchor="middle" fill="#fff">G</text></motion.g>
    <g transform="translate(38 12)"><motion.path d="M0 4L13 26" {...line} stroke={INK} {...loop(on, { rotate: [0, 9, 0, 9, 0] }, 4)} style={origin} /><motion.path d="M13 4L0 26" {...line} stroke={INK} {...loop(on, { rotate: [0, -9, 0, -9, 0] }, 4)} style={origin} /><circle cx={0} cy={1} r={4.5} {...line} stroke={A} /><circle cx={13} cy={1} r={4.5} {...line} stroke={A} /></g></>
);
const Sparks = ({ on }: P) => (
  <><Strand />{[[14, 24, 20, 8], [82, 40, -20, 6], [12, 66, 22, -4], [84, 76, -22, -6]].map(([x, y, dx, dy], i) => <motion.path key={i} d={`M${x} ${y - 6}l2 4 4 2-4 2-2 4-2-4-4-2 4-2z`} fill={WARM} {...loop(on, { x: [0, dx, 0], y: [0, dy, 0], opacity: [1, 0.5, 1] }, 3, i * 0.45)} />)}</>
);
const Smoke = ({ on }: P) => (
  <><Strand x={66} />{[0, 1, 2].map((i) => <motion.path key={i} d={`M${8 + i * 10} ${84 - i * 4}c-6-12 10-16 4-28s8-14 4-26`} {...line} stroke="#B9BAC1" strokeWidth={4} {...loop(on, { x: [0, 14, 26], opacity: [0.7, 0.45, 0] }, 5, i * 0.7)} />)}</>
);
const Sun = ({ on }: P) => (
  <><Strand x={72} /><circle cx={24} cy={26} r={11} fill={WARM} />{[0, 1, 2, 3].map((i) => <motion.path key={i} d={`M${37 + i * 1.5} ${25 + i * 10}l${14 - i * 1.5} ${6 + i * 3}`} {...line} stroke={WARM} {...loop(on, { x: [0, 8, 0], opacity: [1, 0.25, 1] }, 3, i * 0.3)} />)}{[180, 225, 270, 135].map((a) => <line key={a} x1={24 + 15 * Math.cos((a * Math.PI) / 180)} y1={26 + 15 * Math.sin((a * Math.PI) / 180)} x2={24 + 20 * Math.cos((a * Math.PI) / 180)} y2={26 + 20 * Math.sin((a * Math.PI) / 180)} {...line} stroke={WARM} />)}</>
);
const Helix = ({ on }: P) => <motion.g {...loop(on, { scaleX: [1, 0.15, 1] }, 5)} style={origin}><Strand /></motion.g>;
const Tree = ({ on }: P) => (
  <><path d="M14 86h68" {...line} stroke={PALE} /><motion.path d="M48 86V34" {...line} strokeWidth={6} stroke={INK} {...loop(on, { pathLength: [0.15, 1, 1, 1] }, 5)} />
    <motion.path d="M48 60C48 46 30 48 26 36" {...line} stroke={INK} {...loop(on, { pathLength: [0, 0, 1, 1] }, 5)} /><motion.path d="M48 52c0-14 18-10 22-24" {...line} stroke={INK} {...loop(on, { pathLength: [0, 0, 1, 1] }, 5, 0.3)} />
    <motion.circle cx={48} cy={24} r={12} fill={A} style={origin} {...loop(on, { scale: [0.2, 1, 1, 1] }, 5)} /><motion.circle cx={24} cy={29} r={8} fill={A} fillOpacity={0.7} style={origin} {...loop(on, { scale: [0, 0, 0.3, 1, 1] }, 5)} /><motion.circle cx={72} cy={21} r={7} fill={A} fillOpacity={0.7} style={origin} {...loop(on, { scale: [0, 0, 0.3, 1, 1] }, 5, 0.3)} /></>
);
const Network = ({ on }: P) => (
  <><path d="M14 48L34 22L62 22L82 48M34 22L48 48L62 22M14 48H82M14 48L34 74H62L82 48" {...line} strokeWidth={2} stroke={PALE} /><motion.path d="M14 48L34 74L62 74L82 48" {...line} stroke={A} {...loop(on, { pathLength: [0, 1, 1], opacity: [1, 1, 0.2] }, 4)} />
    {[[14, 48], [34, 22], [62, 22], [82, 48], [34, 74], [62, 74]].map(([x, y]) => <circle key={`${x}${y}`} cx={x} cy={y} r={6.5} fill={A} />)}<motion.circle cx={48} cy={48} r={8} fill={WARM} {...loop(on, { opacity: [1, 0.3, 0.3, 1] }, 4)} /></>
);
const Book = ({ on }: P) => (
  <><path d="M48 34C38 24 22 24 10 28v48c12-4 28-4 38 6 10-10 26-10 38-6V28c-12-4-28-4-38 6z" {...line} fill="#fff" stroke={INK} /><path d="M48 34v48" {...line} stroke={INK} /><path d="M20 42h16M20 52h16M20 62h12" {...line} stroke={PALE} /><motion.path d="M58 54l7 7 13-16" {...line} strokeWidth={5} stroke={A} {...loop(on, { pathLength: [0, 1, 1, 1] }, 4)} /></>
);
const Question = ({ on }: P) => (
  <motion.g {...loop(on, { y: [0, -4, 0] }, 3)}><path d="M20 14h56a10 10 0 0 1 10 10v34a10 10 0 0 1-10 10H46L30 84V68H20a10 10 0 0 1-10-10V24a10 10 0 0 1 10-10z" fill={PALE} /><path d="M39 33c1-12 19-11 18 0-1 7-9 7-9 14" {...line} strokeWidth={5} stroke={A} /><motion.circle cx={48} cy={57} r={3.5} fill={A} {...loop(on, { scale: [1, 1.5, 1] }, 3)} style={origin} /></motion.g>
);

const ANIMATIONS = {
  magnifier: [Magnifier, "DNA letters moving under a magnifying glass"], fingerprint: [Fingerprint, "A fingerprint forming from small dots"], repair: [Repair, "A repair tool trying to join a broken strand of DNA and stopping"],
  spellcheck: [Spellcheck, "Letters being checked one by one, with a few left as typos"], copier: [Copier, "A copier printing pages with a small typo on each"], stamp: [Stamp, "A stamp pressing a small mark onto DNA"], clock: [Clock, "A clock with a strand of DNA as its hand"],
  scissors: [Scissors, "Small scissors lifting a letter out of a row"], sparks: [Sparks, "Small sparks bouncing off a strand of DNA"], smoke: [Smoke, "Wisps of smoke drifting past a strand of DNA"], sun: [Sun, "Sun rays reaching a strand of DNA"], helix: [Helix, "A strand of DNA turning slowly"],
  tree: [Tree, "A small tree growing a trunk and then two branches"], network: [Network, "Connected dots, with the signal finding a way around one faded dot"], book: [Book, "An open book with a tick appearing"], question: [Question, "A speech bubble with a question mark"],
} as const satisfies Record<string, readonly [(p: P) => ReactNode, string]>;
export type AnimationName = keyof typeof ANIMATIONS;
export const animationLabel = (n: AnimationName) => ANIMATIONS[n][1];
export function Animation({ name, on }: { name: AnimationName; on: boolean }) {
  const Draw = ANIMATIONS[name][0];
  return <svg key={String(on)} viewBox="0 0 96 96" className="h-full w-full overflow-visible" aria-hidden><Draw on={on} /></svg>;
}
