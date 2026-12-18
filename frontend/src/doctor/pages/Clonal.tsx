import { useState } from "react";
import { Link } from "react-router-dom";
import type { AnalyzeResponse, ClonalEvolution, RotationRun } from "../../api/types";
import { BarList, HistogramPlot } from "../../components/charts/bars";
import { roleColor } from "../../components/charts/base";
import { burdenLines, LineChart, sameRun } from "../../components/charts/BurdenChart";
import { cloneName, CloneTree } from "../../components/charts/CloneTree";
import { Fishplot } from "../../components/charts/Fishplot";
import { Chip, DataTable, Disclosure, Empty, Figure, human, Notice, PageTitle, pct, Stat, StatStrip } from "../../components/ui";
import { NotReportableBanner, ResultGate } from "../components/Gate";

/** Treatment signatures seen in a low-fraction branch but not in the trunk. */
export function therapyDriven(c: ClonalEvolution, d: AnalyzeResponse): Map<number, string[]> {
  const treat = new Set(d.signatures.sbs.filter((s) => s.treatment_exposure).map((s) => s.signature));
  const trunk = c.clones.filter((x) => x.role === "trunk");
  return new Map(c.clones.filter((x) => x.role !== "trunk" && x.ccf < 0.6).map((x) => [x.clone_id, Object.keys(x.signature_weights).filter((s) => treat.has(s) && !trunk.some((t) => (t.signature_weights[s] ?? 0) > 0))] as [number, string[]]).filter(([, s]) => s.length > 0));
}

function Clones({ c, d }: { c: ClonalEvolution; d: AnalyzeResponse }) {
  const [id, setId] = useState(c.clones[0]?.clone_id ?? 0);
  const sel = c.clones.find((x) => x.clone_id === id) ?? c.clones[0], driven = therapyDriven(c, d);
  return (
    <>
      <div className="grid gap-5 lg:grid-cols-[1.25fr_1fr]">
        <Figure title="Clone family tree" sub="Select a clone to look inside it" table={{ head: ["Clone", "Parent", "Cell fraction", "Mutations", "Drivers"], rows: c.clones.map((x) => [cloneName(x), x.parent ?? "None", x.ccf.toFixed(3), x.n_mutations, x.driver_genes.join(", ") || "None"]) }}><CloneTree data={c} selected={id} onSelect={setId} /></Figure>
        {sel && (
          <section className="card" aria-live="polite">
            <div className="flex flex-wrap items-center gap-2"><span aria-hidden className="h-3 w-3 rounded-full" style={{ background: roleColor(sel.role) }} /><h2 className="text-[17px] font-semibold">{cloneName(sel)}</h2>{driven.has(sel.clone_id) && <Chip tone="warn">Therapy-associated branch</Chip>}</div>
            <p className="mt-1 text-[14px] text-soft">{sel.label}, ± {sel.ccf_sd.toFixed(2)}</p>
            <h3 className="mb-3 mt-5 text-[14px] font-medium text-soft">Signatures in this clone</h3>
            {Object.keys(sel.signature_weights).length ? <BarList max={1} format={(v) => pct(v)} rows={Object.entries(sel.signature_weights).sort((a, b) => b[1] - a[1]).slice(0, 5).map(([k, v]) => ({ key: k, label: <>{k}{driven.get(sel.clone_id)?.includes(k) && " (treatment)"}</>, value: v }))} /> : <p className="text-[15px] text-soft">Too few mutations to read signatures here.</p>}
            <h3 className="mb-2 mt-6 text-[14px] font-medium text-soft">Genes</h3>
            <p className="text-[15px] leading-relaxed">{sel.driver_genes.map((g) => <b key={g} className="mr-2 text-accent">{g}</b>)}<span className="text-soft">{sel.genes.filter((g) => !sel.driver_genes.includes(g)).slice(0, 14).join(", ")}{sel.genes.length > 14 && " and more"}</span></p>
          </section>
        )}
      </div>
      <Figure className="mt-5" title="Clones, now and projected" sub="Ribbon height is the share of cancer cells carrying the clone" table={{ head: ["Clone", ...c.fishplot.timepoints.map(human)], rows: c.fishplot.series.map((s) => [cloneName(s), ...s.fractions.map((f) => pct(f, 1))]) }}><Fishplot data={c.fishplot} /><p className="mt-4 text-[14px] text-soft">{c.fishplot.note} Each clone is drawn on its own because the model can place a branch above its parent.</p></Figure>
      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        {c.vaf_histogram && <Figure title="Variant allele fractions" sub="The raw observations the tree is built from"><HistogramPlot counts={c.vaf_histogram.counts} range={c.vaf_histogram.range} unit="allele fraction" mark={{ at: Math.min(c.purity / 2, 1), label: `Purity / 2 = ${(c.purity / 2).toFixed(2)}` }} /></Figure>}
        {c.ccf_histogram && <Figure title="Cancer cell fractions" sub="The same mutations, corrected for purity"><HistogramPlot counts={c.ccf_histogram.counts} range={c.ccf_histogram.range} unit="cell fraction" /></Figure>}
      </div>
      {c.warnings.length > 0 && <div className="mt-5"><Notice title="About this reconstruction"><ul className="list-disc space-y-1 pl-5">{c.warnings.map((w) => <li key={w}>{w}</li>)}</ul></Notice></div>}
    </>
  );
}

const resist = (r: RotationRun) => (r.time_to_resistance_cycles === null ? `Not reached in ${r.cycles_simulated} cycles` : `Cycle ${r.time_to_resistance_cycles}`);

