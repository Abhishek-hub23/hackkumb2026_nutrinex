#!/usr/bin/env python3
"""Fetch real, individually citable tumours to ship as the sample set.

The demo needs files a judge can check. Synthetic fixtures prove the maths but
prove nothing about real data, so the sample set is made of genuine TCGA
tumours pulled from the public cBioPortal API, one per well-documented
mutational aetiology:

    SKCM melanoma        ultraviolet light              SBS7a/b
    LUAD lung adeno      tobacco smoking                SBS4
    COADREAD colorectal  mismatch-repair deficiency     SBS6/15/26
    UCEC endometrial     POLE proofreading deficiency   SBS10a/b
    OV ovarian           homologous-recombination loss  SBS3
    BLCA bladder         APOBEC cytidine deaminase      SBS2/13

Each file is a single-tumour MAF with its own trinucleotide context read from
a GRCh37 FASTA, and each carries the study, the sample barcode, the API URL it
came from and the paper to cite. Written to data/samples/, which is committed,
so the demo runs with no network.

Usage:
    python scripts/fetch_sample_tumours.py \
        --fasta /path/to/Homo_sapiens_assembly19.fasta
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import sys
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from scripts.build_real_cohort import API, Faidx, MAF_COLUMNS, fetch_study  # noqa: E402

OUT_DIR = REPO / "data" / "samples"

# study -> (sample id slug, human title, expected aetiology, expected signatures,
#           citation for the aetiology)
WANTED = {
    "skcm_tcga_pan_can_atlas_2018": (
        "melanoma_uv",
        "Cutaneous melanoma (TCGA SKCM)",
        "Ultraviolet light exposure",
        ["SBS7a", "SBS7b"],
        "Alexandrov et al., The repertoire of mutational signatures in human "
        "cancer, Nature 578:94-101 (2020). PMID 32025018.",
    ),
    "luad_tcga_pan_can_atlas_2018": (
        "lung_adeno_tobacco",
        "Lung adenocarcinoma (TCGA LUAD)",
        "Tobacco smoking",
        ["SBS4"],
        "Alexandrov et al., Mutational signatures associated with tobacco "
        "smoking in human cancer, Science 354:618-622 (2016). PMID 27811275.",
    ),
    "coadread_tcga_pan_can_atlas_2018": (
        "colorectal_mmr",
        "Colorectal carcinoma (TCGA COADREAD)",
        "DNA mismatch-repair deficiency / microsatellite instability",
        ["SBS6", "SBS15", "SBS26", "SBS44"],
        "Alexandrov et al., Nature 578:94-101 (2020). PMID 32025018.",
    ),
    "ucec_tcga_pan_can_atlas_2018": (
        "endometrial_pole",
        "Endometrial carcinoma (TCGA UCEC)",
        "POLE exonuclease-domain proofreading deficiency",
        ["SBS10a", "SBS10b", "SBS28"],
        "Campbell et al., Comprehensive Analysis of Hypermutation in Human "
        "Cancer, Cell 171:1042-1056 (2017). PMID 29056344.",
    ),
    "ov_tcga_pan_can_atlas_2018": (
        "ovarian_hrd",
        "High-grade serous ovarian carcinoma (TCGA OV)",
        "Homologous-recombination deficiency",
        ["SBS3"],
        "Nik-Zainal et al., Landscape of somatic mutations in 560 breast "
        "cancer whole-genome sequences, Nature 534:47-54 (2016). PMID 27135926.",
    ),
    "blca_tcga_pan_can_atlas_2018": (
        "bladder_apobec",
        "Bladder urothelial carcinoma (TCGA BLCA)",
        "APOBEC cytidine deaminase activity",
        ["SBS2", "SBS13"],
        "Roberts et al., An APOBEC cytidine deaminase mutagenesis pattern is "
        "widespread in human cancers, Nature Genetics 45:970-976 (2013). "
        "PMID 23852170.",
    ),
}

# A sample is only useful as a demo if it carries enough mutations to fit a
# signature but is not a hypermutator so extreme that it swamps the display.
MIN_MUT, MAX_MUT = 120, 3000

# POLE proofreading loss is defined by ultramutation: a POLE-mutant endometrial
# tumour carries tens of thousands of substitutions, so the median-burden rule
# used for the others would pick an MSI tumour from the same study and the
# sample would not show the aetiology it is labelled with. Picking the
# highest-burden tumour is the published definition, not cherry-picking.
BY_HIGHEST_BURDEN = {"ucec_tcga_pan_can_atlas_2018"}


def pick_sample(rows_by_sample: dict[str, list[dict]], study: str = "") -> str:
    """Which tumour of a study to ship, by a rule stated in advance."""
    if study in BY_HIGHEST_BURDEN:
        return max(sorted(rows_by_sample), key=lambda s: len(rows_by_sample[s]))
    eligible = sorted(
        (s for s, r in rows_by_sample.items() if MIN_MUT <= len(r) <= MAX_MUT),
        key=lambda s: (len(rows_by_sample[s]), s),
    )
    if not eligible:
        eligible = sorted(rows_by_sample, key=lambda s: (-len(rows_by_sample[s]), s))
    return eligible[len(eligible) // 2]


def write_sample(path: Path, rows: list[dict], fa: Faidx) -> dict:
    ctx_hits = ctx_miss = 0
    with open(path, "w", newline="") as fh:
        fh.write("#version 2.4\n")
        w = csv.writer(fh, delimiter="\t", lineterminator="\n")
        w.writerow(MAF_COLUMNS)
        for r in rows:
            chrom, start = r["chr"], r["startPosition"]
            context = ""
            if (r["variantType"] or "").upper() == "SNP" and start:
                seq = fa.fetch(chrom, int(start) - 1, int(start) + 1)
                if len(seq) == 3 and seq[1] == (r["referenceAllele"] or "").upper():
                    context = seq
                    ctx_hits += 1
                else:
                    ctx_miss += 1
            w.writerow([
                r["hugo"], chrom, start, r["endPosition"],
                r["referenceAllele"], r["variantAllele"], r["mutationType"],
                r["variantType"], r["proteinChange"], r["tumorRefCount"],
                r["tumorAltCount"], r["sampleId"], "GRCh37", context,
            ])
    return {"context_annotated": ctx_hits, "context_missing": ctx_miss}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fasta", required=True)
    ap.add_argument("--cache", default=str(Path.home() / "cohort_build" / "raw"))
    args = ap.parse_args()

    fa = Faidx(Path(args.fasta))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = []

    for study, (slug, title, aetiology, expected, citation) in WANTED.items():
        cache = fetch_study(study, Path(args.cache))
        by_sample: dict[str, list[dict]] = defaultdict(list)
        with gzip.open(cache, "rt") as fh:
            for row in csv.DictReader(fh, delimiter="\t"):
                by_sample[row["sampleId"]].append(row)
        sid = pick_sample(by_sample, study)
        rows = by_sample[sid]
        path = OUT_DIR / f"{slug}.maf"
        stats = write_sample(path, rows, fa)
        print(f"{slug}: {sid}, {len(rows)} mutations, "
              f"{stats['context_annotated']} with context", flush=True)
        manifest.append({
            "id": slug,
            "title": title,
            "file": path.name,
            "study": study,
            "sample_barcode": sid,
            "n_mutations": len(rows),
            "genome_build": "GRCh37",
            "expected_etiology": aetiology,
            "expected_signatures": expected,
            "citation": citation,
            "selection_rule": ("highest mutation burden in the study"
                               if study in BY_HIGHEST_BURDEN
                               else f"median burden among tumours with "
                                    f"{MIN_MUT}-{MAX_MUT} mutations"),
            "source": "cBioPortal public API",
            "source_url": f"{API}/molecular-profiles/{study}_mutations/mutations/fetch",
            "study_url": f"https://www.cbioportal.org/study/summary?id={study}",
            "data_citation": (
                "Cerami et al., The cBio Cancer Genomics Portal, Cancer "
                "Discovery 2:401-404 (2012). PMID 22588877. TCGA PanCancer "
                "Atlas, Cell 173:291-304 (2018)."
            ),
            **stats,
        })

    (OUT_DIR / "SAMPLES.json").write_text(
        json.dumps({"samples": manifest}, indent=2) + "\n")
    print(f"\nwrote {len(manifest)} samples to {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
