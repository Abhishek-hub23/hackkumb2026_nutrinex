// Mirrors docs/FRONTEND_API.md. Anything that can be null or absent is marked so.

export interface QualityCheck { check: string; label: string; status: "pass" | "warn" | "fail"; detail: string; value?: number | null }
export interface InputQuality {
  status: "ok" | "degraded" | "rejected"; verdict: string; signatures_reportable: boolean;
  n_failed: number; n_warnings: number; blocking_reasons: string[]; checks: QualityCheck[];
  thresholds?: Record<string, number>;
}

export interface HeadlineFinding { kind: string; headline: string; detail?: string; evidence?: string; advisory_only?: boolean }

export interface SbsSignature {
  signature: string; weight: number; mutations_attributed: number;
  proposed_etiology: string | null; dna_repair_defect: string | null; treatment_exposure: string | null;
  bootstrap_stability: number | null; reference: string;
}
export interface Signatures {
  reportable?: boolean; not_reportable_reason?: string | null;
  resolution: "SBS96" | "SBS6"; reference_catalogue: string; candidate_signatures: number;
  mutations_classified: number; reconstruction_cosine_similarity: number; sbs: SbsSignature[];
  // The engine's indel block has no fixed contract yet.
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  indel: { signatures: any[] } | null;
  profile_96?: Record<string, number>;
}

export interface Clone {
  clone_id: number; role: "trunk" | "branch" | "subclone"; label: string; parent: number | null;
  ccf: number; ccf_sd: number; n_mutations: number; genes: string[]; driver_genes: string[];
  signature_weights: Record<string, number>;
}
export interface FishSeries { clone_id: number; label: string; role: string; parent: number | null; n_mutations: number; driver_genes: string[]; fractions: number[] }
export interface Histogram { n_bins: number; range: [number, number]; counts: number[] }
export interface ClonalEvolution {
  purity: number; purity_source: string; n_clones: number; clones: Clone[];
  tree_edges: { parent: number | null; child: number }[];
  fishplot: { timepoints: string[]; note: string; series: FishSeries[] };
  vaf_histogram?: Histogram; ccf_histogram?: Histogram; seed: number; warnings: string[];
}

export interface PathwayRow {
  pathway: string; disruption_score: number; z_score: number; p_value: number; genes_in_pathway: number;
  mutated_genes_in_pathway: number; mutated_genes: string[]; implicated_by_propagation: string[]; fraction_directly_hit: number;
}
export interface Pathways {
  method: string; restart_probability: number; n_permutations: number; seed: number;
  genes_matched_to_graph: number; genes_not_in_graph: number; genes_not_in_graph_examples: string[];
  pathways: PathwayRow[]; significant_pathways: string[]; top_propagated_genes: { gene: string; score: number }[];
}

export interface Biomarker {
  evidence_id: string; drug?: string; direction?: string; evidence_level?: string;
  biomarker: { gene_or_signature: string; alteration: string; alteration_type: string };
  disease_context?: string; matched_on: "specific_variant" | "gene" | "signature"; matched_value?: string;
  signature_corroboration?: string; signature_corroboration_detail?: string; supporting_variants?: string[];
  clone_id?: number | null;
  citation: { source_database: string; reference: string; pmid?: string; doi?: string; url?: string };
  summary?: string;
}
export interface Therapy {
  drug: string; direction: "sensitivity" | "resistance"; best_evidence_level: "A" | "B" | "C" | "D" | "E";
  n_supporting_biomarkers: number; signature_corroborated: boolean; clones_involved: number[]; biomarkers: Biomarker[];
}
export interface OncologyBoard {
  grounding_policy: string; corroboration_policy: string;
  evidence_table: { file: string; total_rows: number; source_databases: string[]; rows_matched_by_this_tumour: number; rows_corroborated: number; rows_uncorroborated: number };
  supported_therapies: Therapy[]; therapies_with_resistance_evidence: Therapy[];
  unconfirmed_gene_level_findings: Biomarker[]; prognostic_evidence: Biomarker[];
  n_ungrounded_claims: number; disclaimer: string; no_evidence_notice?: string;
  withheld?: boolean; withheld_scope?: "all" | "signature_derived"; withheld_reason?: string; withheld_therapy_count?: number;
}

