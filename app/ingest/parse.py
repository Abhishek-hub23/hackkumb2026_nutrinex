"""MAF and VCF ingestion.

Produces a flat list of Variant records. Deliberately tolerant: real TCGA MAFs,
cBioPortal exports and caller VCFs all differ in which optional columns they
carry, and stage day gives us a file we have never seen.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field

from app.signatures.catalog import BASES, reverse_complement, to_pyrimidine_channel

# ----------------------------------------------------------------- records


@dataclass
class Variant:
    chrom: str
    pos: int
    ref: str
    alt: str
    gene: str | None = None
    vaf: float | None = None
    ref_count: int | None = None
    alt_count: int | None = None
    total_cn: int | None = None
    minor_cn: int | None = None
    sample: str | None = None
    variant_class: str | None = None
    protein_change: str | None = None
    context: str | None = None  # odd-length sequence centred on the variant
    sbs96: str | None = None
    kind: str = "SNV"  # SNV | INS | DEL | MNV

    @property
    def depth(self) -> int | None:
        if self.ref_count is not None and self.alt_count is not None:
            return self.ref_count + self.alt_count
        return None

    def key(self) -> str:
        return f"{self.chrom}:{self.pos}:{self.ref}>{self.alt}"


@dataclass
class VariantSet:
    variants: list[Variant] = field(default_factory=list)
    source_format: str = "unknown"
    sample_ids: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    columns_seen: list[str] = field(default_factory=list)

    def snvs(self) -> list[Variant]:
        return [v for v in self.variants if v.kind == "SNV"]

    def indels(self) -> list[Variant]:
        return [v for v in self.variants if v.kind in ("INS", "DEL")]

    def with_context(self) -> list[Variant]:
        return [v for v in self.variants if v.sbs96 is not None]

    def with_vaf(self) -> list[Variant]:
        return [v for v in self.variants if v.vaf is not None and v.vaf > 0]

    def __len__(self) -> int:
        return len(self.variants)


class IngestError(ValueError):
    """Raised when a file cannot be read as a MAF or VCF at all."""


# ----------------------------------------------------------------- helpers

_NUM = re.compile(r"^-?\d+(\.\d+)?([eE][-+]?\d+)?$")


def _f(value) -> float | None:
    if value is None:
        return None
    s = str(value).strip()
    if s in ("", ".", "NA", "N/A", "-", "null", "None", "nan"):
        return None
    if not _NUM.match(s):
        return None
    return float(s)


def _i(value) -> int | None:
    f = _f(value)
    return None if f is None else int(round(f))


def _norm_chrom(c: str) -> str:
    c = str(c).strip()
    if c.lower().startswith("chr"):
        c = c[3:]
    if c in ("M", "MT", "mt"):
        return "MT"
    return c.upper() if c.lower() in ("x", "y") else c


def _classify(ref: str, alt: str) -> str:
    ref, alt = ref.upper(), alt.upper()
    if ref in ("-", "", ".") or (len(alt) > len(ref) and alt.startswith(ref)):
        return "INS"
    if alt in ("-", "", ".") or (len(ref) > len(alt) and ref.startswith(alt)):
        return "DEL"
    if len(ref) == 1 and len(alt) == 1:
        return "SNV"
    if len(ref) == len(alt):
        return "MNV"
    return "INS" if len(alt) > len(ref) else "DEL"


def _extract_flanks(context: str | None) -> tuple[str, str] | None:
    """Pull the immediate 5' and 3' bases out of an odd-length context string."""
    if not context:
        return None
    ctx = str(context).strip().upper()
    if len(ctx) < 3 or len(ctx) % 2 == 0:
        return None
    mid = len(ctx) // 2
    five, three = ctx[mid - 1], ctx[mid + 1]
    if five not in BASES or three not in BASES:
        return None
    return five, three


def _assign_sbs96(v: Variant) -> None:
    if v.kind != "SNV":
        return
    flanks = _extract_flanks(v.context)
    if flanks is None:
        return
    v.sbs96 = to_pyrimidine_channel(v.ref, v.alt, flanks[0], flanks[1])


# ----------------------------------------------------------------- MAF

# Column aliases, lowercased. First match wins.
_MAF_ALIASES = {
    "chrom": ["chromosome", "chrom", "chr"],
    "start": ["start_position", "start_pos", "pos", "position", "start"],
    "ref": ["reference_allele", "ref", "ref_allele"],
    "alt": ["tumor_seq_allele2", "tumor_seq_allele_2", "alt", "alt_allele",
            "variant_allele", "tumor_seq_allele1"],
    "gene": ["hugo_symbol", "gene", "gene_symbol", "symbol"],
    "sample": ["tumor_sample_barcode", "sample_id", "sample", "tumor_sample_id"],
    "vaf": ["tumor_vaf", "vaf", "i_tumorvaf", "t_vaf", "tumor_f", "allele_frequency", "af"],
    "ref_count": ["t_ref_count", "tumor_ref_count", "ref_count", "t_ref"],
    "alt_count": ["t_alt_count", "tumor_alt_count", "alt_count", "t_alt"],
    "total_cn": ["total_cn", "tcn", "copy_number", "cn", "total_copy_number", "nmaj_nmin_total"],
    "minor_cn": ["minor_cn", "lcn", "minor_copy_number", "nmin"],
    "context": ["context", "ref_context", "trinucleotide", "trinuc", "tri_nucleotide_context",
                "flanking_bps", "sequence_context"],
    "variant_class": ["variant_classification", "consequence", "effect", "variant_class"],
    "protein_change": ["hgvsp_short", "protein_change", "amino_acid_change", "hgvsp"],
}


def _resolve(fieldnames: list[str]) -> dict[str, str]:
    lower = {f.lower().strip(): f for f in fieldnames if f}
    out = {}
    for canon, aliases in _MAF_ALIASES.items():
        for a in aliases:
            if a in lower:
                out[canon] = lower[a]
                break
    return out


def parse_maf(text: str) -> VariantSet:
    # Real TCGA MAFs open with a "#version 2.4" line and can carry blank lines
    # before the header, so drop comments and blanks before looking for it.
    lines = [
        ln for ln in text.splitlines()
        if not ln.startswith("#") and ln.strip()
    ]
    if not lines:
        raise IngestError("MAF file is empty")

    reader = csv.DictReader(io.StringIO("\n".join(lines)), delimiter="\t")
    if not reader.fieldnames:
        raise IngestError("MAF file has no header row")

    cols = _resolve(reader.fieldnames)
    vs = VariantSet(source_format="MAF", columns_seen=list(reader.fieldnames))

    for key in ("chrom", "start", "ref", "alt"):
        if key not in cols:
            raise IngestError(
                f"MAF is missing a required column for '{key}'. "
                f"Expected one of {_MAF_ALIASES[key]}; saw {reader.fieldnames[:12]}"
            )

    samples: set[str] = set()
    for row in reader:
        ref = (row.get(cols["ref"]) or "").strip()
        alt = (row.get(cols["alt"]) or "").strip()
        # Some MAFs leave Tumor_Seq_Allele2 equal to the reference and carry the
        # variant in Tumor_Seq_Allele1 instead.
        if alt == ref and "tumor_seq_allele1" in {c.lower() for c in reader.fieldnames}:
            for f in reader.fieldnames:
                if f.lower() == "tumor_seq_allele1":
                    cand = (row.get(f) or "").strip()
                    if cand and cand != ref:
                        alt = cand
                    break
        pos = _i(row.get(cols["start"]))
        if pos is None or not ref or not alt:
            continue

        v = Variant(
            chrom=_norm_chrom(row.get(cols["chrom"], "")),
            pos=pos,
            ref=ref.upper(),
            alt=alt.upper(),
            gene=(row.get(cols["gene"]) or "").strip() or None if "gene" in cols else None,
            sample=(row.get(cols["sample"]) or "").strip() or None if "sample" in cols else None,
            ref_count=_i(row.get(cols["ref_count"])) if "ref_count" in cols else None,
            alt_count=_i(row.get(cols["alt_count"])) if "alt_count" in cols else None,
            total_cn=_i(row.get(cols["total_cn"])) if "total_cn" in cols else None,
            minor_cn=_i(row.get(cols["minor_cn"])) if "minor_cn" in cols else None,
            context=(row.get(cols["context"]) or "").strip() or None if "context" in cols else None,
            variant_class=(row.get(cols["variant_class"]) or "").strip() or None
            if "variant_class" in cols else None,
            protein_change=(row.get(cols["protein_change"]) or "").strip() or None
            if "protein_change" in cols else None,
        )
        v.kind = _classify(v.ref, v.alt)

        vaf = _f(row.get(cols["vaf"])) if "vaf" in cols else None
        if vaf is not None and vaf > 1.0:
            vaf = vaf / 100.0  # some exports store a percentage
        if vaf is None and v.ref_count is not None and v.alt_count is not None:
            d = v.ref_count + v.alt_count
            vaf = (v.alt_count / d) if d > 0 else None
        v.vaf = vaf

        _assign_sbs96(v)
        if v.sample:
            samples.add(v.sample)
        vs.variants.append(v)

    vs.sample_ids = sorted(samples)
    _add_ingest_warnings(vs, had_context_column="context" in cols)
    return vs


# ----------------------------------------------------------------- VCF

_INFO_CONTEXT_KEYS = ("CONTEXT", "TRINUC", "TRINUCLEOTIDE", "REF_CONTEXT", "SBS96", "FLANK")
_INFO_VAF_KEYS = ("AF", "VAF", "TUMOR_AF", "FA", "TAF")
_INFO_GENE_KEYS = ("GENE", "SYMBOL", "HUGO", "ANN_GENE")
_INFO_CN_KEYS = ("TCN", "TOTAL_CN", "CN", "CNT")


def _parse_info(raw: str) -> dict[str, str]:
    out = {}
    for item in raw.split(";"):
        if not item:
            continue
        if "=" in item:
            k, _, val = item.partition("=")
            out[k.strip().upper()] = val.strip()
        else:
            out[item.strip().upper()] = "True"
    return out


def _first(info: dict[str, str], keys) -> str | None:
    for k in keys:
        if k in info and info[k] not in ("", "."):
            return info[k]
    return None


def parse_vcf(text: str) -> VariantSet:
    vs = VariantSet(source_format="VCF")
    sample_names: list[str] = []
    had_context = False
    saw_data = False

    for line in text.splitlines():
        if line.startswith("##"):
            continue
        if line.startswith("#CHROM"):
            parts = line.split("\t")
            vs.columns_seen = parts
            if len(parts) > 9:
                sample_names = parts[9:]
            continue
        if not line.strip():
            continue
        parts = line.rstrip("\n").split("\t")
        if len(parts) < 5:
            continue
        saw_data = True
        chrom, pos_s, _id, ref, alt_field = parts[0], parts[1], parts[2], parts[3], parts[4]
        pos = _i(pos_s)
        if pos is None:
            continue
        info = _parse_info(parts[7]) if len(parts) > 7 else {}

        fmt_keys = parts[8].split(":") if len(parts) > 8 else []
        sample_fields = parts[9].split(":") if len(parts) > 9 else []
        fmt = dict(zip(fmt_keys, sample_fields))

        for alt in alt_field.split(","):
            alt = alt.strip()
            if not alt or alt == ".":
                continue
            v = Variant(
                chrom=_norm_chrom(chrom),
                pos=pos,
                ref=ref.upper(),
                alt=alt.upper(),
                gene=_first(info, _INFO_GENE_KEYS),
                sample=sample_names[0] if sample_names else None,
                context=_first(info, _INFO_CONTEXT_KEYS),
                total_cn=_i(_first(info, _INFO_CN_KEYS)),
            )
            if v.context:
                had_context = True
            v.kind = _classify(v.ref, v.alt)

            # Allele depths: AD=ref,alt is the common convention.
            ad = fmt.get("AD")
            if ad and "," in ad:
                bits = [_i(x) for x in ad.split(",")]
                if len(bits) >= 2 and bits[0] is not None and bits[1] is not None:
                    v.ref_count, v.alt_count = bits[0], bits[1]
            if v.alt_count is None:
                v.ref_count = _i(fmt.get("RD")) or v.ref_count
                v.alt_count = _i(fmt.get("AO")) or _i(fmt.get("ALT_COUNT")) or v.alt_count

            vaf = _f(fmt.get("AF") or fmt.get("VAF") or fmt.get("FREQ", "").rstrip("%"))
            if vaf is None:
                vaf = _f(_first(info, _INFO_VAF_KEYS))
            if vaf is not None and vaf > 1.0:
                vaf = vaf / 100.0
            if vaf is None and v.ref_count is not None and v.alt_count is not None:
                d = v.ref_count + v.alt_count
                vaf = (v.alt_count / d) if d > 0 else None
            v.vaf = vaf

            _assign_sbs96(v)
            vs.variants.append(v)

    if not saw_data and not vs.variants:
        raise IngestError("VCF file contains no variant records")

    vs.sample_ids = sample_names
    _add_ingest_warnings(vs, had_context_column=had_context)
    return vs


# ----------------------------------------------------------------- dispatch


def _add_ingest_warnings(vs: VariantSet, had_context_column: bool) -> None:
    n_snv = len(vs.snvs())
    n_ctx = len(vs.with_context())
    if n_snv and n_ctx == 0:
        vs.warnings.append(
            "No trinucleotide context found for any SNV. Falling back to a "
            "6-channel substitution profile, which lowers signature resolution. "
            "Add a CONTEXT / ref_context column (or set NUTRINEX_GENOME_FASTA) "
            "for full 96-channel decomposition."
        )
    elif n_snv and n_ctx < n_snv:
        vs.warnings.append(
            f"{n_snv - n_ctx} of {n_snv} SNVs had no usable trinucleotide context "
            "and were excluded from the SBS-96 profile."
        )
    if not vs.with_vaf():
        vs.warnings.append(
            "No VAF or allele-count columns found. Clonal reconstruction needs "
            "VAF (or t_ref_count / t_alt_count) and will be skipped."
        )
    if not had_context_column and n_ctx:
        vs.warnings.append("Trinucleotide context was recovered from flanking-base fields.")


def sniff_format(text: str, filename: str | None = None) -> str:
    head = text.lstrip()
    if head.startswith("##fileformat=VCF") or head.startswith("##fileformat=vcf"):
        return "VCF"
    if filename:
        low = filename.lower()
        if low.endswith(".vcf") or low.endswith(".vcf.gz"):
            return "VCF"
        if low.endswith(".maf") or low.endswith(".maf.gz") or low.endswith(".txt"):
            return "MAF"
    # Fall back on structure: a VCF has a #CHROM line, a MAF has a tab header
    # whose first field names a chromosome column.
    for line in text.splitlines()[:200]:
        if line.startswith("#CHROM"):
            return "VCF"
        if line.startswith("#"):
            continue
        if "\t" in line:
            return "MAF"
    raise IngestError("Could not tell whether this file is a MAF or a VCF")


def parse_any(text: str, filename: str | None = None) -> VariantSet:
    fmt = sniff_format(text, filename)
    return parse_vcf(text) if fmt == "VCF" else parse_maf(text)
