import { Fragment, useDeferredValue, useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { therapyWithheld } from "../../api/guards";
import { useEvidence } from "../../api/hooks";
import type { AnalyzeResponse, Biomarker, PathwayRow, Therapy } from "../../api/types";
import { BarList } from "../../components/charts/bars";
import { C } from "../../components/charts/base";
import { PathwayNetwork } from "../../components/charts/PathwayNetwork";
import { Chip, cx, Drawer, Figure, human, Notice, PageTitle, PassChip, pct, Skeleton, Stat, StatStrip } from "../../components/ui";
import { NotReportableBanner, ResultGate } from "../components/Gate";

const link = (c: { url?: string; doi?: string }) => (c.url && /^https?:\/\//.test(c.url) ? c.url : c.doi ? `https://doi.org/${c.doi}` : undefined);

/** Some rows repeat the signature name inside the alteration text. */
const markerName = ({ biomarker: m }: Biomarker) => (m.alteration.startsWith(m.gene_or_signature) ? m.alteration : `${m.gene_or_signature} ${m.alteration}`);

function Citation({ b }: { b: Biomarker }) {
  const c = b.citation, href = link(c);
  return (
    <p className="mt-2 border-l-2 border-accent/30 pl-3 text-[14px] leading-relaxed">
      {c.reference} <span className="text-soft">{c.source_database}.{c.pmid && ` PMID ${c.pmid}.`}{c.doi && ` doi:${c.doi}.`}</span>{" "}
      {href && <a href={href} target="_blank" rel="noopener noreferrer" className="font-medium text-accent underline underline-offset-2">Open the paper</a>}
    </p>
  );
}
function BiomarkerRow({ b }: { b: Biomarker }) {
  return (
    <li id={b.evidence_id} className="scroll-mt-28 py-4">
      <div className="flex flex-wrap items-center gap-2"><code className="font-mono text-[13px] text-soft">{b.evidence_id}</code><span className="font-medium">{markerName(b)}</span><Chip>Matched on {human(b.matched_on).toLowerCase()}</Chip>{b.signature_corroboration === "corroborated" && <Chip tone="accent">Signature agrees</Chip>}</div>
      {b.summary && <p className="mt-1.5 text-[15px]">{b.summary}</p>}
      {b.disease_context && <p className="mt-1 text-[14px] text-soft">Studied in: {b.disease_context}</p>}
      {b.signature_corroboration_detail && <p className="mt-1 text-[14px] text-soft">{b.signature_corroboration_detail}</p>}
      {!!b.supporting_variants?.length && <p className="mt-1 break-all font-mono text-[13px] text-soft">{b.supporting_variants.join(", ")}</p>}
      <Citation b={b} />
    </li>
  );
}
function TherapyCard({ t }: { t: Therapy }) {
  const res = t.direction === "resistance";
  return (
    <article className="card">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="text-[20px] font-semibold">{t.drug}</h3>
        <div className="flex flex-wrap items-center gap-2"><Chip tone={res ? "bad" : "good"}>{res ? "Resistance" : "Sensitivity"}</Chip>{t.signature_corroborated && <Chip tone="accent">Signature-corroborated</Chip>}
          <span className="flex items-center gap-1" role="img" aria-label={`Evidence level ${t.best_evidence_level}, from A strongest to E`}>{["A", "B", "C", "D", "E"].map((l) => <span key={l} aria-hidden className={cx("grid h-6 w-6 place-items-center rounded-md text-[13px] font-semibold", l === t.best_evidence_level ? "bg-ink text-white" : "bg-ink/[0.05] text-soft")}>{l}</span>)}</span></div>
      </div>
      <p className="mt-1 text-[14px] text-soft">{t.n_supporting_biomarkers} supporting biomarker{t.n_supporting_biomarkers === 1 ? "" : "s"}{t.clones_involved.length > 0 && `, seen in clone ${t.clones_involved.join(", ")}`}</p>
      <ul className="mt-2 divide-y divide-line">{t.biomarkers.map((b, i) => <BiomarkerRow key={b.evidence_id + i} b={b} />)}</ul>
    </article>
  );
}
const Head = ({ children, sub }: { children: string; sub?: string }) => <div className="mb-4 mt-12"><h2 className="text-[20px] font-semibold">{children}</h2>{sub && <p className="mt-1 max-w-2xl text-soft">{sub}</p>}</div>;

export function Board({ d }: { d: AnalyzeResponse }) {
  const b = d.oncology_board;
  if (therapyWithheld(d)) return <Notice title="Therapy read-out withheld"><p>{b.withheld_reason ?? b.no_evidence_notice}</p><p className="num mt-2 font-medium">{b.withheld_therapy_count ?? 0} therapy matches withheld</p></Notice>;
  const none = !b.supported_therapies.length && !b.therapies_with_resistance_evidence.length;
  return (
    <>
      {b.withheld && <div className="mb-5"><Notice title="Signature-based claims withheld">{b.withheld_reason} Claims from directly observed variants are still shown.</Notice></div>}
      {b.supported_therapies.length > 0 && <div className="space-y-5">{b.supported_therapies.map((t) => <TherapyCard key={t.drug} t={t} />)}</div>}
      {none && <Notice tone="neutral" title="No cited therapy">{b.no_evidence_notice ?? "No therapy evidence matched this tumour."}</Notice>}
      {b.therapies_with_resistance_evidence.length > 0 && <><Head sub="Published evidence that this tumour may not respond.">Therapies with resistance evidence</Head><div className="space-y-5">{b.therapies_with_resistance_evidence.map((t) => <TherapyCard key={t.drug} t={t} />)}</div></>}
      {b.unconfirmed_gene_level_findings.length > 0 && <><Head sub="These matched a real cited row on a gene call alone. The signature profile does not support them, so they are not recommendations.">Grounded, but not recommended</Head><ul className="card divide-y divide-line py-1 opacity-60">{b.unconfirmed_gene_level_findings.map((x, i) => <li key={x.evidence_id + i} className="py-4"><p><span className="font-medium">{x.drug}</span> <span className="text-soft">{markerName(x)}</span> <code className="ml-1 font-mono text-[13px] text-soft">{x.evidence_id}</code></p><p className="mt-1 text-[14px]">{x.signature_corroboration_detail}</p><Citation b={x} /></li>)}</ul></>}
      {b.prognostic_evidence.length > 0 && <><Head>Prognostic evidence</Head><ul className="card divide-y divide-line py-1">{b.prognostic_evidence.map((x, i) => <BiomarkerRow key={x.evidence_id + i} b={x} />)}</ul></>}
    </>
  );
}

function PathwayTable({ rows, sig }: { rows: PathwayRow[]; sig: Set<string> }) {
  const [open, setOpen] = useState<string | null>(null);
  const max = Math.max(...rows.map((r) => r.z_score), 1);
  return (
    <div className="overflow-x-auto"><table className="num w-full min-w-[620px] text-left text-[15px]">
      <thead className="text-[14px] text-soft"><tr>{["Pathway", "Z-score", "Score", "p", "Genes hit"].map((h) => <th key={h} className="border-b border-line py-2 pr-4 font-medium">{h}</th>)}</tr></thead>
      <tbody>{rows.map((p) => (
        <Fragment key={p.pathway}>
          <tr className={cx("border-b border-line/70", open === p.pathway && "bg-canvas")}>
            <td className="py-3 pr-4"><button type="button" aria-expanded={open === p.pathway} onClick={() => setOpen(open === p.pathway ? null : p.pathway)} className="text-left font-medium hover:text-accent">{p.pathway}</button>{sig.has(p.pathway) && <span className="ml-2"><Chip tone="accent">Significant</Chip></span>}</td>
            <td className="w-44 pr-4"><span className="flex items-center gap-2"><span className="h-2 flex-1 rounded-r-full bg-ink/[0.05]"><span className="block h-2 rounded-r-full bg-accent" style={{ width: pct(Math.max(0, p.z_score / max), 1) }} /></span><span className="w-10 text-right">{p.z_score.toFixed(1)}</span></span></td>
            <td className="pr-4">{p.disruption_score.toFixed(4)}</td><td className="pr-4">{p.p_value.toFixed(3)}</td><td>{p.mutated_genes_in_pathway} of {p.genes_in_pathway} <span className="text-soft">({pct(p.fraction_directly_hit)})</span></td>
          </tr>
          {open === p.pathway && <tr className="bg-canvas"><td colSpan={5} className="px-4 pb-4 text-[14px]"><p><b>Mutated:</b> {p.mutated_genes.join(", ") || "none"}</p><p className="mt-1"><b style={{ color: "#A8400B" }}>Not mutated, implicated through the network:</b> {p.implicated_by_propagation.join(", ") || "none"}</p></td></tr>}
        </Fragment>
      ))}</tbody>
    </table></div>
  );
}

function Audit({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [gene, setGene] = useState(""), [drug, setDrug] = useState("");
  const { data, isPending } = useEvidence(useDeferredValue(gene.trim()), useDeferredValue(drug.trim()), open);
  return (
    <Drawer open={open} onClose={onClose} title="Audit the evidence table">
      <div className="mb-4 grid grid-cols-2 gap-3"><input className="field" placeholder="Gene" aria-label="Filter by gene" value={gene} onChange={(e) => setGene(e.target.value)} /><input className="field" placeholder="Drug" aria-label="Filter by drug" value={drug} onChange={(e) => setDrug(e.target.value)} /></div>
      {isPending ? <Skeleton className="h-40" /> : <><p className="num text-[14px] text-soft">{data?.n_rows ?? 0} rows</p><ul className="divide-y divide-line">{data?.rows.map((r) => <li key={r.evidence_id} className="py-4 text-[15px]"><div className="flex flex-wrap items-center gap-2"><code className="font-mono text-[13px] text-soft">{r.evidence_id}</code><b>{r.gene}</b><span>{r.drug}</span><Chip tone={r.evidence_direction === "resistance" ? "bad" : r.evidence_direction === "sensitivity" ? "good" : "neutral"}>{human(r.evidence_direction)}, level {r.evidence_level}</Chip></div><p className="mt-1 text-soft">{r.summary}</p><p className="mt-1 text-[14px]">{r.citation} {link(r) && <a className="font-medium text-accent underline" href={link(r)} target="_blank" rel="noopener noreferrer">Open the paper</a>}</p></li>)}</ul></>}
    </Drawer>
  );
}

export default function Evidence() {
  const [audit, setAudit] = useState(false), { hash } = useLocation();
  useEffect(() => { if (hash) requestAnimationFrame(() => document.getElementById(decodeURIComponent(hash.slice(1)))?.scrollIntoView()); }, [hash]);
  return (
    <ResultGate>{(d) => {
      const b = d.oncology_board, p = d.pathways, e = b.evidence_table, sig = new Set(p.significant_pathways), rows = p.pathways.slice(0, 12);
      return (
        <>
          <PageTitle title="Grounded clinical and pathway explainability" sub="Every therapy named here traces to a cited row you can open." action={<button type="button" className="btn-quiet" onClick={() => setAudit(true)}>Audit the evidence table</button>} />
          <NotReportableBanner d={d} />
          <StatStrip>
            <Stat label="Ungrounded claims" value={b.n_ungrounded_claims} chip={<PassChip ok={b.n_ungrounded_claims === 0} yes="0 hallucinated claims" no="Needs review" />} />
            <Stat label="Evidence rows matched" value={e.rows_matched_by_this_tumour} unit={`of ${e.total_rows}`} /><Stat label="Backed by signatures" value={e.rows_corroborated} unit={`of ${e.rows_matched_by_this_tumour}`} /><Stat label="Significant pathways" value={p.significant_pathways.length} unit={`of ${p.pathways.length}`} />
          </StatStrip>
          <div className="mb-8"><Notice tone="neutral" title="How claims are grounded"><p>{b.grounding_policy}</p><p className="mt-2">{b.corroboration_policy}</p></Notice></div>
          {!therapyWithheld(d) && <h2 className="mb-4 text-[20px] font-semibold">Supported therapies</h2>}
          <Board d={d} />
          <Head sub="Genes rarely act alone. This follows each mutation through a protein network to the teams it touches.">Pathway disruption</Head>
          {rows.length > 0 && <Figure title="Disruption map" sub="The four most disrupted pathways and a selection of their genes"><PathwayNetwork rows={rows.slice(0, 4)} /></Figure>}
          <Figure className="mt-5" title="All pathways" sub={`Select a pathway to see its genes. ${p.n_permutations} random gene sets for comparison.`}><PathwayTable rows={rows} sig={sig} /></Figure>
          <Figure className="mt-5" title="Most influential genes" sub="Network score after propagation" table={{ head: ["Gene", "Score"], rows: p.top_propagated_genes.map((g) => [g.gene, g.score.toFixed(4)]) }}><div className="grid gap-x-10 gap-y-3.5 sm:grid-cols-2"><BarList color={C.accent} max={p.top_propagated_genes[0]?.score} format={(v) => v.toFixed(3)} rows={p.top_propagated_genes.slice(0, 5).map((g) => ({ key: g.gene, label: g.gene, value: g.score }))} /><BarList max={p.top_propagated_genes[0]?.score} format={(v) => v.toFixed(3)} rows={p.top_propagated_genes.slice(5, 10).map((g) => ({ key: g.gene, label: g.gene, value: g.score }))} /></div></Figure>
          <Audit open={audit} onClose={() => setAudit(false)} />
        </>
      );
    }}</ResultGate>
  );
}
