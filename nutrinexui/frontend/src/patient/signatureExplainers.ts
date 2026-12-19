import type { SbsSignature } from "../api/types";
import type { AnimationName } from "./animations";

export interface Explainer { title: string; text: string; you: string; animation: AnimationName; repair?: boolean; earlier?: boolean }

const YOU = "Your doctor can tell you whether this matters for your care.";
const USEFUL = "This is useful for your doctor to know when planning your care.";

/** Matches in a fixed order: repair fault, earlier treatment, signature name, words in the cause, then a neutral fallback. */
export function explainSignature(s: Pick<SbsSignature, "signature" | "dna_repair_defect" | "treatment_exposure" | "proposed_etiology">): Explainer {
  const defect = (s.dna_repair_defect ?? "").toLowerCase(), cause = (s.proposed_etiology ?? "").toLowerCase(), name = s.signature;
  const is = (...n: string[]) => n.includes(name);
  if (defect.includes("homologous recombination")) return { repair: true, animation: "repair", title: "A DNA repair tool isn't working well", text: "Cells have toolkits to fix broken DNA. One of these tools, which fixes both strands of a broken DNA ladder, seems not to be working well in the tumour.", you: "This is useful to know, because some treatments are designed around it." };
  if (defect.includes("mismatch")) return { repair: true, animation: "spellcheck", title: "The DNA spell-checker isn't working well", text: "When cells copy their DNA, a spell-checker usually fixes typos. In the tumour, this spell-checker seems weak, so typos build up.", you: "Doctors find this very useful to know." };
  if (defect.includes("polymerase") || is("SBS10a", "SBS10b")) return { repair: true, animation: "copier", title: "The DNA copier makes extra typos", text: "The machine that copies DNA has a proof-reading step. In the tumour it seems to skip it, so many small changes appear.", you: USEFUL };
  if (s.treatment_exposure) return { earlier: true, animation: "stamp", title: "A mark like one left by treatment", text: `Some treatments leave their own fingerprint on tumour DNA. We can see one that looks like the mark of ${s.treatment_exposure} treatment.`, you: "This helps your doctor understand your history. If you never had this treatment, tell them." };
  if (is("SBS1", "SBS5")) return { animation: "clock", title: "Natural wear with time", text: "Some changes build up slowly in all cells as we age, like a clock ticking.", you: "This one is common and expected." };
  if (is("SBS2", "SBS13") || cause.includes("apobec")) return { animation: "scissors", title: "The body's own editing enzymes", text: "Our cells have editing enzymes that normally help fight viruses. Sometimes they also edit the cell's own DNA.", you: YOU };
  if (is("SBS18", "SBS36") || cause.includes("reactive oxygen")) return { animation: "sparks", title: "Wear from oxygen stress", text: "Normal life in cells produces \u201coxygen sparks\u201d that can nick DNA. This pattern shows that kind of wear.", you: "This happens in everyone's cells to some degree." };
  if (is("SBS4", "SBS92") || cause.includes("tobacco")) return { animation: "smoke", title: "A pattern linked to tobacco smoke", text: "This pattern is often seen with tobacco smoke exposure.", you: YOU };
  if (/^SBS7[a-d]$/.test(name) || cause.includes("ultraviolet")) return { animation: "sun", title: "A pattern linked to sunlight", text: "This pattern comes from ultraviolet light, like strong sunlight.", you: YOU };
  const known = cause && !/unknown|artefact|artifact/.test(cause);
  return { animation: "helix", title: `Pattern ${name}`, text: `Scientists have seen this pattern before. Its likely cause is ${known ? `recorded as: ${s.proposed_etiology!.charAt(0).toLowerCase()}${s.proposed_etiology!.slice(1)}` : "not yet known"}.`, you: YOU };
}

const PLAIN_PATHWAYS: Record<string, string> = {
  "Fanconi Anaemia Pathway": "a DNA repair team", "Homologous Recombination Repair": "the team that mends broken DNA", "DNA Mismatch Repair": "the DNA spell-checking team", "Base Excision Repair": "the team that fixes small DNA damage",
  "Nucleotide Excision Repair": "the team that removes bulky DNA damage", "Non-Homologous End Joining": "the team that rejoins broken DNA", "DNA Damage Checkpoint Signalling": "the DNA safety-check team", "Cell Cycle G1/S Checkpoint": "the team that times cell growth",
  "Apoptosis Regulation": "the team that clears old cells", "Chromatin Remodelling and Modification": "the DNA packing team", "TP53 Transcriptional Network": "the cell's guardian team", "Translesion Synthesis and Replicative Polymerases": "the DNA copying team",
  "PI3K-AKT-MTOR Signalling": "a growth signal team", "RTK-RAS-MAPK Signalling": "a growth signal relay team", "WNT Signalling": "a cell messaging team", "NOTCH Signalling": "a team that helps neighbouring cells talk", "TGF-Beta Signalling": "a team that balances growth",
  "Hypoxia and Angiogenesis": "the oxygen supply team", "Oxidative Stress Response": "the team that handles oxygen stress", "Hormone Receptor Signalling": "the hormone message team",
};
export const plainPathway = (name: string) => PLAIN_PATHWAYS[name] ?? `a cell team called ${name}`;

/** Rounded to the nearest 5, never shown as zero. */
export const roundShare = (w: number) => Math.max(5, Math.round((w * 100) / 5) * 5);