function Rotation({ d }: { d: AnalyzeResponse }) {
  const r = d.therapy_rotation, rec = r.recommended_rotation, [clones, setClones] = useState(false);
  if (!r.available || !rec) return <Empty title="No therapy simulation">{r.reason ?? "Nothing was simulated for this tumour."}</Empty>;
  const resistant = new Set(d.oncology_board.therapies_with_resistance_evidence.map((t) => t.drug));
  const one = !r.best_monotherapy || sameRun(rec, r.best_monotherapy);
  const roles = new Map(d.clonal_evolution?.clones.map((c) => [String(c.clone_id), c]));
  return (
    <>
      <div className="grid gap-5 lg:grid-cols-[1.7fr_1fr]">
        <Figure title="Simulated tumour burden" sub={rec.schedule.join(" → ")} table={{ head: ["Cycle", ...burdenLines(rec, r.best_monotherapy).map((l) => l.label)], rows: rec.burden_trajectory.map((v, i) => [i, v.toFixed(3), ...(one ? [] : [r.best_monotherapy!.burden_trajectory[i]?.toFixed(3) ?? ""])]) }}>
          <LineChart lines={burdenLines(rec, r.best_monotherapy)} xLabel="Treatment cycle" />
          {one && <p className="mt-2 text-[14px] text-soft">{(r.drugs_considered?.length ?? 0) > 1 ? "The best schedule here is a single drug, so there is no rotation to compare." : "Only one drug has cited evidence here, so there is no rotation to compare."}</p>}
        </Figure>
        <div className="space-y-5">
          {r.model && <div className="rounded-card border border-warn/40 bg-warnbg p-5 text-[15px]"><p className="font-semibold text-warn">A simulation, not a prediction</p><p className="mt-1">{r.model.caveat}</p>
            <div className="mt-3"><Disclosure label="Model assumptions"><dl className="num space-y-1 text-[14px]">{Object.entries(r.model).filter(([k]) => k !== "caveat").map(([k, v]) => <div key={k} className="flex justify-between gap-4"><dt className="text-soft">{human(k)}</dt><dd className="text-right">{v}</dd></div>)}</dl></Disclosure></div></div>}
          <div className="card"><h2 className="text-[17px] font-semibold">Drugs considered</h2><ul className="mt-3 space-y-3">{r.drugs_considered?.map((x) => <li key={x}><span className="flex flex-wrap items-center gap-2 font-medium">{x}{resistant.has(x) && <Chip tone="bad">Resistance evidence</Chip>}</span><span className="mt-1 flex flex-wrap gap-1.5">{r.drug_grounding?.[x]?.map((e) => <Link key={e} to={`/doctor/evidence#${e}`} className="rounded-full bg-accent/10 px-2.5 py-0.5 font-mono text-[12px] text-accent hover:bg-accent/20">{e}</Link>)}</span></li>)}</ul></div>
        </div>
      </div>
      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        {r.schedules && <Figure title="Top schedules"><DataTable data={{ head: ["Schedule", "Resistance", "Final burden", "Peak resistant share"], rows: r.schedules.map((s) => [s.schedule.join(" → "), resist(s), s.final_tumour_burden.toFixed(3), pct(s.peak_resistant_clone_fraction, 1)]) }} /></Figure>}
        <Figure title="Burden by clone" sub="Recommended schedule, same scale in each" aside={<button type="button" className="btn-quiet" aria-expanded={clones} onClick={() => setClones(!clones)}>{clones ? "Hide" : "Show"}</button>}>
          {clones ? <div className="grid gap-6 sm:grid-cols-2">{Object.entries(rec.per_clone_trajectory).map(([k, v]) => { const c = roles.get(k); return <div key={k}><h3 className="mb-1 text-[14px] font-medium">{c ? cloneName(c) : `Clone ${k}`}</h3><LineChart height={140} xLabel="Cycle" lines={[{ label: c ? cloneName(c) : `Clone ${k}`, values: v, color: roleColor(c?.role ?? "branch") }]} /></div>; })}</div> : <p className="text-[15px] text-soft">See how each clone responds across the simulated cycles.</p>}
        </Figure>
      </div>
    </>
  );
}

export default function Clonal() {
  return (
    <ResultGate>{(d) => {
      const c = d.clonal_evolution, r = d.therapy_rotation, low = c ? c.clones.filter((x) => x.role !== "trunk").map((x) => x.ccf) : [];
      return (
        <>
          <PageTitle title="Clonal evolution and resistance modelling" sub="How this tumour branched, and which small branches may matter later." />
          <NotReportableBanner d={d} />
          <StatStrip>
            <Stat label="Clones" value={c ? c.n_clones : "None"} /><Stat label="Tumour purity" value={c ? pct(c.purity) : "Unknown"} chip={c && <span className="text-[13px] text-soft">{human(c.purity_source)}</span>} />
            <Stat label="Smallest branch" value={low.length ? pct(Math.min(...low)) : "None"} unit={low.length ? "of cells" : undefined} />
            <Stat label="Rotation advantage" value={r.rotation_advantage_cycles ? `${r.rotation_advantage_cycles}` : "None"} unit={r.rotation_advantage_cycles ? "cycles" : undefined} chip={<span className="text-[13px] text-soft">{r.rotation_advantage_cycles ? `Rotation delays resistance by ${r.rotation_advantage_cycles} cycles` : "No advantage modelled"}</span>} />
          </StatStrip>
          {c ? <Clones key={d.input.filename + d.input.n_variants} c={c} d={d} /> : <Empty title="No clone reconstruction">{d.warnings.find((w) => /VAF|allele|clon/i.test(w)) ?? "This file carries no usable allele fractions."}</Empty>}
          <h2 className="mb-4 mt-12 text-[20px] font-semibold">Therapy rotation</h2>
          <Rotation d={d} />
        </>
      );
    }}</ResultGate>
  );
}
