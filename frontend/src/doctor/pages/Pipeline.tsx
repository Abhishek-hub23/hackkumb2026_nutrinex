import { useMutation } from "@tanstack/react-query";
import { Check, RotateCw, X } from "lucide-react";
import { postFile } from "../../api/client";
import { useCohort, useConfig, useGate3, useReference, useTables } from "../../api/hooks";
import type { AnalyzeResponse } from "../../api/types";
import { BarList, timingParts, TimingsBar } from "../../components/charts/bars";
import { bytes, Chip, DataTable, Disclosure, ErrorBox, Figure, human, int, Notice, PageTitle, PassChip, pct, Skeleton, Stat, StatStrip } from "../../components/ui";
import { GateMissing, ResultGate, Verdict } from "../components/Gate";
import { currentFile, differingKeys, sha256, stableStringify, useSession } from "../session";

function Rerun({ d }: { d: AnalyzeResponse }) {
  const run = useMutation({ mutationFn: async () => {
    const file = await currentFile();
    if (!file) throw new Error("The uploaded file is no longer in memory. Upload it again to run this check.");
    const second = await postFile<AnalyzeResponse>("/analyze", file, { seed: String(d.reproducibility.seed) });
    const hash = (r: AnalyzeResponse) => { const { timings_ms: _t, ...rest } = r; return sha256(stableStringify(rest)); };
    return { a: await hash(d), b: await hash(second), keys: differingKeys(d, second) };
  } });
  return (
    <section className="card"><div className="flex flex-wrap items-center justify-between gap-3"><div><h2 className="text-[17px] font-semibold">Reproducibility check</h2><p className="text-[14px] text-soft">Runs the same file again with seed {d.reproducibility.seed} and compares every value except the timings.</p></div>
      <button type="button" className="btn-primary" disabled={run.isPending} onClick={() => run.mutate()}><RotateCw size={16} className={run.isPending ? "animate-spin" : ""} aria-hidden />Re-run with the same seed</button></div>
      <div aria-live="polite">{run.data && <div className="mt-4"><Notice tone={run.data.a === run.data.b ? "good" : "bad"} title={run.data.a === run.data.b ? "Identical result" : `Different: ${run.data.keys.join(", ")}`}><p className="break-all font-mono text-[12px]">First {run.data.a}<br />Second {run.data.b}</p></Notice></div>}{run.error && <div className="mt-4"><ErrorBox error={run.error} /></div>}</div>
      <p className="mt-3 text-[14px] text-soft">{d.reproducibility.note}</p>
    </section>
  );
}

