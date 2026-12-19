import { useMemo } from "react";
import type { PathwayRow } from "../../api/types";
import { C, Legend, Plot, T } from "./base";

interface Node { id: string; hub: boolean; mutated: boolean; links: string[]; x: number; y: number }
const W = 100, H = 60;

/** A small fixed-step force layout: same input, same picture. */
export function networkLayout(rows: PathwayRow[], perHub = 9): Node[] {
  const nodes = new Map<string, Node>();
  rows.forEach((p, i) => nodes.set(`p:${p.pathway}`, { id: `p:${p.pathway}`, hub: true, mutated: false, links: [], x: ((i + 0.5) / rows.length) * W, y: i % 2 ? 42 : 18 }));
  rows.forEach((p, i) => {
    const half = Math.ceil(perHub / 2), mut = p.mutated_genes.slice(0, Math.max(half, perHub - p.implicated_by_propagation.length)), imp = p.implicated_by_propagation.slice(0, perHub - mut.length);
    [...mut.map((g) => [g, true] as const), ...imp.map((g) => [g, false] as const)].forEach(([g, m], k, all) => {
      const id = `g:${g}`, hub = nodes.get(`p:${p.pathway}`)!, a = (k / all.length) * 2 * Math.PI + i;
      const n = nodes.get(id) ?? { id, hub: false, mutated: m, links: [], x: hub.x + Math.cos(a) * 11, y: hub.y + Math.sin(a) * 11 };
      n.links.push(hub.id); n.mutated ||= m; nodes.set(id, n);
    });
  });
  const all = [...nodes.values()];
  for (let step = 0; step < 220; step++) {
    const k = 0.5 * (1 - step / 220);
    for (let i = 0; i < all.length; i++) for (let j = i + 1; j < all.length; j++) {
      const a = all[i], b = all[j], dx = b.x - a.x || 0.01, dy = b.y - a.y || 0.01, d = Math.hypot(dx, dy), want = a.hub && b.hub ? 30 : 8.5;
      if (d < want) { const f = ((want - d) / d) * 0.5 * k; a.x -= dx * f; a.y -= dy * f; b.x += dx * f; b.y += dy * f; }
    }
    for (const n of all) for (const l of n.links) { const h = nodes.get(l)!; const dx = h.x - n.x, dy = h.y - n.y, d = Math.hypot(dx, dy) || 1, f = ((d - 11) / d) * 0.16 * k; n.x += dx * f; n.y += dy * f; h.x -= dx * f * 0.1; h.y -= dy * f * 0.1; }
    // Keep genes clear of the pathway name, which is wider than it is tall.
    for (const n of all) if (!n.hub) for (const h of all) if (h.hub) {
      const dy = n.y - h.y;
      if (Math.abs(n.x - h.x) < h.id.length * 0.42 + 2 && Math.abs(dy) < 7) n.y = h.y + (dy < 0 ? -7 : 7);
    }
    for (const n of all) { n.x = Math.max(4, Math.min(W - 4, n.x)); n.y = Math.max(4, Math.min(H - 4, n.y)); }
  }
  return all;
}

export function PathwayNetwork({ rows }: { rows: PathwayRow[] }) {
  const nodes = useMemo(() => networkLayout(rows), [rows]);
  const at = new Map(nodes.map((n) => [n.id, n]));
  const height = 400;
  return (
    <>
      <Legend items={[{ label: "Pathway", color: C.ink }, { label: "Mutated gene", color: C.accent }, { label: "Not mutated, implicated through the network", color: C.orange }]} />
      <Plot height={height} label={rows.map((r) => `${r.pathway}: ${r.mutated_genes.length} mutated genes, ${r.implicated_by_propagation.length} implicated through the network`).join(". ")}>
        {({ w, tip }) => {
          const X = (n: Node) => (n.x / W) * w, Y = (n: Node) => (n.y / H) * height;
          return (
            <>
              {nodes.flatMap((n) => n.links.map((l) => { const h = at.get(l)!; return <line key={n.id + l} x1={X(n)} y1={Y(n)} x2={X(h)} y2={Y(h)} stroke={C.axis} strokeWidth={1} />; }))}
              {nodes.filter((n) => !n.hub).map((n) => (
                <g key={n.id} {...tip(<><b>{n.id.slice(2)}</b><br />{n.mutated ? "Mutated in this tumour" : "Not mutated, implicated through the network"}<br />{n.links.map((l) => l.slice(2)).join(", ")}</>)}>
                  <circle cx={X(n)} cy={Y(n)} r={14} fill="transparent" />
                  <circle cx={X(n)} cy={Y(n)} r={5.5} fill={n.mutated ? C.accent : "#fff"} stroke={n.mutated ? "#fff" : C.orange} strokeWidth={2} />
                  {w > 560 && <T x={X(n)} y={Y(n) + 17} anchor="middle" size={11}>{n.id.slice(2)}</T>}
                </g>
              ))}
              {nodes.filter((n) => n.hub).map((n) => {
                const name = n.id.slice(2), tw = Math.min(name.length * 6.7 + 20, w - 8), x = Math.max(tw / 2 + 2, Math.min(w - tw / 2 - 2, X(n)));
                return <g key={n.id}><rect x={x - tw / 2} y={Y(n) - 13} width={tw} height={26} rx={13} fill={C.ink} /><T x={x} y={Y(n) + 4.5} anchor="middle" size={12.5} fill="#fff" weight={600}>{name}</T></g>;
              })}
            </>
          );
        }}
      </Plot>
    </>
  );
}
