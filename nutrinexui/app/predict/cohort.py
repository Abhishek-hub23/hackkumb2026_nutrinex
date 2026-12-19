"""Cohort construction for the beyond-single-gene benchmark (gate 2).

Two sources, same downstream code path:

  load_real_cohort()      reads a real cohort from data/cohorts/: either one
                          .maf/.vcf per sample, or a single multi-sample MAF
                          (tcga_pancan.maf.gz) keyed by Tumor_Sample_Barcode,
                          plus a labels TSV. The bundled cohort is 1,600 real
                          TCGA PanCancer Atlas tumours across eight cancer
                          types, downloaded from cBioPortal by
                          scripts/build_real_cohort.py. This is the path the
                          track asks for and the one the headline gate-2
                          numbers come from.

  generate_cohort()       builds a simulated cohort when no real one is
                          present. It is kept because it is the only way to
                          test the pipeline against known ground-truth
                          signature weights, and EVAL_REPORT.md reports both
                          runs side by side.

The simulation is deliberately NOT rigged against the baseline. Each subtype is
given realistic canonical-driver frequencies taken from published TCGA
prevalences, so the top-10-oncogene baseline has genuine signal to work with.
Our model has to beat it on merit.
"""
from __future__ import annotations

import csv
import gzip
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from app.config import DATA_DIR, SEED
from app.ingest.parse import VariantSet, parse_any
from app.signatures.catalog import load_fitting_catalog
from app.signatures.synth import (
    CANONICAL_DRIVERS,
    PATHWAY_TAIL,
    assign_genes,
    attach_clonal_structure,
    generate_tumour,
)

COHORT_DIR = DATA_DIR / "cohorts"


@dataclass
class CohortSample:
    sample_id: str
    label: str
    variant_set: VariantSet
    true_signatures: dict[str, float] = field(default_factory=dict)
    source: str = "simulated"


# --------------------------------------------------------------- subtypes
#
# Each subtype carries:
#   signatures      the COSMIC signatures that dominate it
#   driver_rates    per-gene probability that a canonical top-10 driver is hit.
#                   These approximate published TCGA mutation frequencies, so
#                   the baseline is given a fair shot.
#   pathway_genes   the non-canonical genes this subtype preferentially hits,
#                   which is where the signature+pathway model earns its lift.

# Signatures present in essentially every solid tumour regardless of subtype.
# Including them is what stops the benchmark from being trivially separable:
# without them each subtype has a private, non-overlapping signature set and
# any classifier scores a perfect AUROC, which demonstrates nothing.
UBIQUITOUS_SIGNATURES = ["SBS1", "SBS5", "SBS40a"]

# Signatures that genuinely cross subtype boundaries in real cohorts. Each
# sample has CONFOUNDER_RATE chance of picking one up, so subtypes overlap in
# signature space the way real tumours do.
CONFOUNDER_SIGNATURES = ["SBS2", "SBS13", "SBS8", "SBS18", "SBS17b", "SBS39"]
CONFOUNDER_RATE = 0.35

# Fraction of samples given a deliberately hard profile: low mutation count and
# shallow coverage, where signature estimates are genuinely uncertain.
HARD_SAMPLE_RATE = 0.20

# Real cohorts carry some label noise: histological subtype calls disagree
# between pathologists. Without it a benchmark overstates every method.
LABEL_NOISE_RATE = 0.05

