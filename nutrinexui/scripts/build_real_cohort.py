#!/usr/bin/env python3
"""Build the real TCGA PanCancer Atlas cohort used for gate 2.

Pulls somatic mutation calls for eight TCGA PanCancer Atlas studies straight
from the public cBioPortal API, annotates every SNV with its GRCh37
trinucleotide context (cBioPortal does not serve the context column, so we read
it out of the reference FASTA), and writes

    data/cohorts/tcga_pancan.maf.gz   one multi-sample MAF
    data/cohorts/labels.tsv           sample_id -> cancer type
    data/cohorts/PROVENANCE.md        exactly where every row came from

The eight studies were chosen so the benchmark contains genuinely confusable
pairs rather than eight unrelated diseases:

    BRCA / OV          both carry HRD (SBS3) and TP53 loss
    LUAD / LUSC        both dominated by tobacco signature SBS4
    COADREAD / UCEC    both contain MSI-H and POLE-ultramutated tumours
    SKCM               UV signature SBS7
    BLCA               APOBEC signatures SBS2/SBS13, which also appear in BRCA

Re-running this script needs network access to www.cbioportal.org and a GRCh37
FASTA.  The outputs are committed, so the evaluation itself runs offline.

Usage:
    python scripts/build_real_cohort.py --fasta /path/to/Homo_sapiens_assembly19.fasta
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import os
import random
import sys
import time
import urllib.request
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from app.config import SEED  # noqa: E402

API = "https://www.cbioportal.org/api"
OUT_DIR = REPO / "data" / "cohorts"

# study id -> label used by the classifier
STUDIES = {
    "brca_tcga_pan_can_atlas_2018": "BRCA_breast",
    "ov_tcga_pan_can_atlas_2018": "OV_ovarian",
    "luad_tcga_pan_can_atlas_2018": "LUAD_lung_adeno",
    "lusc_tcga_pan_can_atlas_2018": "LUSC_lung_squamous",
    "coadread_tcga_pan_can_atlas_2018": "COADREAD_colorectal",
    "ucec_tcga_pan_can_atlas_2018": "UCEC_endometrial",
    "skcm_tcga_pan_can_atlas_2018": "SKCM_melanoma",
    "blca_tcga_pan_can_atlas_2018": "BLCA_bladder",
}

MAF_COLUMNS = [
    "Hugo_Symbol", "Chromosome", "Start_Position", "End_Position",
    "Reference_Allele", "Tumor_Seq_Allele2", "Variant_Classification",
    "Variant_Type", "HGVSp_Short", "t_ref_count", "t_alt_count",
    "Tumor_Sample_Barcode", "NCBI_Build", "CONTEXT",
]

BATCH = 60
MIN_MUTATIONS = 10          # samples below this carry no usable signature signal


# --------------------------------------------------------------- cBioPortal

def _request(path: str, body: dict | None = None, tries: int = 4):
    url = API + path
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=300) as fh:
                return json.loads(fh.read().decode())
        except Exception as exc:  # noqa: BLE001 - public API, expect flakiness
            if attempt == tries - 1:
                raise
            print(f"    retry {attempt + 1} after {exc}", flush=True)
            time.sleep(5 * (attempt + 1))


def fetch_study(study: str, cache_dir: Path) -> Path:
    """Download one study's mutations into a gzipped TSV cache file."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    out = cache_dir / f"{study}.tsv.gz"
    if out.exists() and out.stat().st_size > 1000:
        print(f"{study}: cached", flush=True)
        return out
    samples = _request(f"/sample-lists/{study}_sequenced/sample-ids")
    print(f"{study}: {len(samples)} sequenced samples", flush=True)
    profile = f"{study}_mutations"
    tmp = out.with_suffix(".part")
    n = 0
    with gzip.open(tmp, "wt") as fh:
        fh.write("\t".join([
            "sampleId", "hugo", "chr", "startPosition", "endPosition",
            "referenceAllele", "variantAllele", "mutationType", "variantType",
            "proteinChange", "tumorRefCount", "tumorAltCount", "ncbiBuild"]) + "\n")
        for i in range(0, len(samples), BATCH):
            chunk = samples[i:i + BATCH]
            rows = _request(
                f"/molecular-profiles/{profile}/mutations/fetch?projection=DETAILED",
                {"sampleIds": chunk})
            for r in rows:
                gene = (r.get("gene") or {}).get("hugoGeneSymbol") or ""
                vals = [r.get("sampleId", ""), gene, r.get("chr", ""),
                        r.get("startPosition", ""), r.get("endPosition", ""),
                        r.get("referenceAllele", ""), r.get("variantAllele", ""),
                        r.get("mutationType", ""), r.get("variantType", ""),
                        r.get("proteinChange", ""), r.get("tumorRefCount", ""),
                        r.get("tumorAltCount", ""), r.get("ncbiBuild", "")]
                fh.write("\t".join("" if v is None else str(v) for v in vals) + "\n")
            n += len(rows)
    tmp.replace(out)
    print(f"{study}: {n} mutations cached", flush=True)
    return out


# ------------------------------------------------------------------ faidx

