"""MAF and VCF ingestion.

Produces a flat list of Variant records. Deliberately tolerant: real TCGA MAFs,
cBioPortal exports and caller VCFs all differ in which optional columns they
carry, and stage day gives us a file we have never seen.
"""
from __future__ import annotations

import csv
import gzip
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
    genome_builds: list[str] = field(default_factory=list)
    context_source: str | None = None
    # Row accounting, so a caller can tell a file that parsed cleanly from one
    # where most rows fell on the floor. `skipped` maps a reason to a count.
    rows_read: int = 0
    skipped: dict = field(default_factory=dict)
    # How well the file's own reference alleles agreed with a bundled human
    # reference. None when no bundled source covered any of its positions.
    # This is the strongest single signal that a file really is human somatic
    # variant data on a known build, rather than something else entirely.
    reference_agreement: float | None = None
    reference_positions_checked: int = 0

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
# Column aliases are matched after lowercasing and stripping every character
# that is not a letter or a digit, so "Start Position", "start-position",
# "START_POSITION" and "Start.Position" all land on the same canonical field.
# The lists below are therefore written in their already-normalised form.
_MAF_ALIASES = {
    "chrom": ["chromosome", "chrom", "chr", "contig", "seqnames", "chrposref"],
    "start": ["startposition", "startpos", "pos", "position", "start",
              "genomicposition", "startposition1based", "hg19start", "hg38start"],
    "ref": ["referenceallele", "ref", "refallele", "referencebase", "reference",
            "normalallele"],
    # Tumor_Seq_Allele1 is last on purpose: in most MAFs it simply repeats the
    # reference allele, so it is only ever a fallback.
    "alt": ["tumorseqallele2", "alt", "altallele", "alternateallele",
            "variantallele", "mutantallele", "observedallele", "altbase",
            "variant", "tumorseqallele1"],
    "gene": ["hugosymbol", "gene", "genesymbol", "symbol", "genename",
             "hugogenesymbol", "hgncsymbol"],
    "sample": ["tumorsamplebarcode", "sampleid", "sample", "tumorsampleid",
               "tumorsampleuuid", "caseid", "patient", "patientid",
               "donorid", "specimenid"],
    "vaf": ["tumorvaf", "vaf", "itumorvaf", "tvaf", "tumorf", "allelefrequency",
            "af", "variantallelefrequency", "variantallelefraction", "tumoraf",
            "tumourvaf", "freq"],
    "ref_count": ["trefcount", "tumorrefcount", "refcount", "tref",
                  "tumourrefcount", "refreads", "refdepth", "nrefreads"],
    "alt_count": ["taltcount", "tumoraltcount", "altcount", "talt",
                  "tumouraltcount", "altreads", "altdepth", "naltreads",
                  "variantreads", "mutantreads"],
    "depth": ["tdepth", "tumordepth", "depth", "totaldepth", "coverage",
              "readdepth", "dp", "tumourdepth"],
    "total_cn": ["totalcn", "tcn", "copynumber", "cn", "totalcopynumber",
                 "nmajnmintotal", "cnt", "absolutecn", "ploidylocal"],
    "minor_cn": ["minorcn", "lcn", "minorcopynumber", "nmin", "minorallelecn"],
    "major_cn": ["majorcn", "majorcopynumber", "nmaj", "majorallelecn"],
    "context": ["context", "refcontext", "trinucleotide", "trinuc",
                "trinucleotidecontext", "flankingbps", "sequencecontext",
                "genomiccontext", "sbs96context", "flank"],
    "variant_class": ["variantclassification", "consequence", "effect",
                      "variantclass", "variantconsequence", "mutationtype",
                      "effectimpact", "annotation"],
    "protein_change": ["hgvspshort", "proteinchange", "aminoacidchange", "hgvsp",
                       "aachange", "proteinalteration", "aamutation"],
    "build": ["ncbibuild", "build", "genomebuild", "assembly", "reference_genome",
              "referencegenome", "grch"],
    "variant_type": ["varianttype", "mutationclass", "type"],
}


_VENDOR_PREFIXES = {"i", "t", "x", "n", "tumor", "tumour", "my", "cust"}