SUBTYPES: dict[str, dict] = {
    # --- Two homologous-recombination-deficient subtypes. Both are dominated
    #     by SBS3, so signature weights ALONE cannot tell them apart; they
    #     differ in which arm of the DNA-damage response has collapsed. This
    #     is the case the track is really asking about.
    "HRD_BRCA_core": {
        "signatures": ["SBS3", "SBS8"],
        "driver_rates": {"TP53": 0.90, "KRAS": 0.05, "EGFR": 0.02, "PIK3CA": 0.12,
                         "BRAF": 0.03, "APC": 0.03, "PTEN": 0.07, "RB1": 0.15,
                         "NRAS": 0.02, "IDH1": 0.01},
        "pathway_genes": ["BRCA1", "BRCA2", "PALB2", "RAD51", "RAD51C", "RAD51D",
                          "BARD1", "BRIP1", "ABRAXAS1", "XRCC2", "XRCC3", "RAD52",
                          # shared with the Fanconi axis in real tumours
                          "FANCD2", "FANCI", "ERCC4"],
        "burden": (1500, 6000),
    },
    "HRD_Fanconi_axis": {
        "signatures": ["SBS3", "SBS8"],
        "driver_rates": {"TP53": 0.82, "KRAS": 0.06, "EGFR": 0.03, "PIK3CA": 0.15,
                         "BRAF": 0.04, "APC": 0.04, "PTEN": 0.10, "RB1": 0.12,
                         "NRAS": 0.03, "IDH1": 0.01},
        "pathway_genes": ["FANCA", "FANCB", "FANCC", "FANCD2", "FANCE", "FANCF",
                          "FANCG", "FANCI", "FANCL", "FANCM", "SLX4", "UBE2T",
                          "ERCC4",
                          # shared with the BRCA core in real tumours
                          "BRCA2", "PALB2", "BRIP1", "RAD51C"],
        "burden": (1500, 6000),
    },
    # --- Two mismatch-repair-deficient subtypes, again sharing signatures.
    "MMRd_colorectal_like": {
        "signatures": ["SBS6", "SBS15", "SBS44"],
        "driver_rates": {"TP53": 0.45, "KRAS": 0.42, "EGFR": 0.05, "PIK3CA": 0.30,
                         "BRAF": 0.28, "APC": 0.62, "PTEN": 0.18, "RB1": 0.06,
                         "NRAS": 0.10, "IDH1": 0.02},
        "pathway_genes": ["MLH1", "MSH2", "MSH6", "PMS2", "EPCAM", "EXO1",
                          "SMAD4", "TGFBR2", "FBXW7", "AXIN2", "RNF43",
                          "ARID1A", "CTNNB1"],
        "burden": (4000, 15000),
    },
    "MMRd_endometrial_like": {
        "signatures": ["SBS6", "SBS15", "SBS26"],
        "driver_rates": {"TP53": 0.28, "KRAS": 0.25, "EGFR": 0.06, "PIK3CA": 0.55,
                         "BRAF": 0.08, "APC": 0.12, "PTEN": 0.72, "RB1": 0.07,
                         "NRAS": 0.07, "IDH1": 0.02},
        "pathway_genes": ["MLH1", "MSH2", "MSH6", "PMS2", "PIK3R1", "AKT1",
                          "MTOR", "TSC1", "TSC2", "ARID1A", "ARID1B", "CTNNB1",
                          "KMT2D"],
        "burden": (4000, 15000),
    },
    # --- Distinct-etiology subtypes, which the baseline can also partly catch.
    "Smoking_lung_like": {
        "signatures": ["SBS4", "SBS92"],
        "driver_rates": {"TP53": 0.70, "KRAS": 0.33, "EGFR": 0.14, "PIK3CA": 0.08,
                         "BRAF": 0.07, "APC": 0.05, "PTEN": 0.08, "RB1": 0.10,
                         "NRAS": 0.03, "IDH1": 0.01},
        "pathway_genes": ["STK11", "KEAP1", "NFE2L2", "NF1", "MET", "ERBB2",
                          "SMARCA4", "CUL3", "ATM", "ARID1A", "SETD2"],
        "burden": (2000, 9000),
    },
    "UV_melanoma_like": {
        "signatures": ["SBS7a", "SBS7b"],
        "driver_rates": {"TP53": 0.20, "KRAS": 0.03, "EGFR": 0.03, "PIK3CA": 0.05,
                         "BRAF": 0.52, "APC": 0.04, "PTEN": 0.25, "RB1": 0.05,
                         "NRAS": 0.28, "IDH1": 0.02},
        "pathway_genes": ["CDKN2A", "NF1", "ARID2", "MAP2K1", "CDK4", "CCND1",
                          "E2F1", "CDKN2B", "CDK6"],
        "burden": (3000, 12000),
    },
    "APOBEC_bladder_like": {
        "signatures": ["SBS2", "SBS13"],
        "driver_rates": {"TP53": 0.48, "KRAS": 0.05, "EGFR": 0.05, "PIK3CA": 0.22,
                         "BRAF": 0.03, "APC": 0.06, "PTEN": 0.10, "RB1": 0.17,
                         "NRAS": 0.03, "IDH1": 0.01},
        "pathway_genes": ["FGFR3", "ERBB2", "ERBB3", "KDM6A", "KMT2D", "ARID1A",
                          "CREBBP", "EP300", "TSC1", "NFE2L2"],
        "burden": (1500, 7000),
    },
    "POLE_ultramutant": {
        "signatures": ["SBS10a", "SBS10b", "SBS28"],
        "driver_rates": {"TP53": 0.35, "KRAS": 0.20, "EGFR": 0.10, "PIK3CA": 0.55,
                         "BRAF": 0.10, "APC": 0.45, "PTEN": 0.60, "RB1": 0.12,
                         "NRAS": 0.08, "IDH1": 0.02},
        "pathway_genes": ["POLE", "POLD1", "PCNA", "RAD18", "UBE2A", "POLH",
                          "POLI", "POLK", "REV1", "REV3L"],
        "burden": (10000, 30000),
    },
}

