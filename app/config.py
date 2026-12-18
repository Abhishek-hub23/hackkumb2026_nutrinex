"""Central configuration. Every random seed used anywhere in NutriNex lives here."""
from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
REFERENCE_DIR = DATA_DIR / "reference"

# ---------------------------------------------------------------- seeds
# Every stochastic step reads its seed from here so a judge can reproduce
# the headline numbers from the frozen commit.
SEED = 42
SEEDS = (42, 43, 44, 45, 46)  # the 5 runs reported in EVAL_REPORT.md

# ---------------------------------------------------------------- files
COSMIC_SBS_FILE = REFERENCE_DIR / "COSMIC_v3.4_SBS_GRCh37.txt"
COSMIC_ID_FILE = REFERENCE_DIR / "COSMIC_v3.4_ID_GRCh37.txt"
PATHWAY_GRAPH_FILE = REFERENCE_DIR / "pathway_graph.tsv"
PATHWAY_SETS_FILE = REFERENCE_DIR / "reactome_pathways.tsv"
EVIDENCE_FILE = REFERENCE_DIR / "therapy_evidence.tsv"
SIGNATURE_ETIOLOGY_FILE = REFERENCE_DIR / "signature_etiology.tsv"

# COSMIC signatures flagged by Alexandrov Lab as possible sequencing artefacts.
# Excluded from the default fitting candidate set, as SigProfilerAssignment does.
ARTEFACT_SIGNATURES = frozenset(
    ["SBS27", "SBS43", "SBS45", "SBS46", "SBS47", "SBS48", "SBS49", "SBS50",
     "SBS51", "SBS52", "SBS53", "SBS54", "SBS55", "SBS56", "SBS57", "SBS58",
     "SBS59", "SBS60", "SBS95"]
)

# ---------------------------------------------------------------- fitting
# Minimum gain in reconstruction cosine required to admit one more signature.
FORWARD_SELECTION_MIN_GAIN = 0.0005
# Signatures contributing less than this fraction of the mutation burden are dropped.
MIN_SIGNATURE_WEIGHT = 0.01
# Hard cap on how many signatures may be assigned to one sample.
MAX_SIGNATURES_PER_SAMPLE = 10

# ---------------------------------------------------------------- clonal
# Subclones below this cancer-cell-fraction are "low-VAF branch" candidates.
BRANCH_CCF_CEILING = 0.60
TRUNK_CCF_FLOOR = 0.75
MIN_CLUSTER_MUTATIONS = 3
MAX_CLONES = 6

# Optional: a local GRCh37/38 FASTA for deriving trinucleotide context when the
# input file does not carry it. Never required; never fetched over the network.
GENOME_FASTA = os.environ.get("NUTRINEX_GENOME_FASTA") or None
