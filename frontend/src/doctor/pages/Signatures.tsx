import { useState } from "react";
import { signaturesAdvisory } from "../../api/guards";
import { useAblation, useConfig, useGate1, useGate2, useGlossary, useSamples } from "../../api/hooks";
import { BarList, Dumbbell, HistogramPlot } from "../../components/charts/bars";
import { Legend, C } from "../../components/charts/base";
import { Sbs96Plot } from "../../components/charts/Sbs96Plot";
import { Chip, cx, Drawer, Empty, Figure, human, int, Notice, PageTitle, PassChip, pct, Skeleton, Stat, StatStrip } from "../../components/ui";
import { GateMissing, NotReportableBanner, ResultGate } from "../components/Gate";
import { useSession } from "../session";

const BLOCK: Record<string, string> = { baseline_top10_genes_only: "Top-10 oncogenes (baseline)", signatures_only: "Signatures only", pathways_only: "Pathways only", burden_only: "Mutation count only", signatures_plus_burden: "Signatures + count", pathways_plus_burden: "Pathways + count", signatures_plus_pathways: "Signatures + pathways", full_model: "Full NutriNex model" };

function Glossary({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [q, setQ] = useState(""); const { data, isPending } = useGlossary(q, open);
  return (
    <Drawer open={open} onClose={onClose} title="Signature glossary">
      <input className="field mb-4" placeholder="Search, e.g. SBS3 or tobacco" aria-label="Search signatures" value={q} onChange={(e) => setQ(e.target.value)} />
      {isPending ? <Skeleton className="h-40" /> : <ul className="divide-y divide-line">{data?.signatures.map((s) => <li key={s.signature} className="py-3"><span className="font-semibold">{s.signature}</span><p className="text-[15px] text-soft">{s.proposed_etiology ?? "Cause unknown"}</p></li>)}{data?.signatures.length === 0 && <li className="py-6 text-soft">No signature matches that search.</li>}</ul>}
    </Drawer>
  );
}

function Benchmarks() {
  const g1 = useGate1(), g2 = useGate2(), ab = useAblation();
  if (g1.isPending || g2.isPending || ab.isPending) return <Skeleton className="h-64" />;
  const cos = g1.data?.per_seed.flatMap((s) => s.rows.map((r) => r.weight_cosine)) ?? [];
  const lo = 0.8, bins = 20, counts = Array.from({ length: bins }, (_, i) => cos.filter((v) => { const b = Math.min(bins - 1, Math.max(0, Math.floor(((v - lo) / (1 - lo)) * bins))); return b === i; }).length);
  const under = cos.filter((v) => v < lo).length;
  const rows = g2.data?.per_seed.map((s) => ({ label: `Seed ${s.seed}`, a: s.baseline.blind_auroc, b: s.nutrinex.blind_auroc })) ?? [];
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Figure title="Predictive lift on unseen real tumours" sub="Blind-test AUROC, five independent splits" table={{ head: ["Split", "Baseline", "NutriNex"], rows: rows.map((r) => [r.label, r.a.toFixed(3), r.b.toFixed(3)]) }}>
        {rows.length ? <><Legend items={[{ label: "Top-10 oncogene baseline", color: C.grey }, { label: "NutriNex", color: C.accent }]} /><Dumbbell rows={rows} min={0.75} max={1} names={["Baseline", "NutriNex"]} /><p className="mt-3 text-[14px] text-soft">{g2.data?.overall.cohort_provenance.replace(/ from \/\S+/, "")}</p></> : <GateMissing />}
      </Figure>
      <Figure title="Signature recovery" sub={g1.data ? `Cosine to the known answer, ${g1.data.overall.total_tumours} simulated tumours` : undefined} table={{ head: ["Cosine from", "Tumours"], rows: counts.map((c, i) => [(lo + (i * (1 - lo)) / bins).toFixed(2), c]) }}>
        {cos.length && g1.data ? <><HistogramPlot counts={counts} range={[lo, 1]} unit="weight cosine" mark={{ at: g1.data.overall.gate_target, label: `Target ${g1.data.overall.gate_target.toFixed(2)}` }} height={224} />{under > 0 && <p className="mt-2 text-[14px] text-soft">{under} below {lo} counted in the first bar.</p>}</> : <GateMissing />}
      </Figure>
      <Figure className="lg:col-span-2" title="What drives the lift" sub={ab.data ? `Removing signatures costs ${ab.data.cost_of_dropping_signatures.toFixed(3)} AUROC; removing pathways costs ${ab.data.cost_of_dropping_pathways.toFixed(3)}` : undefined}>
        {ab.data ? <BarList max={1} format={(v) => v.toFixed(3)} rows={[...ab.data.blocks].sort((a, b) => b.blind_auroc_mean - a.blind_auroc_mean).map((b) => ({ key: b.block, label: BLOCK[b.block] ?? human(b.block), value: b.blind_auroc_mean }))} /> : <GateMissing />}
      </Figure>
    </div>
  );
}

