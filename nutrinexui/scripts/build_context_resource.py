#!/usr/bin/env python3
"""Build the bundled trinucleotide-context resource for one genome build.

Takes a reference FASTA and a set of intervals, and writes a two-bit packed
store of just those intervals. The point is to make a MAF with no CONTEXT
column analysable at full 96-channel resolution without shipping or
downloading a three-gigabyte genome.

Intervals come from a Picard .interval_list or a BED file. The exome capture
targets are the sensible choice: somatic calls in a MAF come from exome or
targeted panel sequencing, so that is where the positions are.

    python scripts/build_context_resource.py \
        --fasta  Homo_sapiens_assembly19.fasta \
        --intervals whole_exome_illumina_coding_v1...targets.interval_list \
        --build GRCh37 --pad 2

Nothing here is specific to a cancer type, a gene list or a test file: it is
sequence extraction over whatever intervals it is handed.
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from app.ingest.context import MAGIC, encode_bases  # noqa: E402
from app.ingest.parse import _norm_chrom  # noqa: E402


class Faidx:
    def __init__(self, fasta: Path):
        fai = Path(str(fasta) + ".fai")
        if not fai.exists():
            raise SystemExit(f"missing FASTA index: {fai}")
        self.index = {}
        with open(fai) as fh:
            for line in fh:
                p = line.split("\t")
                self.index[p[0]] = (int(p[1]), int(p[2]), int(p[3]), int(p[4]))
        self._fh = open(fasta, "rb")

    def names(self):
        return self.index.keys()

    def fetch(self, chrom: str, start: int, end: int) -> str:
        if chrom not in self.index:
            return ""
        length, offset, line_bases, line_width = self.index[chrom]
        start = max(1, start)
        end = min(length, end)
        if end < start:
            return ""
        want = end - start + 1
        byte = offset + (start - 1) // line_bases * line_width + (start - 1) % line_bases
        self._fh.seek(byte)
        raw = self._fh.read(want + want // line_bases + 2)
        return raw.replace(b"\n", b"").replace(b"\r", b"")[:want].decode(
            "ascii", "replace").upper()


def read_intervals(path: Path, pad: int) -> dict[str, list[tuple[int, int]]]:
    """Read a .interval_list or .bed into merged, padded 1-based intervals."""
    raw: dict[str, list[tuple[int, int]]] = {}
    is_bed = path.suffix.lower() == ".bed"
    with open(path) as fh:
        for line in fh:
            if line.startswith("@") or line.startswith("#") or not line.strip():
                continue
            f = line.rstrip("\n").split("\t")
            if len(f) < 3:
                continue
            chrom = f[0]
            try:
                start = int(f[1]) + (1 if is_bed else 0)
                end = int(f[2])
            except ValueError:
                continue
            raw.setdefault(chrom, []).append((max(1, start - pad), end + pad))

    merged: dict[str, list[tuple[int, int]]] = {}
    for chrom, spans in raw.items():
        spans.sort()
        out: list[tuple[int, int]] = []
        for s, e in spans:
            if out and s <= out[-1][1] + 1:
                out[-1] = (out[-1][0], max(out[-1][1], e))
            else:
                out.append((s, e))
        merged[chrom] = out
    return merged


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fasta", required=True)
    ap.add_argument("--intervals", required=True)
    ap.add_argument("--build", required=True, help="e.g. GRCh37")
    ap.add_argument("--pad", type=int, default=2,
                    help="bases added each side, so edge positions still have flanks")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    fa = Faidx(Path(args.fasta))
    intervals = read_intervals(Path(args.intervals), args.pad)
    out_path = Path(args.out or (REPO / "data" / "reference" /
                                 f"context_{args.build}.ctx"))
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # The FASTA may name chromosomes "1" or "chr1"; the interval list likewise.
    # Normalise both to the same spelling the parser uses, and remember which
    # spelling the FASTA wants so sequence can still be fetched.
    fasta_names = {_norm_chrom(n): n for n in fa.names()}

    packed_parts: list[bytes] = []
    base_cursor = 0
    chrom_entries: list[tuple[str, list[tuple[int, int, int]]]] = []
    n_bases = 0
    n_skipped = 0

    for chrom in sorted(intervals, key=lambda c: (len(c), c)):
        key = _norm_chrom(chrom)
        fasta_name = fasta_names.get(key)
        if fasta_name is None:
            n_skipped += len(intervals[chrom])
            continue
        blocks: list[tuple[int, int, int]] = []
        for start, end in intervals[chrom]:
            seq = fa.fetch(fasta_name, start, end)
            if not seq:
                continue
            # Each block is packed on its own, so it ends on a byte boundary
            # and the next one starts on the next byte. The base cursor has to
            # round up the same way, or every block after the first lands at
            # the wrong offset.
            packed_parts.append(encode_bases(seq))
            blocks.append((start, len(seq), base_cursor))
            base_cursor += ((len(seq) + 3) // 4) * 4
            n_bases += len(seq)
        if blocks:
            chrom_entries.append((key, blocks))
        print(f"  {key}: {len(blocks)} blocks, {n_bases} bases so far", flush=True)

    packed = b"".join(packed_parts)
    with open(out_path, "wb") as fh:
        fh.write(MAGIC)
        name = args.build.encode()
        fh.write(struct.pack("<H", len(name)))
        fh.write(name)
        fh.write(struct.pack("<I", len(chrom_entries)))
        for chrom, blocks in chrom_entries:
            cb = chrom.encode()
            fh.write(struct.pack("<H", len(cb)))
            fh.write(cb)
            fh.write(struct.pack("<I", len(blocks)))
            for start, length, base in blocks:
                fh.write(struct.pack("<IIQ", start, length, base))
        fh.write(struct.pack("<Q", len(packed)))
        fh.write(packed)

    print(f"\nwrote {out_path} ({out_path.stat().st_size} bytes)")
    print(f"  build {args.build}, {len(chrom_entries)} chromosomes, "
          f"{n_bases} bases, {n_skipped} intervals skipped (contig not in FASTA)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
