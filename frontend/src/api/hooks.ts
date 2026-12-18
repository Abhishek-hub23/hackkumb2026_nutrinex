import { useQuery } from "@tanstack/react-query";
import { getJson, getText } from "./client";
import type { Ablation, Config, EvidenceRow, Gate1, Gate2, Gate3, GlossaryRow, Health, SampleMeta } from "./types";

const useGet = <T,>(path: string, enabled = true) =>
  useQuery({ queryKey: ["api", path], queryFn: () => getJson<T>(path), staleTime: 5 * 60_000, retry: 1, enabled });

export const useHealth = () =>
  useQuery({ queryKey: ["health"], queryFn: () => getJson<Health>("/health"), refetchInterval: 15_000, retry: 0 });
export const useConfig = () => useGet<Config>("/config");
export const useSamples = () => useGet<{ samples: SampleMeta[]; note: string }>("/samples");
export const useDemos = () => useGet<{ fixtures: { file: string; purpose?: string }[]; note?: string }>("/demo");
export const useGlossary = (q: string, on: boolean) => useGet<{ signatures: GlossaryRow[]; n_signatures: number }>(`/signatures?q=${encodeURIComponent(q)}`, on);
export const useEvidence = (gene: string, drug: string, on: boolean) => {
  const p = new URLSearchParams();
  if (gene) p.set("gene", gene);
  if (drug) p.set("drug", drug);
  return useGet<{ n_rows: number; rows: EvidenceRow[] }>(`/evidence?${p}`, on);
};
export const useReference = () => useGet<{ network_calls_at_runtime: number; cosmic_sbs_signatures: number; pathway_graph_genes: number; evidence_rows: number }>("/reference");
export const useTables = () => useGet<{ tables: { file: string; bytes: number; rows: number | null }[]; total_bytes: number; note: string }>("/reference/tables");
export const useCohort = () => useGet<{ available: boolean; n_samples: number; classes: Record<string, number>; provenance?: string }>("/cohort");
export const useGate1 = () => useGet<Gate1>("/gates/gate1_signature_recovery");
export const useGate2 = () => useGet<Gate2>("/gates/gate2_baseline_comparison_real");
export const useGate3 = () => useGet<Gate3>("/gates/gate3_stage");
export const useAblation = () => useGet<Ablation>("/gates/ablation_real");

/** Where an analysed file came from, so it can be fetched again after a reload. */
export type Source = { type: "upload" } | { type: "demo"; name: string } | { type: "sample"; id: string; file: string };
export async function fetchSource(s: Exclude<Source, { type: "upload" }>): Promise<File> {
  return s.type === "demo"
    ? new File([await getText(`/demo/${encodeURIComponent(s.name)}`)], s.name)
    : new File([await getText(`/samples/${encodeURIComponent(s.id)}?download=true`)], s.file);
}
