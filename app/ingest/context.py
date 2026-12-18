"""Trinucleotide context lookup from a bundled reference-sequence resource.

The problem this solves is the one that actually breaks real uploads. A MAF
that carries no CONTEXT column cannot be turned into a 96-channel SBS profile,
so the engine falls back to 6 channels, and at 6 channels the COSMIC fit is
close to meaningless: a ten-mutation colorectal file came back 78% "haloalkane
exposure". Most MAF exports in the wild have no context column.

Deriving the context needs the reference genome, and a genome FASTA is three
gigabytes, which cannot be committed and must not be downloaded on stage. So
the build step extracts only the sequence that somatic calls can land in —
the exome capture targets, padded — and packs it two bits per base. That is
about nine megabytes per genome build, small enough to commit, and it covers
any exome-derived MAF, which is what TCGA, the GDC and a judge's file all are.

Two builds are bundled (GRCh37 and GRCh38) and the right one is chosen by
asking which explains the file's own reference alleles better, rather than
trusting a column that is often absent or wrong.

A full genome FASTA still takes priority when NUTRINEX_GENOME_FASTA points at
one, which covers intronic and intergenic calls that the exome resource misses.
"""
from __future__ import annotations

import os
import struct
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path

MAGIC = b"NXCTX1\x00\x00"
_CODE = {"A": 0, "C": 1, "G": 2, "T": 3}
_DECODE = "ACGT"