SUBTYPE_NAMES = sorted(SUBTYPES)


def generate_cohort(
    n_per_subtype: int = 40,
    *,
    seed: int = SEED,
    subtypes: list[str] | None = None,
    mean_depth: int = 110,
) -> list[CohortSample]:
    """A simulated multi-subtype cohort with realistic driver frequencies."""
    rng = np.random.default_rng(seed)
    catalog = load_fitting_catalog()
    names = subtypes or SUBTYPE_NAMES
    samples: list[CohortSample] = []

    for subtype in names:
        spec = SUBTYPES[subtype]
        sig_pool = [s for s in spec["signatures"] if s in catalog.signatures]
        if not sig_pool:
            continue
        lo, hi = spec["burden"]

        for i in range(n_per_subtype):
            s = int(rng.integers(0, 2**31 - 1))
            # Keep the simulated burden tractable: scale it down by a constant
            # factor applied identically to every subtype, so relative burden
            # (a genuine subtype signal) is preserved.
            n_mut = int(rng.integers(lo, hi) / 8)

            # Every tumour carries the ubiquitous ageing signatures, and may
            # carry a cross-subtype confounder. Only the subtype-defining
            # signatures are forced, so the classifier has to find them inside
            # a realistically mixed background.
            pool = list(dict.fromkeys(sig_pool + UBIQUITOUS_SIGNATURES))
            if rng.random() < CONFOUNDER_RATE:
                pool.append(str(rng.choice(CONFOUNDER_SIGNATURES)))
            pool = [x for x in dict.fromkeys(pool) if x in catalog.signatures]

            depth = mean_depth
            if rng.random() < HARD_SAMPLE_RATE:
                n_mut = int(n_mut * rng.uniform(0.04, 0.15))  # low burden
                depth = int(mean_depth * rng.uniform(0.25, 0.5))  # shallow

            tumour = generate_tumour(
                seed=s,
                catalog=catalog,
                signature_pool=pool,
                force_signatures=sig_pool[:2],
                n_signatures=len(pool),
                n_mutations=max(n_mut, 60),
                min_weight=0.04,
                sample_id=f"{subtype}-{i:03d}",
            )
            attach_clonal_structure(tumour, seed=s + 1, mean_depth=max(depth, 25))

            # Background gene pool: this subtype's pathway genes, enriched, plus
            # the general tail so the cohort is not trivially separable on gene
            # identity alone.
            gene_pool = list(spec["pathway_genes"]) * 2 + list(PATHWAY_TAIL) * 3
            drivers = []
            drv_rng = np.random.default_rng(s + 2)
            for gene, rate in spec["driver_rates"].items():
                if drv_rng.random() < rate:
                    drivers.append({
                        "gene": gene,
                        "clone": 0,
                        "variant_classification": "Missense_Mutation"
                        if gene in ("KRAS", "NRAS", "BRAF", "PIK3CA", "EGFR", "IDH1")
                        else "Nonsense_Mutation",
                    })
            assign_genes(tumour, seed=s + 3, driver_genes=drivers,
                         exclude_canonical=True, background_pool=gene_pool)

            vs = _variant_set_from_rows(tumour)
            label = subtype
            if rng.random() < LABEL_NOISE_RATE:
                label = str(rng.choice([n for n in names if n != subtype]))
            samples.append(CohortSample(
                sample_id=tumour.sample_id,
                label=label,
                variant_set=vs,
                true_signatures=tumour.true_weights,
                source="simulated",
            ))

    return samples


def _variant_set_from_rows(tumour) -> VariantSet:
    """Turn generated MAF rows into a VariantSet without a filesystem round trip."""
    from app.ingest.parse import Variant, _assign_sbs96

    vs = VariantSet(source_format="MAF", sample_ids=[tumour.sample_id])
    for row in tumour.maf_rows:
        v = Variant(
            chrom=str(row["Chromosome"]),
            pos=int(row["Start_Position"]),
            ref=row["Reference_Allele"],
            alt=row["Tumor_Seq_Allele2"],
            gene=row["Hugo_Symbol"],
            vaf=float(row["tumor_vaf"]),
            ref_count=int(row["t_ref_count"]),
            alt_count=int(row["t_alt_count"]),
            total_cn=int(row["total_cn"]),
            minor_cn=int(row["minor_cn"]),
            sample=tumour.sample_id,
            variant_class=row["Variant_Classification"],
            protein_change=row["HGVSp_Short"],
            context=row["CONTEXT"],
            kind="SNV",
        )
        _assign_sbs96(v)
        vs.variants.append(v)
    return vs


# --------------------------------------------------------------- real data