export default function Pipeline() {
  const parse = useSession((s) => s.parse), cfg = useConfig(), g3 = useGate3(), ref = useReference(), tables = useTables(), cohort = useCohort();
  return (
    <>
      <PageTitle title="Bioinformatics pipeline and reproducibility" sub="What was read, how long each step took, and proof it repeats." />
      <ResultGate>{(d) => {
        const inp = d.input, cov = [["Substitutions with sequence context", inp.n_snvs_with_trinucleotide_context, inp.n_snvs], ["Variants with an allele fraction", inp.n_variants_with_vaf, inp.n_variants]] as const;
        return (
          <>
            <StatStrip>
              <Stat label="Total runtime" value={(d.timings_ms.total_ms / 1000).toFixed(2)} unit="s" /><Stat label="Seed" value={d.reproducibility.seed} /><Stat label="Deterministic" value={d.reproducibility.deterministic ? "Yes" : "No"} />
              <Stat label="Stage checks" pending={g3.isPending} value={g3.data ? g3.data.n_passed : <GateMissing />} unit={g3.data ? `of ${g3.data.n_checks}` : undefined} chip={g3.data && <PassChip ok={g3.data.all_passed} yes="All passed" no="Some failed" />} />
            </StatStrip>
            <div className="grid gap-5 lg:grid-cols-2">
              <Figure title="Pipeline timeline" sub="Stages run one after another" table={{ head: ["Stage", "ms"], rows: timingParts(d.timings_ms).map((p) => [p.label, p.value.toFixed(1)]) }}><TimingsBar timings={d.timings_ms} /></Figure>
              <Figure title="What was read" sub={`${inp.detected_format}, ${int(inp.n_variants)} variants (${int(inp.n_snvs)} substitutions, ${int(inp.n_indels)} indels)`}>
                <BarList max={1} format={(v) => pct(v, 1)} rows={cov.map(([label, a, b]) => ({ key: label, label, value: b ? a / b : 0, note: `${int(a)} of ${int(b)}` }))} />
                {parse && <dl className="mt-5 space-y-1.5 text-[14px]">{[["Context read from", parse.context_source_used ?? "Not resolved"], ["Build declared", parse.genome_builds_declared.join(", ") || "None"], ["Resolution", parse.resolution_that_would_be_used], ["Columns recognised", String(parse.columns_seen.length)]].map(([k, v]) => <div key={k} className="flex justify-between gap-4"><dt className="text-soft">{k}</dt><dd>{v}</dd></div>)}</dl>}
              </Figure>
            </div>
            {d.warnings.length > 0 && <div className="mt-5"><Notice title="Warnings"><ul className="list-disc space-y-1 pl-5">{d.warnings.map((w) => <li key={w}>{w}</li>)}</ul></Notice></div>}
            <div className="mt-5 space-y-5"><Rerun d={d} />{d.input_quality && <Verdict q={d.input_quality} />}</div>
          </>
        );
      }}</ResultGate>

      <h2 className="mb-4 mt-12 text-[20px] font-semibold">The engine itself</h2>
      <div className="grid gap-5 lg:grid-cols-2">
        <Figure title="Unseen-file rehearsal" sub="Stage checks recorded by run_eval.py">
          {g3.isPending ? <Skeleton className="h-40" /> : g3.data ? <ul className="space-y-2.5 text-[15px]">{g3.data.checks.map((c) => <li key={c.check} className="flex gap-3">{c.passed ? <Check size={17} className="mt-1 shrink-0 text-good" aria-label="Passed" /> : <X size={17} className="mt-1 shrink-0 text-bad" aria-label="Failed" />}<span>{human(c.check)}<span className="block text-[14px] text-soft">{c.detail}</span></span></li>)}</ul> : <GateMissing />}
        </Figure>
        <div className="space-y-5">
          <Figure title="Benchmark cohort" sub={cohort.data?.available ? `${int(cohort.data.n_samples)} real TCGA tumours` : undefined}>
            {cohort.data?.available ? <><ul className="grid grid-cols-2 gap-x-8 gap-y-1.5 text-[15px]">{Object.entries(cohort.data.classes).map(([k, v]) => <li key={k} className="flex justify-between gap-3"><span>{human(k.slice(k.indexOf("_") + 1))}</span><span className="num text-soft">{int(v)}</span></li>)}</ul>{cohort.data.provenance && <div className="mt-5"><Disclosure label="Provenance"><Markdown text={cohort.data.provenance} /></Disclosure></div>}</> : <p className="text-soft">Cohort data not available.</p>}
          </Figure>
          <section className="card"><div className="flex flex-wrap items-center justify-between gap-2"><h2 className="text-[17px] font-semibold">Bundled data</h2>{ref.data?.network_calls_at_runtime === 0 && <Chip tone="good">Runs fully offline</Chip>}</div>
            {tables.data && <><p className="mt-1 text-[14px] text-soft">{bytes(tables.data.total_bytes)}. {tables.data.note}</p><div className="mt-4"><Disclosure label={`${tables.data.tables.length} files`}><DataTable data={{ head: ["File", "Size", "Rows"], rows: tables.data.tables.map((t) => [t.file, bytes(t.bytes), t.rows === null ? "n/a" : int(t.rows)]) }} /></Disclosure></div></>}</section>
        </div>
        <section className="card"><h2 className="mb-3 text-[17px] font-semibold">Run configuration</h2>
          {cfg.data ? <dl className="num space-y-1.5 text-[14px]">{[["Evaluation seeds", cfg.data.seeds.protocol.join(", ")], ...Object.entries({ ...cfg.data.confidence_gate, ...cfg.data.clonal }).map(([k, v]) => [human(k), String(v)]), ["Context builds", Object.keys(cfg.data.context_sources.bundled_builds).join(", ")]].map(([k, v]) => <div key={k} className="flex justify-between gap-4"><dt className="text-soft">{k}</dt><dd>{v}</dd></div>)}</dl> : <Skeleton className="h-32" />}</section>
        <section className="card"><h2 className="mb-3 text-[17px] font-semibold">Reproduce on your machine</h2><pre className="overflow-x-auto rounded-xl bg-ink p-4 font-mono text-[13px] leading-7 text-white">{"pip install -r requirements.txt\npython run_eval.py\npython run_eval.py --input demo/stage_unseen.maf"}</pre></section>
      </div>
    </>
  );
}

/** Enough markdown for the provenance file: headings, lists, tables and paragraphs. React escapes the text. */
function Markdown({ text }: { text: string }) {
  const clean = (s: string) => s.replace(/`|\*\*/g, "");
  return (
    <div className="space-y-2 text-[14px] text-soft">{text.split(/\n\s*\n/).map((block, i) => {
      const lines = block.split("\n").filter(Boolean);
      if (lines[0]?.startsWith("#")) return <h3 key={i} className="font-semibold text-ink">{clean(lines.join(" ").replace(/^#+\s*/, ""))}</h3>;
      if (lines[0]?.startsWith("|")) { const cells = (l: string) => l.split("|").slice(1, -1).map((c) => clean(c.trim())); return <DataTable key={i} data={{ head: cells(lines[0]), rows: lines.slice(2).map(cells) }} />; }
      if (lines[0]?.startsWith("- ")) return <ul key={i} className="list-disc space-y-1 pl-5">{lines.join("\n").split(/\n?- /).filter(Boolean).map((l) => <li key={l}>{clean(l)}</li>)}</ul>;
      return <p key={i} className="break-words">{clean(lines.join(" "))}</p>;
    })}</div>
  );
}
