import { motion, useReducedMotion } from "framer-motion";
import type { FoodArtKind } from "../diet/catalog";

const INK = "#1D1D1F", LEAF = "#5C9E5F";
const stroke = { fill: "none", strokeWidth: 2.5, strokeLinecap: "round" as const };
export function FoodArt({ kind, color, size = 72 }: { kind: FoodArtKind; color: string; size?: number }) {
  const still = useReducedMotion();
  const bob = still ? {} : { animate: { y: [0, -2.5, 0] }, transition: { duration: 3, repeat: Infinity, ease: "easeInOut" as const } };
  const steam = (i: number) => (still ? {} : { animate: { y: [2, -4], opacity: [0, 0.8, 0] }, transition: { duration: 2.6, delay: i * 0.6, repeat: Infinity } });
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden className="shrink-0 overflow-visible">
      <ellipse cx={32} cy={57} rx={18} ry={2.5} fill={INK} opacity={0.07} />
      {kind === "bowl" && <>{[24, 32, 40].map((x, i) => <motion.path key={x} d={`M${x} 18c-3-4 3-6 0-10`} {...stroke} stroke="#B9BAC1" {...steam(i)} />)}<ellipse cx={32} cy={30} rx={23} ry={7} fill={color} /><path d="M9 30c0 14 9 24 23 24s23-10 23-24c0 4-10 7-23 7S9 34 9 30z" fill={INK} /></>}
      {kind !== "bowl" && <motion.g {...bob}>
        {kind === "leaf" && <><path d="M32 54C10 44 12 20 32 8c20 12 22 36 0 46z" fill={color} /><path d="M32 54V20M32 34l-8-7M32 42l9-8" {...stroke} stroke="#fff" opacity={0.75} /></>}
        {kind === "root" && <><path d="M32 56c-7-8-14-22-12-30 3-8 21-8 24 0 2 8-5 22-12 30z" fill={color} /><path d="M32 20c-2-6-8-9-12-9 1 6 5 10 12 9zM32 20c1-7 6-12 12-12 0 7-5 12-12 12z" fill={LEAF} /><path d="M24 32h7M35 40h6" {...stroke} stroke="#fff" opacity={0.7} /></>}
        {kind === "fruit" && <><circle cx={32} cy={36} r={19} fill={color} /><path d="M32 18c0-5 2-9 6-11" {...stroke} stroke={INK} /><path d="M33 15c-6 1-11-2-13-7 7-1 12 1 13 7z" fill={LEAF} /><path d="M20 34c1-6 4-9 8-10" {...stroke} stroke="#fff" opacity={0.7} /></>}
        {kind === "nut" && <><path d="M32 8c14 8 18 22 14 34-3 9-9 13-14 13s-11-4-14-13C14 30 18 16 32 8z" fill={color} /><path d="M32 16v30M25 24c-2 7-1 14 2 20M39 24c2 7 1 14-2 20" {...stroke} stroke="#fff" opacity={0.6} /></>}
        {kind === "glass" && <><path d="M17 24h30l-3.4 29a3 3 0 0 1-3 2.600H23.400a3 3 0 0 1-3-2.600z" fill={color} /><path d="M15 10h34l-5 44a3 3 0 0 1-3 2.700H23a3 3 0 0 1-3-2.700z" {...stroke} stroke={INK} /></>}
        {kind === "egg" && <><path d="M32 8c11 0 18 18 18 29 0 11-8 18-18 18s-18-7-18-18C14 26 21 8 32 8z" fill="#fff" stroke={INK} strokeWidth={2.500} /><circle cx={32} cy={38} r={9} fill={color} /></>}
        {kind === "fish" && <><path d="M6 33c9-15 27-18 40-4l12-9v26l-12-9C33 51 15 48 6 33z" fill={color} /><circle cx={18} cy={30} r={2.500} fill="#fff" /><path d="M30 26c4 4 4 10 0 14" {...stroke} stroke="#fff" opacity={0.7} /></>}
      </motion.g>}
    </svg>
  );
}
