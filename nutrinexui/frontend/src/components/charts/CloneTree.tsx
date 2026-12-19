import type { Clone, ClonalEvolution } from "../../api/types";
import { int } from "../ui";
import { C, Plot, roleColor, T } from "./base";

/** Depth-first rows from the root, as the reference dashboard draws them. */
export function treeLayout(c: Pick<ClonalEvolution, "clones" | "tree_edges">): { clone: Clone; depth: number; row: number }[] {
  const byId = new Map(c.clones.map((x) => [x.clone_id, x]));
  const kids = new Map<number | null, number[]>();
  c.tree_edges.forEach((e) => kids.set(e.parent, [...(kids.get(e.parent) ?? []), e.child]));
  const out: { clone: Clone; depth: number; row: number }[] = []; const seen = new Set<number>();
  const walk = (id: number, depth: number) => {
    const clone = byId.get(id); if (!clone || seen.has(id)) return; seen.add(id);
    out.push({ clone, depth, row: out.length }); (kids.get(id) ?? []).forEach((k) => walk(k, depth + 1));
  };
  (kids.get(null) ?? []).forEach((r) => walk(r, 0));
  c.clones.forEach((x) => walk(x.clone_id, 0));
  return out;
}
export const cloneName = (c: { clone_id: number; role: string }) => (c.role === "trunk" ? "Trunk" : `${c.role === "branch" ? "Branch" : "Subclone"} ${c.clone_id}`);

export function CloneTree({ data, selected, onSelect }: { data: ClonalEvolution; selected: number; onSelect: (id: number) => void }) {
  const nodes = treeLayout(data), rowH = 68;
  const pos = new Map(nodes.map((n) => [n.clone.clone_id, n]));
  return (
    <Plot height={nodes.length * rowH} label={`Clone tree: ${nodes.map((n) => `${cloneName(n.clone)} at cancer cell fraction ${n.clone.ccf.toFixed(2)}`).join(", ")}`}>
      {({ w }) => {
        const step = Math.min(52, Math.max(0, w - 270) / Math.max(nodes.length - 1, 1)), X = (d: number) => 30 + d * step, Y = (r: number) => r * rowH + rowH / 2;
        return (
          <>
            {data.tree_edges.map((e) => { const a = e.parent === null ? undefined : pos.get(e.parent), b = pos.get(e.child); if (!a || !b) return null; return <path key={`${e.parent}-${e.child}`} d={`M${X(a.depth)} ${Y(a.row)}C${X(a.depth)} ${Y(b.row)} ${X(a.depth)} ${Y(b.row)} ${X(b.depth)} ${Y(b.row)}`} fill="none" stroke={C.axis} strokeWidth={2} />; })}
            {nodes.map(({ clone: c, depth, row }) => {
              const r = 8 + c.ccf * 14, on = c.clone_id === selected;
              return (
                <g key={c.clone_id} role="button" tabIndex={0} aria-pressed={on} aria-label={`Show ${cloneName(c)}`} className="cursor-pointer" onClick={() => onSelect(c.clone_id)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect(c.clone_id); } }}>
                  <rect x={0} y={row * rowH + 3} width={w} height={rowH - 6} rx={12} fill={on ? "rgb(var(--accent) / 0.07)" : "transparent"} />
                  <circle cx={X(depth)} cy={Y(row)} r={r} fill={roleColor(c.role)} stroke="#fff" strokeWidth={2} />
                  <T x={X(depth) + 32} y={Y(row) - 3} size={15} fill={C.ink} weight={600}>{cloneName(c)}, {Math.round(c.ccf * 100)}% of cells</T>
                  <T x={X(depth) + 32} y={Y(row) + 15}>{int(c.n_mutations)} mutations{c.driver_genes.length > 0 && `, ${c.driver_genes.slice(0, 3).join(", ")}${c.driver_genes.length > 3 ? ` +${c.driver_genes.length - 3}` : ""}`}</T>
                </g>
              );
            })}
          </>
        );
      }}
    </Plot>
  );
}
