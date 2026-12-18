import { Check, Send } from "lucide-react";
import { Link } from "react-router-dom";
import { isNotReportable, signaturesAdvisory } from "../../api/guards";
import { care } from "../../care";
import { regenerateDiet } from "../../care/actions";
import { useSharedAnalysis } from "../../care/hooks";
import { BarList, PartsBar } from "../../components/charts/bars";
import { Fishplot } from "../../components/charts/Fishplot";
import { Chip, cx, Disclosure, Figure, int, Notice, PageTitle, pct, Stat, StatStrip } from "../../components/ui";
import { NotReportableBanner, ResultGate, Verdict } from "../components/Gate";
import { useSession } from "../session";

const KIND: Record<string, { color: string; label: string; to?: string }> = {
  dna_repair_deficiency: { color: "#6A4CE2", label: "DNA repair", to: "signatures" }, prior_treatment_exposure: { color: "#64748B", label: "Earlier treatment", to: "signatures" },
  low_ccf_resistant_branch: { color: "#F2A600", label: "Resistant branch", to: "clonal" }, pathway_disruption: { color: "#257DE0", label: "Pathway", to: "evidence" },
  grounded_therapy: { color: "#2E7D32", label: "Cited therapy", to: "evidence" }, no_grounded_therapy: { color: "#A9AAB2", label: "No cited therapy", to: "evidence" },
  signatures_not_reportable: { color: "#F2A600", label: "Signatures advisory", to: "signatures" },
};

export default function Overview() {
  const session = useSession((s) => s.analysis), shared = useSharedAnalysis();
  const isShared = !!session && shared?.analysedAtISO === session.analysedAtISO;
  const share = async () => { if (session) { await care.saveAnalysis(session); await regenerateDiet(); } };
  return (
    <ResultGate>{(d) => {
      const c = d.clonal_evolution, s = d.signatures, adv = signaturesAdvisory(d);
      const top = s.sbs.slice(0, 5), rest = 1 - top.reduce((a, x) => a + x.weight, 0);
      return (
        <>
          <PageTitle title="Overview" sub={<span className="break-all">{d.input.filename}</span>}
            action={<button type="button" className={isShared ? "btn-quiet" : "btn-primary"} onClick={() => void share()} disabled={isShared}>{isShared ? <><Check size={17} aria-hidden />Shared with patient</> : <><Send size={16} aria-hidden />Share results with patient</>}</button>} />
          <NotReportableBanner d={d} />
          <StatStrip>
            <Stat label="Variants" value={int(d.input.n_variants)} /><Stat label={adv ? "Profile match (diagnostic only)" : "Profile match to COSMIC"} value={s.reconstruction_cosine_similarity.toFixed(3)} unit={s.resolution} />
            <Stat label="Clones" value={c ? c.n_clones : "None"} /><Stat label="Tumour purity" value={c ? pct(c.purity) : "Unknown"} />
          </StatStrip>

          <h2 className="mb-4 text-[20px] font-semibold">What stands out</h2>
          <ol className="mb-10 divide-y divide-line border-y border-line">
            {d.headline_findings.filter((f) => f.kind !== "not_reportable").map((f, i) => {
              const k = KIND[f.kind] ?? { color: "#A9AAB2", label: "Finding" };
              return (
                <li key={i} className={cx("grid gap-x-6 gap-y-1 py-4 sm:grid-cols-[170px_1fr]", f.advisory_only && "opacity-55")}>
                  <div className="flex items-center gap-2 self-start text-[14px] font-medium"><span aria-hidden className="h-2.5 w-2.5 rounded-full" style={{ background: k.color }} />{k.label}</div>
                  <div><p className="text-[17px] font-semibold leading-snug">{f.headline}</p>{f.detail && <div className="mt-1"><Disclosure label="Details"><p className="text-[15px] text-soft">{f.detail}</p></Disclosure></div>}
                    <div className="mt-1 flex flex-wrap items-center gap-3 text-[14px]">{f.advisory_only && <Chip tone="warn">Advisory, not actionable</Chip>}{f.evidence && <span className="text-soft">{f.evidence}</span>}{k.to && <Link to={`/doctor/${k.to}`} className="font-medium text-accent hover:underline">See the data</Link>}</div></div>
                </li>
              );
            })}
          </ol>

          <div className="grid gap-5 lg:grid-cols-2">
            <Figure title="Signature mix" sub={adv ? "Advisory, not actionable" : "Share of mutations by process"} className={cx(adv && "opacity-55")} table={{ head: ["Signature", "Share"], rows: s.sbs.map((x) => [x.signature, pct(x.weight, 1)]) }}>
              <PartsBar parts={[...top.map((x) => ({ label: x.signature, value: x.weight })), ...(rest > 0.004 ? [{ label: "Other", value: rest }] : [])]} format={(v) => pct(v)} />
            </Figure>
            <Figure title="Most disrupted pathways" sub="Z-score against random gene sets" table={{ head: ["Pathway", "z", "p"], rows: d.pathways.pathways.slice(0, 5).map((p) => [p.pathway, p.z_score.toFixed(2), p.p_value.toFixed(3)]) }}>
              <BarList rows={d.pathways.pathways.filter((p) => p.z_score > 0).slice(0, 4).map((p) => ({ key: p.pathway, label: p.pathway, value: p.z_score }))} format={(v) => v.toFixed(1)} />
            </Figure>
            {c && <Figure title="Clones, now and projected" sub="Share of cancer cells in each clone" className="lg:col-span-2"><Fishplot data={c.fishplot} /><p className="mt-3 text-[14px] text-soft">{c.fishplot.note}</p></Figure>}
          </div>

          <div className="mt-8 space-y-4">
            {d.warnings.length > 0 && <Notice title={`${d.warnings.length} warning${d.warnings.length === 1 ? "" : "s"} from the engine`}><ul className="list-disc space-y-1.5 pl-5">{d.warnings.map((w) => <li key={w}>{w}</li>)}</ul></Notice>}
            {d.input_quality && <Verdict q={d.input_quality} />}
          </div>
          {isNotReportable(d) && <p className="mt-4 text-[14px] text-soft">If you share this, the patient sees only a short note that their sample needs a closer look.</p>}
          <p className="num mt-6 text-[14px] text-soft">Analysed in {int(d.timings_ms.total_ms)} ms</p>
        </>
      );
    }}</ResultGate>
  );
}
