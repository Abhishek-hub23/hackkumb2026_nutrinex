#!/usr/bin/env python3
"""Extract gene spans from a GENCODE GTF into a small committed table.

Synthetic tumours are only convincing if a mutation labelled BRCA2 actually
sits inside BRCA2 on the genome, with the real reference base around it. That
needs gene coordinates, and a GENCODE GTF is 150 MB. This reduces it to one
row per gene.

    python scripts/build_gene_coordinates.py \
        --gtf gencode.v19.gtf --build GRCh37
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from app.ingest.parse import _norm_chrom  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gtf", required=True)
    ap.add_argument("--build", default="GRCh37")
    ap.add_argument("--out", default=None)
    ap.add_argument("--feature", default="gene")
    args = ap.parse_args()

    out = Path(args.out or REPO / "data" / "reference" /
               f"gene_coordinates_{args.build}.tsv")
    genes: dict[str, tuple[str, int, int]] = {}
    with open(args.gtf, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if line.startswith("#"):
                continue
            f = line.rstrip("\n").split("\t")
            if len(f) < 9 or f[2] != args.feature:
                continue
            attrs = f[8]
            name = None
            for key in ('gene_name "', 'gene_id "'):
                i = attrs.find(key)
                if i >= 0:
                    j = attrs.find('"', i + len(key))
                    name = attrs[i + len(key):j]
                    break
            if not name:
                continue
            chrom = _norm_chrom(f[0])
            try:
                start, end = int(f[3]), int(f[4])
            except ValueError:
                continue
            prev = genes.get(name)
            if prev is None or (end - start) > (prev[2] - prev[1]):
                genes[name] = (chrom, start, end)

    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, delimiter="\t", lineterminator="\n")
        w.writerow(["gene", "chromosome", "start", "end", "build"])
        for name in sorted(genes):
            chrom, start, end = genes[name]
            w.writerow([name, chrom, start, end, args.build])
    print(f"wrote {out} ({out.stat().st_size} bytes, {len(genes)} genes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