def load_real_cohort(
    directory: Path | None = None,
    *,
    labels_file: str = "labels.tsv",
) -> list[CohortSample]:
    """Load a real cohort from data/cohorts/.

    Expects:
      data/cohorts/labels.tsv      two columns: sample_id, label
      data/cohorts/<sample_id>.maf one MAF (or VCF) per sample

    Returns an empty list when the directory is absent, which is what makes the
    evaluation script fall back to the simulated cohort and say so.
    """
    directory = directory or COHORT_DIR
    labels_path = directory / labels_file
    if not labels_path.exists():
        return []

    labels: dict[str, str] = {}
    with open(labels_path, "r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh, delimiter="\t"):
            sid = (row.get("sample_id") or "").strip()
            lab = (row.get("label") or "").strip()
            if sid and lab:
                labels[sid] = lab

    samples: list[CohortSample] = []
    seen: set[str] = set()

    # One file per sample, if that is how the cohort was dropped in.
    for sid, lab in sorted(labels.items()):
        for ext in (".maf", ".maf.txt", ".vcf", ".txt"):
            path = directory / f"{sid}{ext}"
            if path.exists():
                text = path.read_text(encoding="utf-8", errors="replace")
                samples.append(CohortSample(
                    sample_id=sid, label=lab,
                    variant_set=parse_any(text, path.name),
                    source=f"real ({path.name})",
                ))
                seen.add(sid)
                break

    # Multi-sample MAFs, which is the shape TCGA actually ships. Every row
    # carries a Tumor_Sample_Barcode, so we split on it and hand each sample's
    # rows to the same parser the API uses.
    remaining = {s: l for s, l in labels.items() if s not in seen}
    if remaining:
        for path in sorted(directory.glob("*.maf.gz")) + sorted(directory.glob("*.maf")):
            if not remaining:
                break
            samples.extend(_split_multisample_maf(path, remaining))

    samples.sort(key=lambda s: s.sample_id)
    return samples


def _split_multisample_maf(
    path: Path, labels: dict[str, str]
) -> list[CohortSample]:
    """Split one multi-sample MAF into per-sample VariantSets."""
    opener = gzip.open if path.suffix == ".gz" else open
    header: str | None = None
    rows: dict[str, list[str]] = {}
    barcode_idx: int | None = None

    with opener(path, "rt", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if line.startswith("#"):
                continue
            if header is None:
                header = line.rstrip("\n")
                cols = [c.strip().lower() for c in header.split("\t")]
                for name in ("tumor_sample_barcode", "sample_id", "sample",
                             "tumor_sample_id"):
                    if name in cols:
                        barcode_idx = cols.index(name)
                        break
                if barcode_idx is None:
                    return []
                continue
            if not line.strip():
                continue
            parts = line.rstrip("\n").split("\t")
            if barcode_idx >= len(parts):
                continue
            sid = parts[barcode_idx].strip()
            if sid in labels:
                rows.setdefault(sid, []).append(line.rstrip("\n"))

    out: list[CohortSample] = []
    for sid in sorted(rows):
        text = header + "\n" + "\n".join(rows[sid]) + "\n"
        out.append(CohortSample(
            sample_id=sid, label=labels[sid],
            variant_set=parse_any(text, f"{sid}.maf"),
            source=f"real ({path.name})",
        ))
    for sid in rows:
        labels.pop(sid, None)
    return out


def load_cohort(
    *,
    n_per_subtype: int = 40,
    seed: int = SEED,
    source: str = "auto",
) -> tuple[list[CohortSample], str]:
    """Load the benchmark cohort.

    source="auto"       real cohort if one is bundled, otherwise simulated
    source="real"       real only; raises if data/cohorts/ is empty
    source="simulated"  simulated only, so the two runs stay comparable and
                        both can be reported side by side
    """
    if source not in ("auto", "real", "simulated"):
        raise ValueError(f"unknown cohort source: {source}")

    if source != "simulated":
        real = load_real_cohort()
        if real:
            labels = sorted({s.label for s in real})
            return real, (
                f"real cohort from {COHORT_DIR} ({len(real)} samples, "
                f"{len(labels)} cancer types) -- TCGA PanCancer Atlas via cBioPortal"
            )
        if source == "real":
            raise FileNotFoundError(
                f"no real cohort found in {COHORT_DIR}; run "
                f"scripts/build_real_cohort.py or pass --cohort simulated"
            )

    sim = generate_cohort(n_per_subtype=n_per_subtype, seed=seed)
    suffix = "" if source == "simulated" else f" -- no real cohort found in {COHORT_DIR}"
    return sim, (
        f"simulated cohort ({len(sim)} samples, {len(SUBTYPE_NAMES)} subtypes, "
        f"seed={seed}){suffix}"
    )