def _split_tokens(name: str) -> list[str]:
    """Split a column name on any non-alphanumeric run, lowercased."""
    out, cur = [], []
    for ch in str(name).lower():
        if ch.isalnum():
            cur.append(ch)
        elif cur:
            out.append("".join(cur))
            cur = []
    if cur:
        out.append("".join(cur))
    return out


def _norm_header(name: str) -> str:
    """Lowercase and drop every non-alphanumeric character.

    Real files spell the same column as Start_Position, "Start Position",
    start.position, START-POSITION or i_Start_Position; this folds them all
    together so one alias covers the lot.
    """
    return "".join(ch for ch in str(name).lower() if ch.isalnum())


def _resolve(fieldnames: list[str]) -> dict[str, str]:
    """Map canonical field -> the actual column name in this file."""
    norm: dict[str, str] = {}
    for f in fieldnames:
        if not f:
            continue
        key = _norm_header(f)
        if key and key not in norm:          # first spelling wins
            norm[key] = f
    out: dict[str, str] = {}
    for canon, aliases in _MAF_ALIASES.items():
        for a in aliases:
            if a in norm:
                out[canon] = norm[a]
                break
        if canon in out:
            continue
        # Second pass: tolerate a vendor prefix on an otherwise exact match,
        # e.g. i_Start_Position or x.Reference_Allele. The prefix must be one
        # of a known short list and must be its own token in the original
        # name, so gnomAD_AF never gets mistaken for the tumour VAF.
        for a in aliases:
            if len(a) < 5:
                continue
            hit = None
            for f in fieldnames:
                if not f:
                    continue
                tokens = [t for t in _split_tokens(f) if t]
                if len(tokens) < 2:
                    continue
                if tokens[0] in _VENDOR_PREFIXES and "".join(tokens[1:]) == a:
                    hit = f
                    break
            if hit is not None:
                out[canon] = hit
                break
    return out


_DELIMITERS = ("\t", ",", ";", "|")


def _sniff_delimiter(lines: list[str]) -> str:
    """Pick the separator that splits the candidate header into most fields.

    MAFs are tab-separated by spec, but files that have been through Excel,
    R's write.csv or a LIMS export arrive comma- or semicolon-separated.
    """
    best, best_n = "\t", 0
    for d in _DELIMITERS:
        n = min(len(ln.split(d)) for ln in lines[:5]) if lines else 0
        if n > best_n:
            best, best_n = d, n
    return best


def _find_header(lines: list[str], delimiter: str) -> int:
    """Index of the first line that looks like a usable header.

    Some exports carry a title line, a provenance line or a blank-ish banner
    before the real header, with no leading '#'. Rather than trusting the
    first line, take the first one whose columns resolve the four fields we
    cannot work without.
    """
    for i, line in enumerate(lines[:50]):
        fields = [f.strip().strip('"').strip("'") for f in line.split(delimiter)]
        cols = _resolve(fields)
        if all(k in cols for k in ("chrom", "start", "ref", "alt")):
            return i
    return 0