class Faidx:
    """Minimal random-access reader for a .fai-indexed FASTA."""

    def __init__(self, fasta: Path):
        self.path = Path(fasta)
        fai = Path(str(fasta) + ".fai")
        if not fai.exists():
            raise SystemExit(f"missing FASTA index: {fai}")
        self.index: dict[str, tuple[int, int, int, int]] = {}
        with open(fai) as fh:
            for line in fh:
                name, length, offset, line_bases, line_width = line.split("\t")[:5]
                self.index[name] = (int(length), int(offset), int(line_bases),
                                    int(line_width))
        self._fh = open(self.path, "rb")

    def fetch(self, chrom: str, start: int, end: int) -> str:
        """1-based inclusive slice. Returns '' when out of range."""
        key = chrom if chrom in self.index else chrom.replace("chr", "")
        if key not in self.index:
            return ""
        length, offset, line_bases, line_width = self.index[key]
        if start < 1 or end > length or end < start:
            return ""
        want = end - start + 1
        byte = offset + (start - 1) // line_bases * line_width + (start - 1) % line_bases
        # read generously, then strip newlines
        self._fh.seek(byte)
        raw = self._fh.read(want + want // line_bases + 2)
        seq = raw.replace(b"\n", b"").replace(b"\r", b"")[:want]
        return seq.decode("ascii", "replace").upper()


# ------------------------------------------------------------------ build

def build(fasta: Path, cache_dir: Path, per_class: int, seed: int) -> None:
    fa = Faidx(fasta)
    rng = random.Random(seed)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    labels: list[tuple[str, str]] = []
    counts: dict[str, int] = {}
    mut_counts: dict[str, int] = {}
    ctx_hits = ctx_miss = 0

    maf_path = OUT_DIR / "tcga_pancan.maf.gz"
    tmp = maf_path.with_suffix(".part")
    with gzip.open(tmp, "wt", newline="") as out_fh:
        out_fh.write("#version 2.4\n")
        writer = csv.writer(out_fh, delimiter="\t", lineterminator="\n")
        writer.writerow(MAF_COLUMNS)

        for study, label in STUDIES.items():
            cache = fetch_study(study, cache_dir)
            by_sample: dict[str, list[list[str]]] = defaultdict(list)
            with gzip.open(cache, "rt") as fh:
                for row in csv.DictReader(fh, delimiter="\t"):
                    by_sample[row["sampleId"]].append(row)

            eligible = sorted(s for s, rows in by_sample.items()
                              if len(rows) >= MIN_MUTATIONS)
            chosen = sorted(rng.sample(eligible, min(per_class, len(eligible))))
            counts[label] = len(chosen)
            print(f"{label}: {len(chosen)} of {len(eligible)} eligible samples",
                  flush=True)

            for sid in chosen:
                rows = by_sample[sid]
                mut_counts[sid] = len(rows)
                labels.append((sid, label))
                for r in rows:
                    chrom = r["chr"]
                    ref = (r["referenceAllele"] or "").upper()
                    alt = (r["variantAllele"] or "").upper()
                    try:
                        pos = int(r["startPosition"])
                    except ValueError:
                        continue
                    context = ""
                    if len(ref) == 1 and len(alt) == 1 and ref in "ACGT" and alt in "ACGT":
                        context = fa.fetch(chrom, pos - 1, pos + 1)
                        if len(context) == 3 and context[1] == ref:
                            ctx_hits += 1
                        else:
                            # reference mismatch: drop the context rather than
                            # feed a wrong trinucleotide into the fit
                            context = ""
                            ctx_miss += 1
                    writer.writerow([
                        r["hugo"], chrom, pos, r["endPosition"], ref, alt,
                        r["mutationType"], r["variantType"], r["proteinChange"],
                        r["tumorRefCount"], r["tumorAltCount"], sid,
                        r["ncbiBuild"] or "GRCh37", context,
                    ])
    tmp.replace(maf_path)

    with open(OUT_DIR / "labels.tsv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, delimiter="\t", lineterminator="\n")
        w.writerow(["sample_id", "label"])
        for sid, label in sorted(labels):
            w.writerow([sid, label])

    total_muts = sum(mut_counts.values())
    median = sorted(mut_counts.values())[len(mut_counts) // 2] if mut_counts else 0
    with open(OUT_DIR / "PROVENANCE.md", "w", encoding="utf-8") as fh:
        fh.write(
            "# Real cohort provenance\n\n"
            "Somatic mutation calls downloaded from the public cBioPortal API\n"
            "(`https://www.cbioportal.org/api`), TCGA PanCancer Atlas studies,\n"
            "GRCh37. Rebuild with `python scripts/build_real_cohort.py`.\n\n"
            f"- samples: {len(labels)} ({per_class} sampled per cancer type, seed={seed})\n"
            f"- mutations: {total_muts} (median {median} per sample)\n"
            f"- trinucleotide context read from the GRCh37 reference FASTA: "
            f"{ctx_hits} SNVs annotated, {ctx_miss} dropped on reference mismatch\n\n"
            "| study | label | samples |\n|---|---|---|\n")
        for study, label in STUDIES.items():
            fh.write(f"| {study} | {label} | {counts.get(label, 0)} |\n")

    print(f"\nwrote {maf_path} ({maf_path.stat().st_size} bytes)")
    print(f"samples={len(labels)} mutations={total_muts} "
          f"context_ok={ctx_hits} context_dropped={ctx_miss}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fasta", required=True,
                    help="GRCh37 FASTA with a .fai index (chromosomes named 1,2,...)")
    ap.add_argument("--cache", default=str(REPO.parent / "cohort_build" / "raw"),
                    help="where the per-study cBioPortal downloads are cached")
    ap.add_argument("--per-class", type=int, default=200)
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args()
    build(Path(args.fasta), Path(args.cache), args.per_class, args.seed)


if __name__ == "__main__":
    main()