function Expected({ weights }: { weights: Map<string, number> }) {
  const source = useSession((s) => s.source), samples = useSamples();
  const meta = source.type === "sample" ? samples.data?.samples.find((x) => x.id === source.id) : undefined;
  if (!meta) return null;
  const got = meta.expected_signatures.filter((s) => (weights.get(s) ?? 0) > 0);
  return (
    <section className="card mb-5"><div className="flex flex-wrap items-start justify-between gap-3"><div><h2 className="text-[17px] font-semibold">Checked against the literature</h2><p className="mt-0.5 text-soft">Expected cause: {meta.expected_etiology}</p></div><PassChip ok={got.length > 0} yes={`${got.length} of ${meta.expected_signatures.length} expected signatures found`} no="Expected signatures not found" /></div>
      <p className="mt-3 text-[15px]">{meta.expected_signatures.map((s) => `${s} ${pct(weights.get(s) ?? 0)}`).join(", ")}</p><p className="mt-1 text-[14px] text-soft">{meta.citation}</p></section>
  );
}

export default function Signatures() {
  const [glossary, setGlossary] = useState(false);
  const cfg = useConfig(), g1 = useGate1(), g2 = useGate2();
  return (
    <ResultGate>{(d) => {
      const s = d.signatures, adv = signaturesAdvisory(d), gate = cfg.data?.confidence_gate.min_reconstruction_cosine;
      return (
        <>
          <PageTitle title="Signature accuracy and network predictive lift" sub="Which mutational processes shaped this tumour, and how well the engine reads them." action={<button type="button" className="btn-quiet" onClick={() => setGlossary(true)}>Signature glossary</button>} />
          <NotReportableBanner d={d} />
          <StatStrip>
            <Stat label={adv ? "This patient's match (diagnostic only)" : "This patient's match"} value={s.reconstruction_cosine_similarity.toFixed(3)} chip={adv ? <Chip tone="warn">Advisory</Chip> : <PassChip ok={s.reconstruction_cosine_similarity >= 0.9} yes="Meets 0.90 target" no={`Below 0.90${gate ? `, reportable from ${gate}` : ""}`} />} />
            <Stat label="Benchmark recovery" pending={g1.isPending} value={g1.data ? g1.data.overall.mean_weight_cosine.toFixed(3) : <GateMissing />} chip={g1.data && <PassChip ok={g1.data.overall.gate_passed} yes={`Meets ${g1.data.overall.gate_target.toFixed(2)} target`} no="Below target" />} />
            <Stat label="NutriNex AUROC" pending={g2.isPending} value={g2.data ? g2.data.overall.nutrinex_blind_auroc_mean.toFixed(3) : <GateMissing />} chip={g2.data && <Chip>Baseline {g2.data.overall.baseline_blind_auroc_mean.toFixed(3)}</Chip>} />
            <Stat label="Predictive lift" pending={g2.isPending} value={g2.data ? `+${g2.data.overall.blind_auroc_delta_mean.toFixed(3)}` : <GateMissing />} chip={g2.data && <PassChip ok={g2.data.overall.gate_passed} yes={`Wins ${g2.data.overall.wins} of ${g2.data.overall.n_seeds} splits`} no="Gate not passed" />} />
          </StatStrip>
          {adv && <div className="mb-5"><Notice title="Signatures are advisory here">{s.not_reportable_reason ?? d.oncology_board.withheld_reason ?? "This input did not meet the reporting thresholds. The numbers below are diagnostics, not findings."}</Notice></div>}
          <div className={cx(adv && "opacity-55")}>
            {!adv && <Expected weights={new Map(s.sbs.map((x) => [x.signature, x.weight]))} />}
            <Figure title="Mutation profile" sub={s.resolution === "SBS6" ? "Reduced resolution (6 channels)" : `${int(s.mutations_classified)} mutations across 96 trinucleotide channels`} table={s.profile_96 && { head: ["Channel", "Mutations"], rows: Object.entries(s.profile_96) }}>
              {s.profile_96 ? <Sbs96Plot profile={s.profile_96} resolution={s.resolution} /> : <p className="text-soft">The raw profile was not included in this response.</p>}
            </Figure>
            <Figure className="mt-5" title="Signatures found" sub={`${s.reference_catalogue.replace(/_/g, " ")}, ${s.candidate_signatures} candidates`} table={{ head: ["Signature", "Share", "Mutations", "Cause", "Stability"], rows: s.sbs.map((x) => [x.signature, pct(x.weight, 1), int(x.mutations_attributed), x.proposed_etiology ?? "Unknown", x.bootstrap_stability ?? "Not checked"]) }}>
              {s.sbs.length === 0 ? <Empty title="No signature passed the fitting threshold" /> : (
                <ul className="divide-y divide-line">
                  {s.sbs.map((x) => (
                    <li key={x.signature} className="grid items-center gap-x-6 gap-y-2 py-4 sm:grid-cols-[1fr_200px_130px]">
                      <div><div className="flex flex-wrap items-center gap-2"><span className="font-semibold">{x.signature}</span>{x.dna_repair_defect && <Chip tone="accent">{human(x.dna_repair_defect)}</Chip>}{x.treatment_exposure && <Chip tone="warn">Earlier {x.treatment_exposure}</Chip>}</div><p className="mt-0.5 text-[14px] text-soft">{x.proposed_etiology ?? "Cause not yet known"}</p></div>
                      <div><div className="num flex justify-between text-[14px]"><span className="font-medium">{pct(x.weight)}</span><span className="text-soft">{int(x.mutations_attributed)} mutations</span></div><div className="mt-1 h-2 rounded-r-full bg-ink/[0.05]"><div className="h-2 rounded-r-full bg-accent" style={{ width: pct(x.weight, 1) }} /></div></div>
                      <div className="text-[14px] sm:text-right">{x.bootstrap_stability === null ? <span className="text-soft">Stability not checked</span> : x.bootstrap_stability < 0.6 ? <Chip tone="warn">Uncertain, {pct(x.bootstrap_stability)}</Chip> : <span className="text-soft">{pct(x.bootstrap_stability)} stable</span>}</div>
                    </li>
                  ))}
                </ul>
              )}
            </Figure>
            {s.indel && s.indel.signatures.length > 0 && <Figure className="mt-5" title="Indel signatures"><BarList max={1} format={(v) => pct(v)} rows={s.indel.signatures.map((x, i) => ({ key: String(x.signature ?? i), label: String(x.signature ?? "Indel signature"), value: Number(x.weight ?? 0), note: x.proposed_etiology ? String(x.proposed_etiology) : undefined }))} /></Figure>}
          </div>
          <h2 className="mb-4 mt-12 text-[20px] font-semibold">How well the engine performs</h2>
          <Benchmarks />
          <Glossary open={glossary} onClose={() => setGlossary(false)} />
        </>
      );
    }}</ResultGate>
  );
}
