import { useMutation } from "@tanstack/react-query";
import { FileUp, LoaderCircle } from "lucide-react";
import { useRef, useState, type DragEvent } from "react";
import { useNavigate } from "react-router-dom";
import { ApiError, postFile } from "../../api/client";
import { fetchSource, useDemos, useSamples, type Source } from "../../api/hooks";
import type { CohortResponse, ParseResponse } from "../../api/types";
import { cx, DataTable, ErrorBox, int, Notice, PageTitle, Skeleton, Stat } from "../../components/ui";
import { Verdict } from "../components/Gate";
import { runAnalysis } from "../session";

type Picked = { file: File; source: Source; parse: ParseResponse };

export default function Upload() {
  const go = useNavigate(), input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false), [picked, setPicked] = useState<Picked | null>(null);
  const samples = useSamples(), demos = useDemos();

  const cohort = useMutation({ mutationFn: (f: File) => postFile<CohortResponse>("/analyze/cohort", f) });
  const analyse = useMutation({ mutationFn: (p: Picked) => runAnalysis(p.file, p.parse, p.source), onSuccess: () => go("/doctor/overview") });
  const read = useMutation({ mutationFn: async (file: File): Promise<Picked> => ({ file, source: { type: "upload" }, parse: await postFile<ParseResponse>("/parse", file) }), onSuccess: setPicked });
  const quick = useMutation({
    mutationFn: async (source: Exclude<Source, { type: "upload" }>) => { const file = await fetchSource(source); await runAnalysis(file, await postFile<ParseResponse>("/parse", file), source); },
    onSuccess: () => go("/doctor/overview"),
  });
  const busy = read.isPending || analyse.isPending || quick.isPending || cohort.isPending;
  const error = read.error ?? analyse.error ?? quick.error ?? cohort.error;
  const choose = (f?: File) => { if (!f || busy) return; [cohort, analyse, quick].forEach((m) => m.reset()); setPicked(null); read.mutate(f); };
  const open = (s: Exclude<Source, { type: "upload" }>) => { [cohort, analyse, read].forEach((m) => m.reset()); setPicked(null); quick.mutate(s); };
  const drop = (e: DragEvent) => { e.preventDefault(); setOver(false); choose(e.dataTransfer.files[0]); };
  const many = (picked?.parse.sample_ids.length ?? 0) > 1;

  return (
    <>
      <PageTitle title="Analyse a tumour file" sub="Drop in a somatic mutation file to see its signatures, clones, pathways and cited evidence." />
      <div onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}
        className={cx("grid place-items-center rounded-card border-2 border-dashed px-6 py-14 text-center transition-colors", over ? "border-accent bg-accent/5" : "border-line")}>
        {busy ? <div role="status"><LoaderCircle className="mx-auto animate-spin text-accent" size={30} /><p className="mt-3 font-medium">{read.isPending ? "Reading the file" : "Analysing, about 1 to 3 seconds"}</p></div> : (
          <div><FileUp className="mx-auto text-accent" size={30} aria-hidden /><p className="mt-3 text-[18px] font-semibold">Drop a .maf or .vcf file here</p>
            <button type="button" className="btn-primary mt-4" onClick={() => input.current?.click()}>Choose a file</button>
            <input ref={input} type="file" accept=".maf,.vcf,.txt,.tsv,.csv" className="sr-only" tabIndex={-1} aria-label="Tumour mutation file" onChange={(e) => { choose(e.target.files?.[0]); e.target.value = ""; }} /></div>
        )}
      </div>
      {error && <div className="mt-6">{error instanceof ApiError && error.quality ? <Verdict q={error.quality} open /> : <ErrorBox error={error} />}</div>}

      {picked && !analyse.isPending && (
        <section className="card mt-6" aria-label="File preview">
          <div className="flex flex-wrap items-center justify-between gap-3"><h2 className="break-all text-[18px] font-semibold">{picked.file.name}</h2>
            <div className="flex flex-wrap gap-2">{many && <button type="button" className="btn-primary" disabled={busy} onClick={() => cohort.mutate(picked.file)}>Analyse as a cohort</button>}<button type="button" className={many ? "btn-quiet" : "btn-primary"} disabled={busy} onClick={() => analyse.mutate(picked)}>Analyse</button></div></div>
          <div className="mt-5 grid grid-cols-2 gap-6 lg:grid-cols-4">
            <Stat label="Variants" value={int(picked.parse.n_variants)} /><Stat label="SNVs with context" value={int(picked.parse.n_snvs_with_trinucleotide_context)} unit={`of ${int(picked.parse.n_snvs)}`} />
            <Stat label="With allele fraction" value={int(picked.parse.n_variants_with_vaf)} /><Stat label="Resolution" value={picked.parse.resolution_that_would_be_used} />
          </div>
          <p className="mt-4 text-[14px] text-soft">{picked.parse.detected_format} format. {picked.parse.genome_builds_declared.length ? `Build declared: ${picked.parse.genome_builds_declared.join(", ")}.` : "No genome build declared."} {picked.parse.sample_ids.length} tumour sample{picked.parse.sample_ids.length === 1 ? "" : "s"}.</p>
          {many && <div className="mt-4"><Notice title={`This file holds ${picked.parse.sample_ids.length} tumours`}>A single read-out would pool them, so it will be withheld. Use “Analyse as a cohort” for one row per tumour.</Notice></div>}
          {picked.parse.warnings.length > 0 && <div className="mt-4"><Notice title="What the reader noticed"><ul className="list-disc space-y-1 pl-5">{picked.parse.warnings.map((w) => <li key={w}>{w}</li>)}</ul></Notice></div>}
        </section>
      )}
      {cohort.data && (
        <section className="card mt-6"><h2 className="mb-3 text-[17px] font-semibold">{cohort.data.input.n_samples_analysed} of {cohort.data.input.n_samples_in_file} tumours analysed</h2>
          <DataTable data={{ head: ["Tumour", "Variants", "Top signature", "Clones", "Significant pathways", "Headline"], rows: cohort.data.samples.map((s) => [s.sample_id, int(s.n_variants), s.signatures?.[0] ? `${s.signatures[0].signature} ${Math.round(s.signatures[0].weight * 100)}%` : "None", s.n_clones ?? "None", s.significant_pathways?.length ?? 0, s.withheld ? "Withheld" : typeof s.headline === "string" ? s.headline : ""]) }} /></section>
      )}

      <h2 className="mb-1 mt-12 text-[20px] font-semibold">Real tumours</h2>
      <p className="mb-4 text-soft">Six bundled TCGA cases with a published cause to check the engine against.</p>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {samples.isPending && [1, 2, 3].map((i) => <Skeleton key={i} className="h-28" />)}
        {samples.data?.samples.map((s) => (
          <button key={s.id} type="button" disabled={busy} onClick={() => open({ type: "sample", id: s.id, file: s.file })} className="card flex flex-col text-left transition-colors hover:border-accent disabled:opacity-50">
            <span className="block font-semibold leading-snug">{s.title}</span><span className="mt-1 block text-[14px] text-soft">{s.expected_etiology}</span><span className="num mt-auto block pt-3 text-[14px]">{int(s.n_mutations)} mutations</span>
          </button>
        ))}
      </div>
      {samples.error && <ErrorBox error={samples.error} />}

      <h2 className="mb-1 mt-12 text-[20px] font-semibold">Try a demo case</h2>
      <p className="mb-4 text-soft">Simulated files built to test one behaviour each.</p>
      <ul className="divide-y divide-line border-y border-line">
        {demos.data?.fixtures.map((f) => <li key={f.file} className="flex items-center justify-between gap-4 py-3.5"><div><p className="font-medium">{f.file}</p>{f.purpose && <p className="text-[14px] text-soft">{f.purpose}</p>}</div><button type="button" aria-label={`Open ${f.file}`} disabled={busy} className="btn-quiet shrink-0" onClick={() => open({ type: "demo", name: f.file })}>Open</button></li>)}
      </ul>
    </>
  );
}
