"""Synthetic mixed-signature tumour generator.

Two jobs:
  1. Produce count vectors with known ground-truth weights, for the signature
     recovery harness (gate 1).
  2. Write those same tumours out as valid .maf files with trinucleotide
     context, VAFs and copy number, so the whole pipeline -- ingestion, clonal
     reconstruction, pathways, evidence -- can be exercised end to end.

Everything is seeded. Nothing here is used at inference time; the API never
imports this module's generators to answer a request.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from app.config import SEED
from app.signatures.catalog import (
    Catalog,
    COMPLEMENT,
    SBS96_CHANNELS,
    load_fitting_catalog,
)

# A realistic pool of signatures that co-occur in solid tumours. Excludes the
# artefact signatures and the very rare ones, so the benchmark reflects tumours
# a clinician would actually see rather than arbitrary catalogue columns.
COMMON_SIGNATURES = [
    "SBS1",    # clock-like, 5-methylcytosine deamination
    "SBS2",    # APOBEC
    "SBS3",    # homologous-recombination deficiency (the DNA-repair signature)
    "SBS4",    # tobacco smoking
    "SBS5",    # clock-like, flat
    "SBS6",    # defective mismatch repair
    "SBS7a",   # UV
    "SBS7b",   # UV
    "SBS8",    # unknown, broad
    "SBS9",    # polymerase eta / AID
    "SBS10a",  # POLE proofreading
    "SBS11",   # temozolomide
    "SBS13",   # APOBEC
    "SBS15",   # defective MMR
    "SBS17b",  # unknown / 5-FU
    "SBS18",   # reactive oxygen species
    "SBS20",   # defective MMR + POLD1
    "SBS22a",  # aristolochic acid
    "SBS26",   # defective MMR
    "SBS35",   # platinum chemotherapy
    "SBS40a",  # unknown, flat
    "SBS44",   # defective MMR
]

# DNA-repair-deficiency signatures: what gate 3 asks us to find on stage.
DNA_REPAIR_SIGNATURES = ["SBS3", "SBS6", "SBS15", "SBS20", "SBS26", "SBS44", "SBS30", "SBS36"]

# Genes used when materialising a tumour as a .maf. Mixed deliberately: a few
# canonical drivers plus a long tail of pathway members, so that a tumour can be
# generated with no textbook hotspot in it at all.
CANONICAL_DRIVERS = [
    "TP53", "KRAS", "EGFR", "PIK3CA", "BRAF", "APC", "PTEN", "RB1", "NRAS", "IDH1",
]
PATHWAY_TAIL = [
    "BRCA1", "BRCA2", "PALB2", "RAD51C", "RAD51D", "ATM", "ATR", "CHEK1", "CHEK2",
    "BARD1", "BRIP1", "FANCA", "FANCD2", "FANCI", "MRE11", "NBN", "RAD50", "BLM",
    "MLH1", "MSH2", "MSH6", "PMS2", "POLE", "POLD1", "ERCC1", "ERCC2", "XRCC1",
    "MDM2", "CDKN2A", "CCND1", "CDK4", "CDK6", "E2F1", "SMAD4", "TGFBR2", "ARID1A",
    "SMARCA4", "KMT2C", "KMT2D", "CREBBP", "EP300", "NF1", "NF2", "RICTOR", "MTOR",
    "AKT1", "AKT2", "TSC1", "TSC2", "STK11", "KEAP1", "NFE2L2", "ERBB2", "ERBB3",
    "FGFR1", "FGFR2", "FGFR3", "MET", "ALK", "ROS1", "RET", "NTRK1", "JAK1", "JAK2",
    "STAT3", "CTNNB1", "AXIN1", "GSK3B", "NOTCH1", "NOTCH2", "FBXW7", "CDH1", "VHL",
]

# Real human genes that sit in no curated cancer pathway. A real tumour exome
# puts the overwhelming majority of its mutations in genes like these --
# passengers, often in very long or highly expressed genes such as TTN and
# MUC16. Without them a simulated MAF puts every mutation in a cancer gene,
# every pathway looks equally hit, and the enrichment test correctly finds
# nothing. Realism here is what lets the pathway module work.
PASSENGER_POOL = [
    "TTN", "MUC16", "OBSCN", "SYNE1", "RYR2", "RYR3", "NEB", "DNAH5", "DNAH8",
    "DNAH11", "DNAH17", "USH2A", "FLG", "FLG2", "HMCN1", "PCLO", "CSMD1",
    "CSMD3", "LRP1B", "FAT1", "FAT3", "FAT4", "DST", "AHNAK2", "MACF1",
    "PLEC", "SPTA1", "SPTBN5", "ZFHX4", "XIRP2", "MYH1", "MYH2", "MYH7",
    "MYO18B", "TENM1", "TENM3", "CNTNAP2", "CNTNAP5", "DMD", "COL6A3",
    "COL11A1", "COL22A1", "LAMA1", "LAMA3", "ADGRV1", "PKHD1", "ABCA13",
    "ANK2", "ANK3", "KCNQ3", "GRIN2A", "GRIN2B", "CACNA1E", "SCN1A",
    "ACTB", "GAPDH", "TUBB", "RPL13A", "EEF1A1", "HSP90AA1", "ALB", "APOB",
    "VWF", "FBN1", "FBN2", "ZNF semantics", "OR4F5", "OR2T4", "OR5AU1",
    "PRAMEF1", "KRTAP4-11", "GOLGA6L2", "NBPF10", "MUC4", "MUC17", "MUC19",
]
PASSENGER_POOL = [g for g in PASSENGER_POOL if " " not in g]

CHROM_LENGTHS = {
    "1": 249250621, "2": 243199373, "3": 198022430, "4": 191154276, "5": 180915260,
    "6": 171115067, "7": 159138663, "8": 146364022, "9": 141213431, "10": 135534747,
    "11": 135006516, "12": 133851895, "13": 115169878, "14": 107349540, "15": 102531392,
    "16": 90354753, "17": 81195210, "18": 78077248, "19": 59128983, "20": 63025520,
    "21": 48129895, "22": 51304566, "X": 155270560,
}


@dataclass
class SyntheticTumour:
    sample_id: str
    true_weights: dict[str, float]
    counts: np.ndarray
    channels: tuple[str, ...]
    n_mutations: int
    seed: int
    clones: list[dict] = field(default_factory=list)
    maf_rows: list[dict] = field(default_factory=list)

    def true_weight_vector(self, catalog_signatures: tuple[str, ...]) -> np.ndarray:
        v = np.zeros(len(catalog_signatures))
        for s, w in self.true_weights.items():
            if s in catalog_signatures:
                v[catalog_signatures.index(s)] = w
        return v


def generate_tumour(
    *,
    seed: int = SEED,
    catalog: Catalog | None = None,
    n_signatures: int | None = None,
    n_mutations: int | None = None,
    signature_pool: list[str] | None = None,
    force_signatures: list[str] | None = None,
    dirichlet_alpha: float = 1.0,
    min_weight: float = 0.05,
    sample_id: str | None = None,
) -> SyntheticTumour:
    """One synthetic tumour with known signature weights.

    force_signatures are always present in the mixture (used to plant a hidden
    DNA-repair signature); the rest are drawn from signature_pool.
    """
    rng = np.random.default_rng(seed)
    catalog = catalog or load_fitting_catalog()
    pool = [s for s in (signature_pool or COMMON_SIGNATURES) if s in catalog.signatures]
    forced = [s for s in (force_signatures or []) if s in catalog.signatures]

    k = n_signatures if n_signatures is not None else int(rng.integers(2, 6))
    k = max(k, len(forced))
    others = [s for s in pool if s not in forced]
    n_extra = min(max(k - len(forced), 0), len(others))
    chosen = forced + list(rng.choice(others, size=n_extra, replace=False)) if n_extra else list(forced)
    if not chosen:
        chosen = list(rng.choice(pool, size=min(k, len(pool)), replace=False))

    # Dirichlet weights, resampled until every component clears min_weight so
    # that "recovering the weights" is a meaningful test rather than one
    # dominant signature plus noise.
    for _ in range(200):
        w = rng.dirichlet([dirichlet_alpha] * len(chosen))
        if w.min() >= min_weight:
            break
    w = w / w.sum()
    true_weights = {s: float(x) for s, x in zip(chosen, w)}

    n_mut = n_mutations if n_mutations is not None else int(rng.integers(600, 4000))
    profile = sum(catalog.column(s) * weight for s, weight in true_weights.items())
    profile = np.asarray(profile, dtype=float)
    profile = profile / profile.sum()
    counts = rng.multinomial(n_mut, profile).astype(float)

    return SyntheticTumour(
        sample_id=sample_id or f"SYN-{seed:05d}",
        true_weights=true_weights,
        counts=counts,
        channels=tuple(SBS96_CHANNELS),
        n_mutations=int(counts.sum()),
        seed=seed,
    )


def generate_cohort(
    n: int,
    *,
    seed: int = SEED,
    **kwargs,
) -> list[SyntheticTumour]:
    """n synthetic tumours, each with its own derived seed."""
    rng = np.random.default_rng(seed)
    seeds = rng.integers(0, 2**31 - 1, size=n)
    return [generate_tumour(seed=int(s), **kwargs) for s in seeds]


# --------------------------------------------------------------- MAF output

MAF_COLUMNS = [
    "Hugo_Symbol", "Chromosome", "Start_Position", "End_Position", "Strand",
    "Variant_Classification", "Variant_Type", "Reference_Allele",
    "Tumor_Seq_Allele1", "Tumor_Seq_Allele2", "Tumor_Sample_Barcode",
    "HGVSp_Short", "t_ref_count", "t_alt_count", "tumor_vaf",
    "total_cn", "minor_cn", "CONTEXT", "clone_id_truth",
]

AA = list("ACDEFGHIKLMNPQRSTVWY")


def _channel_to_alleles(channel: str, rng: np.random.Generator) -> tuple[str, str, str]:
    """Turn 'A[C>T]G' into (ref, alt, 3bp context), randomly strand-flipped."""
    five, three = channel[0], channel[-1]
    ref, alt = channel[2], channel[4]
    if rng.random() < 0.5:  # present half the variants on the opposite strand
        ref, alt = COMPLEMENT[ref], COMPLEMENT[alt]
        five, three = COMPLEMENT[three], COMPLEMENT[five]
    return ref, alt, f"{five}{ref}{three}"


def _coordinate_placer(real_coordinates: bool):
    """Return a function (context, ref, rng) -> (chrom, pos).

    With `real_coordinates`, positions come from the bundled reference and the
    base there genuinely matches. Without it, or if no reference is bundled,
    positions are drawn at random as before.
    """
    resource = None
    if real_coordinates:
        try:
            from app.ingest.context import available_resources, load_resource
            builds = list(available_resources())
            if builds:
                resource = load_resource(sorted(builds)[0])
        except Exception:  # noqa: BLE001 - generation must never hard-fail
            resource = None

    def place(ctx: str, ref: str, rng):
        if resource is not None:
            import random as _random
            from app.ingest.context import sample_position_with_context
            # numpy Generator and random.Random both appear here; the sampler
            # wants randrange, so wrap when needed.
            picker = rng if hasattr(rng, "randrange") else _random.Random(
                int(rng.integers(0, 2**31 - 1)))
            hit = sample_position_with_context(resource, ctx, picker)
            if hit is not None:
                return hit
        chrom = str(rng.choice(list(CHROM_LENGTHS.keys())))
        return chrom, int(rng.integers(1_000_000, CHROM_LENGTHS[chrom] - 1_000_000))

    return place


def attach_clonal_structure(
    tumour: SyntheticTumour,
    *,
    seed: int | None = None,
    clone_ccfs: list[float] | None = None,
    clone_fractions: list[float] | None = None,
    mean_depth: int = 120,
    purity: float = 0.8,
    real_coordinates: bool = False,
) -> SyntheticTumour:
    """Assign each mutation to a clone and give it a sampled VAF and copy number.

    clone_ccfs are the true cancer-cell fractions (clone 0 is the trunk).
    clone_fractions is how many of the mutations belong to each clone.
    """
    rng = np.random.default_rng(seed if seed is not None else tumour.seed + 7919)
    ccfs = clone_ccfs or [1.0, 0.45, 0.12]
    fracs = clone_fractions or [0.60, 0.27, 0.13]
    fracs = list(np.asarray(fracs, dtype=float) / float(np.sum(fracs)))

    n = int(tumour.counts.sum())
    assign = rng.choice(len(ccfs), size=n, p=fracs)
    tumour.clones = [
        {"clone_id": i, "true_ccf": float(c), "fraction_of_mutations": float(f),
         "role": "trunk" if i == 0 else "branch"}
        for i, (c, f) in enumerate(zip(ccfs, fracs))
    ]

    # Expand the count vector back into individual mutations.
    channel_draws = []
    for ci, cnt in enumerate(tumour.counts):
        channel_draws.extend([ci] * int(cnt))
    rng.shuffle(channel_draws)

    # Place each mutation at a genuine genomic coordinate whose reference
    # trinucleotide really is the one the channel requires. A synthetic file
    # then behaves exactly like a real one all the way through the reader,
    # including the path that derives context from the reference when the file
    # carries no CONTEXT column. Falling back to a made-up coordinate keeps the
    # generator working if the reference resource is absent.
    placer = _coordinate_placer(real_coordinates)

    rows = []
    for i, ch_idx in enumerate(channel_draws):
        channel = SBS96_CHANNELS[ch_idx]
        ref, alt, ctx = _channel_to_alleles(channel, rng)
        chrom, pos = placer(ctx, ref, rng)

        clone = int(assign[i])
        ccf = ccfs[clone]
        # Copy number: mostly diploid, some gains and LOH.
        r = rng.random()
        if r < 0.72:
            total_cn, minor_cn = 2, 1
        elif r < 0.86:
            total_cn, minor_cn = 3, 1
        elif r < 0.95:
            total_cn, minor_cn = 2, 0  # copy-neutral LOH
        else:
            total_cn, minor_cn = 4, 2
        mult = 1  # mutation copy number

        # VAF = CCF * purity * multiplicity / (purity*total_cn + 2*(1-purity))
        expected_vaf = (ccf * purity * mult) / (purity * total_cn + 2 * (1 - purity))
        depth = max(10, int(rng.poisson(mean_depth)))
        alt_count = int(rng.binomial(depth, min(max(expected_vaf, 0.0), 1.0)))
        if alt_count == 0:
            alt_count = 1  # the variant was called, so it has at least one read
        ref_count = max(depth - alt_count, 0)

        rows.append({
            "Hugo_Symbol": "", "Chromosome": chrom, "Start_Position": pos,
            "End_Position": pos, "Strand": "+",
            "Variant_Classification": "Missense_Mutation", "Variant_Type": "SNP",
            "Reference_Allele": ref, "Tumor_Seq_Allele1": ref, "Tumor_Seq_Allele2": alt,
            "Tumor_Sample_Barcode": tumour.sample_id, "HGVSp_Short": "",
            "t_ref_count": ref_count, "t_alt_count": alt_count,
            "tumor_vaf": round(alt_count / (ref_count + alt_count), 4),
            "total_cn": total_cn, "minor_cn": minor_cn, "CONTEXT": ctx,
            "clone_id_truth": clone,
        })

    tumour.maf_rows = rows
    return tumour


def _gene_coordinate_placer(real_coordinates: bool):
    """Move a row's coordinate inside the gene it was just labelled with.

    A synthetic mutation labelled BRCA2 but sitting on chromosome 1 is an
    obvious tell. This finds a real position inside that gene whose reference
    trinucleotide is the one the mutation's channel requires, so gene,
    coordinate, reference base and signature channel all agree. If the gene is
    not in the coordinate table, or holds no position with the right context,
    the row keeps the coordinate it had.
    """
    if not real_coordinates:
        return lambda row, rng: None
    try:
        from app.ingest.context import (available_resources, load_resource,
                                        sample_position_with_context)
        from app.reference_tables import gene_coordinates
    except Exception:  # noqa: BLE001
        return lambda row, rng: None

    builds = sorted(available_resources())
    if not builds:
        return lambda row, rng: None
    resource = load_resource(builds[0])
    spans = gene_coordinates(builds[0]) if builds[0].startswith("GRCh") else {}
    if resource is None or not spans:
        return lambda row, rng: None

    import random as _random

    def place(row, rng):
        gene = str(row.get("Hugo_Symbol") or "").upper()
        span = spans.get(gene)
        ctx = str(row.get("CONTEXT") or "")
        if not span or len(ctx) != 3:
            return
        picker = rng if hasattr(rng, "randrange") else _random.Random(
            int(rng.integers(0, 2**31 - 1)))
        hit = sample_position_with_context(resource, ctx, picker,
                                           max_tries=2000, region=span)
        if hit is not None:
            row["Chromosome"], row["Start_Position"] = hit[0], hit[1]
            row["End_Position"] = hit[1]

    return place


def assign_genes(
    tumour: SyntheticTumour,
    *,
    seed: int | None = None,
    driver_genes: list[dict] | None = None,
    exclude_canonical: bool = False,
    background_pool: list[str] | None = None,
    passenger_fraction: float = 0.93,
    passenger_pool: list[str] | None = None,
    real_coordinates: bool = False,
) -> SyntheticTumour:
    """Label mutations with gene symbols.

    driver_genes lets a caller plant specific genes in specific clones, e.g.
    a resistance mutation that lives only in the low-CCF branch. With
    exclude_canonical, no mutation is placed in a top-10 canonical oncogene --
    that is what "lacking textbook hotspots" means.

    passenger_fraction is the share of mutations labelled with a gene outside
    any curated cancer pathway. The default of 0.93 reflects a real tumour
    exome: a few dozen mutations land in pathway genes and the rest are
    passengers. Setting it to 0 puts every mutation in a cancer gene, which
    flattens every pathway enrichment test and is not what real data looks
    like.
    """
    rng = np.random.default_rng(seed if seed is not None else tumour.seed + 104729)
    if not tumour.maf_rows:
        raise ValueError("call attach_clonal_structure() before assign_genes()")

    pool = list(background_pool or PATHWAY_TAIL)
    if not exclude_canonical:
        pool = pool + CANONICAL_DRIVERS
    passengers = list(passenger_pool or PASSENGER_POOL)

    place_in_gene = _gene_coordinate_placer(real_coordinates)

    for row in tumour.maf_rows:
        if passengers and rng.random() < passenger_fraction:
            row["Hugo_Symbol"] = str(rng.choice(passengers))
        else:
            row["Hugo_Symbol"] = str(rng.choice(pool))
        place_in_gene(row, rng)
        row["HGVSp_Short"] = (
            f"p.{rng.choice(AA)}{int(rng.integers(20, 900))}{rng.choice(AA)}"
        )
        row["Variant_Classification"] = str(rng.choice(
            ["Missense_Mutation"] * 7 + ["Nonsense_Mutation", "Splice_Site", "Silent"]
        ))

    for spec in driver_genes or []:
        gene = spec["gene"]
        clone = spec.get("clone", 0)
        protein = spec.get("protein_change", "")
        vclass = spec.get("variant_classification", "Missense_Mutation")
        candidates = [r for r in tumour.maf_rows if r["clone_id_truth"] == clone]
        if not candidates:
            continue
        row = candidates[int(rng.integers(0, len(candidates)))]
        row["Hugo_Symbol"] = gene
        row["Variant_Classification"] = vclass
        if protein:
            row["HGVSp_Short"] = protein

    return tumour


def write_maf(tumour: SyntheticTumour, path, include_truth: bool = False) -> None:
    cols = list(MAF_COLUMNS)
    if not include_truth:
        cols = [c for c in cols if c != "clone_id_truth"]
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write("#version 2.4\t\n")
        fh.write("\t".join(cols) + "\n")
        for row in tumour.maf_rows:
            fh.write("\t".join(str(row.get(c, "")) for c in cols) + "\n")


def write_vcf(tumour: SyntheticTumour, path) -> None:
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write("##fileformat=VCFv4.2\n")
        fh.write('##INFO=<ID=CONTEXT,Number=1,Type=String,Description="Trinucleotide context">\n')
        fh.write('##INFO=<ID=GENE,Number=1,Type=String,Description="Gene symbol">\n')
        fh.write('##INFO=<ID=TCN,Number=1,Type=Integer,Description="Total copy number">\n')
        fh.write('##FORMAT=<ID=AD,Number=R,Type=Integer,Description="Allelic depths">\n')
        fh.write('##FORMAT=<ID=AF,Number=1,Type=Float,Description="Allele fraction">\n')
        fh.write(f"#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\t{tumour.sample_id}\n")
        for row in sorted(tumour.maf_rows, key=lambda r: (r["Chromosome"], r["Start_Position"])):
            info = (f"CONTEXT={row['CONTEXT']};GENE={row['Hugo_Symbol']};"
                    f"TCN={row['total_cn']}")
            fh.write(
                f"{row['Chromosome']}\t{row['Start_Position']}\t.\t"
                f"{row['Reference_Allele']}\t{row['Tumor_Seq_Allele2']}\t.\tPASS\t"
                f"{info}\tAD:AF\t{row['t_ref_count']},{row['t_alt_count']}:"
                f"{row['tumor_vaf']}\n"
            )