def encode_bases(seq: str) -> bytes:
    """Pack a base string two bits per base. Anything not ACGT becomes A."""
    out = bytearray((len(seq) + 3) // 4)
    for i, ch in enumerate(seq):
        code = _CODE.get(ch, 0)
        out[i >> 2] |= code << (6 - 2 * (i & 3))
    return bytes(out)


def decode_bases(packed: bytes, offset: int, length: int) -> str:
    """Unpack `length` bases starting at base index `offset`."""
    chars = []
    for i in range(offset, offset + length):
        byte = packed[i >> 2]
        chars.append(_DECODE[(byte >> (6 - 2 * (i & 3))) & 0b11])
    return "".join(chars)


@dataclass(frozen=True)
class _Block:
    start: int          # 1-based inclusive genomic start
    length: int
    bit_base: int       # base index of this block inside the packed stream


class ContextResource:
    """Random access to reference bases over a set of packed intervals."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        with open(self.path, "rb") as fh:
            raw = fh.read()
        if raw[:8] != MAGIC:
            raise ValueError(f"{self.path} is not a NutriNex context resource")
        pos = 8
        (name_len,) = struct.unpack_from("<H", raw, pos)
        pos += 2
        self.build = raw[pos:pos + name_len].decode()
        pos += name_len
        (n_chrom,) = struct.unpack_from("<I", raw, pos)
        pos += 4

        self._starts: dict[str, list[int]] = {}
        self._blocks: dict[str, list[_Block]] = {}
        for _ in range(n_chrom):
            (clen,) = struct.unpack_from("<H", raw, pos)
            pos += 2
            chrom = raw[pos:pos + clen].decode()
            pos += clen
            (n_block,) = struct.unpack_from("<I", raw, pos)
            pos += 4
            starts: list[int] = []
            blocks: list[_Block] = []
            for _ in range(n_block):
                start, length, base = struct.unpack_from("<IIQ", raw, pos)
                pos += 16
                starts.append(start)
                blocks.append(_Block(start, length, base))
            self._starts[chrom] = starts
            self._blocks[chrom] = blocks
        (packed_len,) = struct.unpack_from("<Q", raw, pos)
        pos += 8
        self._packed = raw[pos:pos + packed_len]
        self.n_bases = sum(b.length for bs in self._blocks.values() for b in bs)
        self._cumulative = None

    def base(self, chrom: str, pos: int) -> str | None:
        """Reference base at a 1-based position, or None if not covered."""
        blocks = self._blocks.get(chrom)
        if not blocks:
            return None
        i = bisect_right(self._starts[chrom], pos) - 1
        if i < 0:
            return None
        b = blocks[i]
        if pos >= b.start + b.length:
            return None
        return decode_bases(self._packed, b.bit_base + (pos - b.start), 1)

    def random_position(self, rng) -> tuple[str, int]:
        """A uniformly random covered position, as (chrom, 1-based pos)."""
        if self._cumulative is None:
            flat: list[tuple[str, _Block]] = []
            total = 0
            bounds: list[int] = []
            for chrom, blocks in self._blocks.items():
                for b in blocks:
                    flat.append((chrom, b))
                    total += b.length
                    bounds.append(total)
            self._cumulative = (flat, bounds, total)
        flat, bounds, total = self._cumulative
        k = rng.randrange(total)
        i = bisect_right(bounds, k)
        chrom, block = flat[i]
        before = bounds[i - 1] if i else 0
        return chrom, block.start + (k - before)

    def covered_positions_in(self, chrom: str, start: int, end: int) -> int:
        """How many bases of [start, end] this resource actually holds."""
        blocks = self._blocks.get(chrom)
        if not blocks:
            return 0
        total = 0
        for b in blocks:
            lo = max(b.start, start)
            hi = min(b.start + b.length - 1, end)
            if hi >= lo:
                total += hi - lo + 1
        return total

    def random_position_in(self, chrom: str, start: int, end: int, rng):
        """A random covered position inside [start, end], or None."""
        blocks = self._blocks.get(chrom)
        if not blocks:
            return None
        # Walk only the blocks that can overlap the range. Scanning every
        # block on the chromosome here made synthetic generation about two
        # hundred times slower than it needed to be.
        i = max(0, bisect_right(self._starts[chrom], start) - 1)
        spans = []
        total = 0
        for b in blocks[i:]:
            if b.start > end:
                break
            lo = max(b.start, start)
            hi = min(b.start + b.length - 1, end)
            if hi >= lo:
                total += hi - lo + 1
                spans.append((lo, total))
        if not total:
            return None
        k = rng.randrange(total)
        before = 0
        for lo, cum in spans:
            if k < cum:
                return chrom, lo + (k - before)
            before = cum
        return None

    def trinucleotide(self, chrom: str, pos: int) -> str | None:
        """The 3-mer centred on a 1-based position, or None if not covered."""
        blocks = self._blocks.get(chrom)
        if not blocks:
            return None
        i = bisect_right(self._starts[chrom], pos) - 1
        if i < 0:
            return None
        b = blocks[i]
        off = pos - b.start
        if off < 1 or off + 1 >= b.length:
            return None
        return decode_bases(self._packed, b.bit_base + off - 1, 3)


class FastaContext:
    """Same interface, backed by a full .fai-indexed genome FASTA."""

    def __init__(self, fasta: str | Path):
        self.path = Path(fasta)
        fai = Path(str(fasta) + ".fai")
        if not fai.exists():
            raise FileNotFoundError(f"missing FASTA index: {fai}")
        self.build = f"fasta:{self.path.name}"
        self.index: dict[str, tuple[int, int, int, int]] = {}
        with open(fai) as fh:
            for line in fh:
                parts = line.split("\t")
                if len(parts) >= 5:
                    self.index[parts[0]] = (int(parts[1]), int(parts[2]),
                                            int(parts[3]), int(parts[4]))
        self._fh = open(self.path, "rb")

    def _fetch(self, chrom: str, start: int, end: int) -> str | None:
        key = chrom
        if key not in self.index:
            for alt in (f"chr{chrom}", chrom.replace("chr", "")):
                if alt in self.index:
                    key = alt
                    break
            else:
                return None
        length, offset, line_bases, line_width = self.index[key]
        if start < 1 or end > length or end < start:
            return None
        want = end - start + 1
        byte = offset + (start - 1) // line_bases * line_width + (start - 1) % line_bases
        self._fh.seek(byte)
        raw = self._fh.read(want + want // line_bases + 2)
        seq = raw.replace(b"\n", b"").replace(b"\r", b"")[:want]
        return seq.decode("ascii", "replace").upper()

    def base(self, chrom: str, pos: int) -> str | None:
        return self._fetch(chrom, pos, pos)

    def trinucleotide(self, chrom: str, pos: int) -> str | None:
        seq = self._fetch(chrom, pos - 1, pos + 1)
        return seq if seq and len(seq) == 3 else None


# --------------------------------------------------------------- registry

_CACHE: dict[str, object] = {}

# A candidate build must explain at least this fraction of the reference
# alleles it covers before it is trusted to supply context.
MIN_BUILD_AGREEMENT = 0.80


def available_resources(directory: Path | None = None) -> dict[str, Path]:
    """Bundled context resources, keyed by build name."""
    from app.config import DATA_DIR
    directory = directory or (DATA_DIR / "reference")
    out: dict[str, Path] = {}
    for path in sorted(directory.glob("context_*.ctx")):
        out[path.stem.replace("context_", "")] = path
    return out


def load_resource(build: str) -> ContextResource | None:
    if build in _CACHE:
        return _CACHE[build]  # type: ignore[return-value]
    paths = available_resources()
    if build not in paths:
        return None
    res = ContextResource(paths[build])
    _CACHE[build] = res
    return res


def load_genome_fasta() -> FastaContext | None:
    """The full-genome override, if the operator configured one."""
    path = os.environ.get("NUTRINEX_GENOME_FASTA")
    if not path:
        return None
    key = f"fasta::{path}"
    if key in _CACHE:
        return _CACHE[key]  # type: ignore[return-value]
    try:
        res = FastaContext(path)
    except (OSError, FileNotFoundError):
        return None
    _CACHE[key] = res
    return res


def probe_sources(samples: list[tuple[str, int, str]]) -> dict[str, dict]:
    """Ask every available source how well it explains these alleles.

    Returns {build: {"checked": n, "agreed": n, "agreement": frac,
    "source": obj}}. Separated from `choose_source` so a caller that has to
    explain a failure can see each candidate's numbers instead of only being
    told that nothing won.
    """
    out: dict[str, dict] = {}
    if not samples:
        return out
    candidates: list[tuple[str, object]] = []
    fasta = load_genome_fasta()
    if fasta is not None:
        candidates.append((fasta.build, fasta))
    for build in available_resources():
        res = load_resource(build)
        if res is not None:
            candidates.append((build, res))
    for name, src in candidates:
        checked = agreed = 0
        for chrom, pos, ref in samples:
            base = src.base(chrom, pos)
            if base is None:
                continue
            checked += 1
            if base == ref:
                agreed += 1
        out[name] = {
            "checked": checked,
            "agreed": agreed,
            "agreement": (agreed / checked) if checked else 0.0,
            "source": src,
        }
    return out


def choose_source(samples: list[tuple[str, int, str]], report: dict | None = None):
    """Pick the context source that best explains this file's own alleles.

    `samples` is a list of (chrom, pos, ref) drawn from the file. Each
    candidate source is asked for the base it holds at those positions, and
    the one that agrees with the reported reference allele most often wins.
    Nothing is assumed about the genome build, and a file whose NCBI_Build
    column is missing, wrong or non-standard is handled the same way.

    Returns (source, build_name, agreement, n_checked) or None when no source
    agrees well enough to be trusted.
    """
    if not samples:
        return None
    report = probe_sources(samples) if report is None else report
    if not report:
        return None

    # Rank by how many positions a source actually explains, not by the
    # fraction alone. A source that covers one position and gets it right
    # would otherwise beat one that covers all of them and gets 90% right,
    # which is exactly backwards: the second is the file's real build.
    best = None
    for name, r in report.items():
        checked, agreed, frac = r["checked"], r["agreed"], r["agreement"]
        if checked == 0 or frac < MIN_BUILD_AGREEMENT:
            continue
        if best is None or (agreed, frac) > (best[4], best[2]):
            best = (r["source"], name, frac, checked, agreed)
    if best is None:
        return None
    return best[:4]


def sample_position_with_context(resource, trinuc: str, rng,
                                 max_tries: int = 40000,
                                 region: tuple[str, int, int] | None = None
                                 ) -> tuple[str, int] | None:
    """Find a real genomic position whose 3-mer is `trinuc`.

    Used when generating synthetic tumours, so that a simulated variant sits at
    a genuine coordinate with the genuine reference base around it. That makes
    a synthetic file behave exactly like a real one all the way through the
    reader, including the path that derives context from the reference when the
    file carries no CONTEXT column.

    Rejection sampling: about one position in sixty-four matches a given 3-mer,
    so this converges quickly and needs no index.
    """
    target = trinuc.upper()
    if len(target) != 3:
        return None
    for _ in range(max_tries):
        if region is None:
            hit = resource.random_position(rng)
        else:
            hit = resource.random_position_in(region[0], region[1], region[2], rng)
            if hit is None:
                return None
        chrom, pos = hit
        if resource.trinucleotide(chrom, pos) == target:
            return chrom, pos
    return None
