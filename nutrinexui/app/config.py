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
def _load_excluded_signatures() -> frozenset[str]:
    """Signatures excluded from fitting, read from data/reference/.

    Kept as data rather than a literal so the exclusion list is auditable and
    can be changed without touching code. The import is local because
    app.reference_tables imports DATA_DIR from this module.
    """
    from app.reference_tables import excluded_signatures
    return excluded_signatures()


class _LazyExcluded(frozenset):
    """Behaves as the frozenset of excluded signatures, loaded on first use."""

    _loaded: frozenset[str] | None = None

    def _resolve(self) -> frozenset[str]:
        if _LazyExcluded._loaded is None:
            _LazyExcluded._loaded = _load_excluded_signatures()
        return _LazyExcluded._loaded

    def __contains__(self, item) -> bool:  # type: ignore[override]
        return item in self._resolve()

    def __iter__(self):
        return iter(self._resolve())

    def __len__(self) -> int:
        return len(self._resolve())


ARTEFACT_SIGNATURES = _LazyExcluded()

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


# ---------------------------------------------------------------- input gates
# Thresholds for the up-front input-quality verdict (app/ingest/quality.py).
# They are here, not inline, so the whole admissions policy can be read in one
# place and changed without touching the checking code.

# Below this many variants no aggregate read-out means anything.
MIN_VARIANTS_FOR_ANY_READOUT = 5
# Above this fraction of unusable rows the file is treated as malformed rather
# than partly readable.
MAX_UNUSABLE_ROW_FRACTION = 0.50
# Below this many substitutions there is no point attempting an SBS profile.
MIN_SNVS_FOR_ANY_PROFILE = 3
# A real export always loses a few rows (ambiguous bases, odd alleles) and a
# few positions to context lookup. Below these the loss is normal and the file
# is not flagged; a verdict that goes amber on every genuine file teaches the
# reader to ignore it.
TOLERATED_ROW_SKIP_FRACTION = 0.05
TOLERATED_CONTEXT_GAP_FRACTION = 0.10
# A reference-allele verdict needs enough covered positions to mean anything.
# Below this many, only a total absence of agreement is treated as decisive.
MIN_POSITIONS_FOR_REFERENCE_VERDICT = 10