def parse_maf(text: str) -> VariantSet:
    # Real TCGA MAFs open with a "#version 2.4" line and can carry blank lines
    # before the header, so drop comments and blanks before looking for it.
    # A UTF-8 BOM from an Excel round-trip would otherwise corrupt the first
    # column name, so strip that too.
    text = text.lstrip("\ufeff")
    lines = [
        ln for ln in text.splitlines()
        if not ln.startswith("#") and ln.strip()
    ]
    if not lines:
        raise IngestError("MAF file is empty")

    delimiter = _sniff_delimiter(lines)
    header_idx = _find_header(lines, delimiter)
    lines = lines[header_idx:]

    reader = csv.DictReader(io.StringIO("\n".join(lines)), delimiter=delimiter)
    if not reader.fieldnames:
        raise IngestError("MAF file has no header row")
    # Excel and R exports quote header cells; csv only strips quotes it owns.
    reader.fieldnames = [(f or "").strip().strip('"').strip("'")
                         for f in reader.fieldnames]

    cols = _resolve(reader.fieldnames)
    vs = VariantSet(source_format="MAF", columns_seen=list(reader.fieldnames))

    missing = [k for k in ("chrom", "start", "ref", "alt") if k not in cols]
    if missing:
        raise IngestError(
            "MAF is missing a required column for "
            + ", ".join(f"'{k}'" for k in missing)
            + ". Expected one of "
            + "; ".join(f"{k}: {_MAF_ALIASES[k][:6]}" for k in missing)
            + f". The columns I saw were {reader.fieldnames[:15]}"
        )

    allele1_col = next((f for f in reader.fieldnames
                        if _norm_header(f) == "tumorseqallele1"), None)
    samples: set[str] = set()
    builds: set[str] = set()
    skipped_no_position = 0
    skipped_no_allele = 0
    skipped_ambiguous_base = 0
    skipped_reference_only = 0
    context_checked = 0
    context_agreed = 0

    for row in reader:
        ref = (row.get(cols["ref"]) or "").strip().strip('"')
        alt = (row.get(cols["alt"]) or "").strip().strip('"')
        # Some MAFs leave Tumor_Seq_Allele2 equal to the reference and carry the
        # variant in Tumor_Seq_Allele1 instead.
        if alt == ref and allele1_col:
            cand = (row.get(allele1_col) or "").strip()
            if cand and cand != ref:
                alt = cand
        pos = _i(row.get(cols["start"]))
        if pos is None:
            skipped_no_position += 1
            continue
        if not ref or not alt:
            skipped_no_allele += 1
            continue
        if ref.upper() == alt.upper():
            # Not a variant: the alternate column is repeating the reference.
            skipped_reference_only += 1
            continue
        if len(ref) == 1 and len(alt) == 1 and not (
                ref.upper() in BASES and alt.upper() in BASES):
            # A single-base allele that is not A, C, G or T carries no
            # substitution information, and letting it through would both
            # pollute the SBS profile and drag down the reference-allele check
            # that picks the genome build.
            skipped_ambiguous_base += 1
            continue
        if "N" in ref.upper() or "N" in alt.upper():
            skipped_ambiguous_base += 1
            continue

        if "build" in cols:
            b = (row.get(cols["build"]) or "").strip()
            if b:
                builds.add(b)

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

        # Total copy number is sometimes only given as major + minor.
        if v.total_cn is None and "major_cn" in cols and "minor_cn" in cols:
            maj = _i(row.get(cols["major_cn"]))
            mino = _i(row.get(cols["minor_cn"]))
            if maj is not None and mino is not None:
                v.total_cn = maj + mino

        vaf = _f(row.get(cols["vaf"])) if "vaf" in cols else None
        if vaf is not None and vaf > 1.0:
            vaf = vaf / 100.0  # some exports store a percentage
        if vaf is None and v.ref_count is not None and v.alt_count is not None:
            d = v.ref_count + v.alt_count
            vaf = (v.alt_count / d) if d > 0 else None
        if vaf is None and v.alt_count is not None and "depth" in cols:
            # alt count plus total depth, with no explicit ref count
            depth = _i(row.get(cols["depth"]))
            if depth and depth > 0:
                vaf = v.alt_count / depth
        if vaf is not None and not (0.0 <= vaf <= 1.0):
            vaf = None
        v.vaf = vaf

        # Validate the context column rather than trusting it: its middle base
        # must be the reference base. A column that is offset, even-length or
        # actually holding something else would silently produce a wrong
        # 96-channel profile, which is worse than no profile at all.
        if v.kind == "SNV" and v.context:
            flanks_ctx = str(v.context).strip().upper()
            if len(flanks_ctx) >= 3 and len(flanks_ctx) % 2 == 1:
                context_checked += 1
                if flanks_ctx[len(flanks_ctx) // 2] == v.ref:
                    context_agreed += 1

        _assign_sbs96(v)
        if v.sample:
            samples.add(v.sample)
        vs.variants.append(v)

    # If the context column disagrees with the reference allele more often than
    # not, it is not the column we think it is. Drop it and fall back to the
    # 6-channel profile with a clear note.
    context_unreliable = False
    if context_checked >= 20 and context_agreed / context_checked < 0.70:
        context_unreliable = True
        for v in vs.variants:
            v.context = None
            v.sbs96 = None

    vs.sample_ids = sorted(samples)
    vs.genome_builds = sorted(builds)
    fill_missing_context(vs)
    verify_reference_alleles(vs)
    _add_ingest_warnings(vs, had_context_column="context" in cols)

    if delimiter != "\t":
        name = {",": "comma", ";": "semicolon", "|": "pipe"}.get(delimiter, delimiter)
        vs.warnings.append(
            f"This file is {name}-separated rather than tab-separated. "
            "It was read anyway; MAF files are normally tab-separated."
        )
    if header_idx:
        vs.warnings.append(
            f"Skipped {header_idx} line(s) of preamble before the header row."
        )
    if context_unreliable:
        vs.warnings.append(
            f"The context column disagreed with the reference allele in "
            f"{context_checked - context_agreed} of {context_checked} checked SNVs, "
            "so it was discarded and a 6-channel profile used instead. "
            "Check that the column holds the genomic sequence centred on the variant."
        )
    skipped = (skipped_no_position + skipped_no_allele + skipped_ambiguous_base
               + skipped_reference_only)
    vs.rows_read = len(vs.variants) + skipped
    vs.skipped = {
        "no_position": skipped_no_position,
        "missing_allele": skipped_no_allele,
        "ambiguous_base": skipped_ambiguous_base,
        "alt_equals_ref": skipped_reference_only,
    }
    if skipped:
        parts = []
        if skipped_no_position:
            parts.append(f"{skipped_no_position} with no readable position")
        if skipped_no_allele:
            parts.append(f"{skipped_no_allele} with a missing allele")
        if skipped_ambiguous_base:
            parts.append(f"{skipped_ambiguous_base} with an ambiguous base (N)")
        if skipped_reference_only:
            parts.append(f"{skipped_reference_only} where the alternate allele "
                         "matched the reference")
        vs.warnings.append(
            f"Skipped {skipped} unusable row(s): " + ", ".join(parts) + "."
        )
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
    fill_missing_context(vs)
    verify_reference_alleles(vs)
    _add_ingest_warnings(vs, had_context_column=had_context)
    return vs


# ----------------------------------------------------------------- dispatch


# How many variants to sample when deciding which reference build a file is on.
BUILD_DETECTION_SAMPLE = 300


def fill_missing_context(vs: "VariantSet") -> None:
    """Derive trinucleotide context for SNVs that arrived without one.

    Most MAF and VCF exports carry no context column, and without context the
    96-channel profile collapses to 6 channels, where the COSMIC fit is close
    to meaningless. Rather than accept that, we look the context up in the
    bundled reference-sequence resource.

    The genome build is not taken on trust. We sample the file's own variants,
    ask each candidate source what base it holds at those positions, and use
    the source whose bases agree with the file's reference alleles. A file with
    no build column, a wrong one, or an unfamiliar spelling is handled the same
    way as a correct one.
    """
    from app.ingest.context import MIN_BUILD_AGREEMENT, choose_source

    missing = [v for v in vs.snvs() if v.sbs96 is None]
    if not missing:
        return

    from app.ingest.context import available_resources, probe_sources

    step = max(1, len(missing) // BUILD_DETECTION_SAMPLE)
    probe = [(v.chrom, v.pos, v.ref) for v in missing[::step][:BUILD_DETECTION_SAMPLE]]

    # Probe every candidate source once, so that a failure can say which of
    # the three distinct things went wrong rather than going quiet:
    #   * no reference is bundled at all
    #   * the positions fall outside what is bundled
    #   * the positions are covered but the reference alleles disagree, which
    #     means the file is not on a human build we know, or is not human
    #     somatic variant data at all.
    report = probe_sources(probe)
    # Record agreement and coverage from the SAME build. Mixing one build's
    # fraction with another build's checked count describes a comparison that
    # never happened, and the quality verdict downstream repeats both numbers.
    best_probe = max(
        ((name, r) for name, r in report.items() if r["checked"]),
        key=lambda kv: (kv[1]["agreed"], kv[1]["agreement"]), default=None)
    if best_probe is not None:
        vs.reference_agreement = best_probe[1]["agreement"]
        vs.reference_positions_checked = best_probe[1]["checked"]

    chosen = choose_source(probe, report=report)
    if chosen is None:
        if not available_resources():
            vs.warnings.append(
                "No reference-sequence resource is bundled with this install, "
                "so trinucleotide context could not be derived. The files "
                "data/reference/context_GRCh37.ctx and context_GRCh38.ctx are "
                "missing. Re-extract the release, or set NUTRINEX_GENOME_FASTA "
                "to a genome FASTA."
            )
        elif vs.reference_positions_checked == 0:
            vs.warnings.append(
                f"None of the {len(probe)} positions checked fall inside the "
                "bundled exome reference, so no trinucleotide context could be "
                "derived. Either these coordinates are outside coding regions, "
                "or they are not genuine human genomic coordinates. Set "
                "NUTRINEX_GENOME_FASTA to a full genome FASTA to cover any "
                "position."
            )
        else:
            detail = ", ".join(
                f"{b} {r['agreement']:.0%} of {r['checked']}"
                for b, r in sorted(report.items()) if r["checked"]
            )
            vs.warnings.append(
                "The reference alleles in this file do not match any bundled "
                f"human reference build ({detail}; at least "
                f"{MIN_BUILD_AGREEMENT:.0%} is required). The coordinates and "
                "the reference alleles disagree, so this file is either on an "
                "unsupported build, misaligned by an off-by-one, or not human "
                "somatic variant data."
            )
        return
    source, build, agreement, checked = chosen
    vs.reference_agreement = agreement
    vs.reference_positions_checked = checked

    filled = 0
    for v in missing:
        tri = source.trinucleotide(v.chrom, v.pos)
        if tri and len(tri) == 3 and tri[1] == v.ref:
            v.context = tri
            _assign_sbs96(v)
            if v.sbs96 is not None:
                filled += 1
    if filled:
        vs.context_source = build
        vs.warnings.append(
            f"No usable context column, so the trinucleotide context was read "
            f"from the bundled {build} reference for {filled} of {len(missing)} "
            f"SNVs, giving full 96-channel resolution. The build was identified "
            f"from the file's own reference alleles ({agreement:.0%} agreement "
            f"over {checked} checked positions), not from a column."
        )
    elif checked:
        vs.warnings.append(
            f"The bundled reference could not supply context for any SNV "
            f"(best match {build}, {agreement:.0%} allele agreement). Positions "
            "may fall outside the bundled exome intervals, or be on a build "
            "that is not bundled. Set NUTRINEX_GENOME_FASTA to a full genome "
            "FASTA to cover any position."
        )


def verify_reference_alleles(vs: "VariantSet") -> None:
    """Check the file's own reference alleles against the bundled genome.

    Run on every file, not only on files that need context derived. A file
    that carries its own CONTEXT column never goes through the build-detection
    path, so without this its coordinates would never be checked at all --
    and "do the positions and the reference alleles describe the same genome"
    is the single strongest test of whether a file is genuine somatic data.

    Records the agreement on the VariantSet and says nothing; the caller
    decides what an disagreement means.
    """
    if vs.reference_positions_checked:
        return
    from app.ingest.context import probe_sources

    snvs = [v for v in vs.snvs() if v.ref and v.pos]
    if not snvs:
        return
    step = max(1, len(snvs) // BUILD_DETECTION_SAMPLE)
    probe = [(v.chrom, v.pos, v.ref) for v in snvs[::step][:BUILD_DETECTION_SAMPLE]]
    report = probe_sources(probe)
    best = None
    for name, r in report.items():
        if not r["checked"]:
            continue
        if best is None or (r["agreed"], r["agreement"]) > (best[1]["agreed"],
                                                            best[1]["agreement"]):
            best = (name, r)
    if best is None:
        return
    vs.reference_agreement = best[1]["agreement"]
    vs.reference_positions_checked = best[1]["checked"]
    if vs.context_source is None:
        vs.context_source = best[0]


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
    if not had_context_column and n_ctx and vs.context_source is None:
        vs.warnings.append("Trinucleotide context was recovered from flanking-base fields.")

    # A whole-cohort file dropped in by mistake is the single most likely way
    # to get a confident but meaningless answer, so say so loudly.
    if len(vs.sample_ids) > 1:
        shown = ", ".join(vs.sample_ids[:4])
        more = f" and {len(vs.sample_ids) - 4} more" if len(vs.sample_ids) > 4 else ""
        vs.warnings.append(
            f"This file contains {len(vs.sample_ids)} different tumour samples "
            f"({shown}{more}). NutriNex analyses one tumour at a time, so every "
            "sample has been pooled into a single profile. The signature mix and "
            "the clone tree are NOT valid for any individual patient. Split the "
            "file by Tumor_Sample_Barcode and upload one sample at a time."
        )

    if vs.genome_builds:
        builds = {b.lower().replace("_", "").replace(".", "") for b in vs.genome_builds}
        if len(vs.genome_builds) > 1:
            vs.warnings.append(
                "This file mixes genome builds (" + ", ".join(vs.genome_builds)
                + "). Positions from different builds are not comparable."
            )
        elif not (builds & {"grch37", "hg19", "37", "b37"}):
            if n_ctx:
                vs.warnings.append(
                    f"Genome build is {vs.genome_builds[0]}, not GRCh37. The COSMIC "
                    "catalogue is GRCh37, but the SBS-96 channels come from the "
                    "trinucleotide context resolved for this file, so the signature "
                    "fit is still valid. Only the genomic coordinates differ."
                )
            else:
                vs.warnings.append(
                    f"Genome build is {vs.genome_builds[0]}, not GRCh37, and no "
                    "trinucleotide context could be resolved for any SNV. The "
                    "signature fit is on the 6-channel fallback and is not "
                    "reliable; supply a CONTEXT column or coordinates on a "
                    "bundled build."
                )

    if not vs.variants:
        vs.warnings.append(
            "No usable variants were read from this file. Check that it is a MAF "
            "or VCF with chromosome, position, reference and alternate columns."
        )


def sniff_format(text: str, filename: str | None = None) -> str:
    head = text.lstrip()
    if head.startswith("##fileformat=VCF") or head.startswith("##fileformat=vcf"):
        return "VCF"
    if filename:
        low = filename.lower()
        if low.endswith(".vcf") or low.endswith(".vcf.gz"):
            return "VCF"
        for ext in (".maf", ".maf.gz", ".txt", ".tsv", ".csv", ".csv.gz",
                    ".tsv.gz", ".txt.gz"):
            if low.endswith(ext):
                return "MAF"
    # Fall back on structure: a VCF has a #CHROM line, a MAF has a delimited
    # header. Any of the usual separators counts, because exports that have
    # been through Excel or R are comma- or semicolon-separated.
    for line in text.splitlines()[:200]:
        if line.startswith("#CHROM"):
            return "VCF"
        if line.startswith("#"):
            continue
        if any(d in line for d in _DELIMITERS):
            return "MAF"
    raise IngestError(
        "Could not tell whether this file is a MAF or a VCF. A MAF needs a "
        "delimited header row with chromosome, position, reference and "
        "alternate columns; a VCF needs its ##fileformat=VCF line."
    )


def decode_upload(raw: bytes, filename: str | None = None) -> str:
    """Turn uploaded bytes into text, transparently un-gzipping if needed.

    People upload the .maf.gz straight off the GDC portal, and a BOM-prefixed
    UTF-16 export out of Excel is not unheard of either. Neither should be an
    unhandled error.
    """
    if raw[:2] == b"\x1f\x8b":
        try:
            raw = gzip.decompress(raw)
        except OSError as exc:
            raise IngestError(
                "This looks like a gzip file but it could not be decompressed "
                f"({exc}). Try uploading the uncompressed .maf or .vcf."
            ) from exc
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return raw.decode("utf-16")
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", errors="replace")


def parse_any(text: str, filename: str | None = None) -> VariantSet:
    fmt = sniff_format(text, filename)
    return parse_vcf(text) if fmt == "VCF" else parse_maf(text)
