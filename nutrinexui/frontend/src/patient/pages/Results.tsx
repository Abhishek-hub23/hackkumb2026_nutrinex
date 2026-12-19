import { Fragment } from "react";
import { hideFromPatient, signaturesAdvisory } from "../../api/guards";
import type { AnalyzeResponse } from "../../api/types";
import { useSharedAnalysis } from "../../care/hooks";
import { Disclosure, Empty, int, PageTitle } from "../../components/ui";
import { en } from "../../i18n/en";
import { ConceptCard } from "../ConceptCard";
import { explainSignature, plainPathway, roundShare } from "../signatureExplainers";

const t = en.results;
/** The signatures worth a card: at least 5% of the changes, five at most, and only when the read-out is reliable. */
export const patientSignatures = (d: AnalyzeResponse) => (signaturesAdvisory(d) ? [] : [...d.signatures.sbs].filter((s) => s.weight >= 0.05).sort((a, b) => b.weight - a.weight).slice(0, 5));
export const cardCount = (d: AnalyzeResponse) => 2 + patientSignatures(d).length + (d.clonal_evolution ? 1 : 0) + (d.pathways.significant_pathways.length ? 1 : 0) + 1;
const list = (x: string[]) => (x.length < 2 ? x.join("") : `${x.slice(0, -1).join(", ")} and ${x.at(-1)}`);

export function ResultCards({ d }: { d: AnalyzeResponse }) {
  if (hideFromPatient(d)) return <Empty title={en.closerLook.title}>{en.closerLook.body}</Empty>;
  const sigs = patientSignatures(d), ex = sigs.map((s) => ({ s, e: explainSignature(s) }));
  // Two signatures can share one plain explanation; show it once with the shares added up.
  const groups = ex.reduce<{ e: (typeof ex)[number]["e"]; items: typeof sigs }[]>((a, { s, e }) => { const g = a.find((x) => x.e.title === e.title && x.e.text === e.text); if (g) g.items.push(s); else a.push({ e, items: [s] }); return a; }, []);
  const teams = [...new Set(d.pathways.significant_pathways.map(plainPathway))], matched = d.oncology_board.supported_therapies.length > 0;
  const questions = [ex.some((x) => x.e.repair) && en.q.repair, ex.some((x) => x.e.earlier) && en.q.earlier, matched ? en.q.research : en.q.next, d.clonal_evolution && en.q.tree, en.q.tests, en.q.food].filter((q): q is (typeof en.q)[keyof typeof en.q] => !!q);
  const asked = questions.length > 5 ? [...questions.slice(0, 4), en.q.food] : questions;
  return (
    <div>
      <ConceptCard animation="magnifier" title={t.looked.title} you={t.looked.you} more={t.looked.more(d.input.detected_format)}>{t.looked.body(int(d.input.n_variants))}</ConceptCard>
      {groups.length ? <ConceptCard animation="fingerprint" title={t.patterns.title} you={t.patterns.you} more={t.patterns.more}>{t.patterns.body(groups.length)}</ConceptCard> : <ConceptCard animation="fingerprint" title={t.patternsUnsure.title} you={t.patternsUnsure.you}>{t.patternsUnsure.body}</ConceptCard>}
      {groups.map(({ e, items }) => {
        const p = roundShare(items.reduce((a, s) => a + s.weight, 0));
        return (
          <ConceptCard key={e.title} animation={e.animation} title={e.title} you={e.you} share={{ value: p, label: t.share(p) }}
            more={items.map((s) => <Fragment key={s.signature}><p>COSMIC {s.signature}{(s.dna_repair_defect ?? s.proposed_etiology) && `, ${(s.dna_repair_defect ?? s.proposed_etiology ?? "").toLowerCase()}`}. Source: {s.reference}.</p></Fragment>)}>
            {e.text}{items.some((s) => s.bootstrap_stability !== null && s.bootstrap_stability < 0.6) && <p className="mt-2 text-soft">{t.lessCertain}</p>}
          </ConceptCard>
        );
      })}
      {d.clonal_evolution && <ConceptCard animation="tree" title={t.tree.title} you={t.tree.you} more={t.tree.more}>{t.tree.body(d.clonal_evolution.n_clones)}</ConceptCard>}
      {teams.length > 0 && <ConceptCard animation="network" title={t.teams.title} you={t.teams.you} more={<p>{t.teams.more} {list(d.pathways.significant_pathways)}.</p>}>{t.teams.body(list(teams))}</ConceptCard>}
      <ConceptCard animation="book" title={t.research.title} you={matched ? t.research.yesYou : t.research.noYou} more={t.research.more}>{matched ? t.research.yes : t.research.no}</ConceptCard>
      <ConceptCard animation="question" title={t.questions.title}>{t.questions.body}<ul className="mt-4 space-y-3">{asked.map((q) => <li key={q} className="rounded-xl bg-canvas px-4 py-3">{q}</li>)}</ul></ConceptCard>
      <div className="pt-6"><Disclosure label={t.about}><p className="text-[15px] text-soft">{d.oncology_board.disclaimer}</p></Disclosure></div>
    </div>
  );
}

export default function Results() {
  const a = useSharedAnalysis();
  return <><PageTitle title={t.title} sub={a && !hideFromPatient(a.response) ? t.sub : undefined} />{a ? <ResultCards d={a.response} /> : <Empty title={en.noResults.title}>{en.noResults.body}</Empty>}</>;
}