export interface RotationRun {
  schedule: string[]; cycles_simulated: number; burden_trajectory: number[]; per_clone_trajectory: Record<string, number[]>;
  time_to_resistance_cycles: number | null; final_tumour_burden: number; peak_resistant_clone_fraction: number;
}
export interface TherapyRotation {
  available: boolean; reason?: string;
  model?: { type: string; base_growth_rate_per_cycle: number; carrying_capacity: number; cycles_per_drug_before_rotation: number; sensitive_kill_rate: number; resistant_kill_floor: number; seed: number; caveat: string };
  drugs_considered?: string[]; drug_grounding?: Record<string, string[]>;
  recommended_rotation?: RotationRun; best_monotherapy?: RotationRun | null;
  rotation_advantage_cycles?: number | null; schedules?: RotationRun[];
}

export interface Timings { ingest_ms: number; signatures_ms: number; clonal_ms: number; pathways_ms: number; evidence_ms: number; therapy_ms: number; total_ms: number }

export interface AnalyzeResponse {
  nutrinex_version: string; seed: number; input_quality?: InputQuality;
  input: { filename: string; detected_format: "MAF" | "VCF"; sample_ids: string[]; n_variants: number; n_snvs: number; n_indels: number; n_snvs_with_trinucleotide_context: number; n_variants_with_vaf: number };
  headline_findings: HeadlineFinding[]; signatures: Signatures; clonal_evolution: ClonalEvolution | null;
  pathways: Pathways; oncology_board: OncologyBoard; therapy_rotation: TherapyRotation;
  warnings: string[]; timings_ms: Timings;
  reproducibility: { seed: number; deterministic: boolean; note: string };
}

export interface ParseResponse {
  filename: string; detected_format: string; columns_seen: string[]; n_variants: number; n_snvs: number; n_indels: number;
  n_snvs_with_trinucleotide_context: number; n_variants_with_vaf: number; sample_ids: string[];
  genome_builds_declared: string[]; context_source_used: string | null; resolution_that_would_be_used: string; warnings: string[];
}

export interface CohortSample {
  sample_id: string; n_variants: number; resolution?: string; signatures?: { signature: string; weight: number }[];
  n_clones?: number | null; significant_pathways?: string[]; supported_therapies?: unknown[]; withheld?: boolean; headline?: string | null; warnings?: string[];
}
export interface CohortResponse { input: { n_samples_in_file: number; n_samples_analysed: number }; samples: CohortSample[] }

export interface Health { status: string; version: string; seed: number; cosmic_sbs_signatures: number; fitting_candidate_signatures: number; evidence_rows: number; offline: boolean }
export interface Config {
  version: string; seeds: { default: number; protocol: number[] };
  signature_fitting: Record<string, number | string[]>; clonal: Record<string, number>;
  confidence_gate: { min_mutations_for_signature_readout: number; min_reconstruction_cosine: number; min_weight_for_headline: number };
  context_sources: { bundled_builds: Record<string, { file: string; bytes: number; bases_covered: number }>; genome_fasta_override: string | null; note: string };
  max_upload_bytes: number;
}
export interface SampleMeta {
  id: string; title: string; file: string; study: string; sample_barcode: string; n_mutations: number;
  expected_etiology: string; expected_signatures: string[]; citation: string;
}
export interface GlossaryRow { signature: string; used_for_fitting: boolean; proposed_etiology: string | null; dna_repair_defect: string | null; treatment_exposure: string | null }
export interface EvidenceRow { evidence_id: string; gene: string; alteration: string; drug: string; evidence_direction: string; evidence_level: string; disease: string; source_db: string; citation: string; pmid?: string; doi?: string; url?: string; summary: string }

export interface Gate1 {
  overall: { total_tumours: number; mean_weight_cosine: number; mean_recall: number; mean_precision: number; gate_target: number; gate_passed: boolean };
  per_seed: { seed: number; rows: { weight_cosine: number }[] }[];
}
export interface Gate2 {
  overall: { cohort_provenance: string; baseline_blind_auroc_mean: number; nutrinex_blind_auroc_mean: number; blind_auroc_delta_mean: number; wins: number; n_seeds: number; gate_passed: boolean };
  per_seed: { seed: number; n_blind: number; baseline: { blind_auroc: number }; nutrinex: { blind_auroc: number } }[];
}
export interface Gate3 { checks: { check: string; passed: boolean; detail: string }[]; n_passed: number; n_checks: number; all_passed: boolean; runtime_ms: number }
export interface Ablation { blocks: { block: string; blind_auroc_mean: number; blind_auroc_sd: number; delta_vs_baseline: number }[]; cost_of_dropping_pathways: number; cost_of_dropping_signatures: number }
