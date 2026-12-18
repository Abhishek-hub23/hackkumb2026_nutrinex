#!/usr/bin/env python3
"""Build the stage-day rehearsal input for gate 3.

The track's live test is an unseen .maf that:
  - lacks textbook hotspots (no mutation in any canonical top-10 oncogene)
  - carries a hidden DNA-repair signature (SBS3-like)
  - carries a low-VAF resistant branch clone

This script writes such a file, plus a truth JSON the grader compares against.
It is a TEST FIXTURE GENERATOR. Nothing in app/ imports it, and the analysis
path has no branch that recognises its output -- scripts/score_stage.py proves
that by checking the recovered answer against the truth file after the fact.

    python scripts/make_stage_maf.py --out demo/stage_unseen.maf --seed 20261219
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from app.signatures.catalog import load_fitting_catalog
from app.signatures.synth import (
    PATHWAY_TAIL,
    assign_genes,
    attach_clonal_structure,
    generate_tumour,
    write_maf,
    write_vcf,
)

# Background signatures present in nearly every tumour. The hidden SBS3 has to
# be recovered from inside this mixture, not from a clean profile.
BACKGROUND = ["SBS1", "SBS5", "SBS40a", "SBS18"]

# Genes placed only in the low-CCF branch: a BRCA2 reversion, which the bundled
# evidence table ties to acquired PARP-inhibitor and platinum resistance.
BRANCH_DRIVERS = [
    {"gene": "BRCA2", "clone": 2, "protein_change": "p.N1784fs*3",
     "variant_classification": "Frame_Shift_Del"},
    {"gene": "ATM", "clone": 2, "protein_change": "p.R2832C",
     "variant_classification": "Missense_Mutation"},
]
# Trunk drivers: DNA-repair genes, but deliberately none of the canonical ten.
TRUNK_DRIVERS = [
    {"gene": "PALB2", "clone": 0, "protein_change": "p.Y1183*",
     "variant_classification": "Nonsense_Mutation"},
    {"gene": "RAD51C", "clone": 0, "protein_change": "p.L138F",
     "variant_classification": "Missense_Mutation"},
    {"gene": "FANCD2", "clone": 0, "protein_change": "p.R1279*",
     "variant_classification": "Nonsense_Mutation"},
    {"gene": "BARD1", "clone": 0, "protein_change": "p.Q564*",
     "variant_classification": "Nonsense_Mutation"},
    {"gene": "CHEK2", "clone": 1, "protein_change": "p.I157T",
     "variant_classification": "Missense_Mutation"},
]

# Gene focus presets. The non-passenger mutations concentrate in the machinery
# that matches the tumour's biology -- an MMR-deficient tumour hits the
# mismatch-repair genes, not the Fanconi pathway. Using one pool for every
# tumour would make every demo report the same pathways, which is both wrong
# and obvious to anyone reading it.
GENE_FOCUS = {
    "hr": [
        "BRCA1", "BRCA2", "PALB2", "RAD51", "RAD51B", "RAD51C", "RAD51D",
        "RAD52", "RAD54L", "BARD1", "BRIP1", "ABRAXAS1", "XRCC2", "XRCC3",
        "MRE11", "RAD50", "NBN", "RBBP8", "BLM", "WRN",
        "FANCA", "FANCB", "FANCC", "FANCD2", "FANCE", "FANCF", "FANCG",
        "FANCI", "FANCL", "FANCM", "SLX4", "UBE2T", "ERCC4",
        "ATM", "ATR", "CHEK1", "CHEK2", "TOPBP1", "CLSPN",
    ],
    "mmr": [
        "MLH1", "MLH3", "MSH2", "MSH3", "MSH6", "PMS1", "PMS2", "EPCAM",
        "EXO1", "RFC1", "PCNA", "LIG1", "POLD1",
        "FBXW7", "ARID1A", "KMT2D", "TGFBR2", "SMAD4", "RNF43", "AXIN2",
    ],
    "pole": [
        "POLE", "POLD1", "PCNA", "RAD18", "UBE2A", "POLH", "POLI", "POLK",
        "REV1", "REV3L", "PRIMPOL",
        "ARID1A", "ARID1B", "KMT2D", "PIK3R1", "CTNNB1",
    ],
    "ber": [
        "OGG1", "MUTYH", "NTHL1", "APEX1", "XRCC1", "LIG3", "POLB", "PARP1",
        "PARP2", "UNG", "SMUG1", "MBD4", "TDG", "NEIL1", "NEIL2", "NEIL3",
    ],
}

# Which focus goes with which hidden signature, so --gene-focus auto does the
# biologically consistent thing without the caller having to think about it.
SIGNATURE_FOCUS = {
    "SBS3": "hr",
    "SBS6": "mmr", "SBS14": "mmr", "SBS15": "mmr", "SBS20": "mmr",
    "SBS21": "mmr", "SBS26": "mmr", "SBS44": "mmr",
    "SBS10a": "pole", "SBS10b": "pole", "SBS10c": "pole", "SBS10d": "pole",
    "SBS30": "ber", "SBS36": "ber",
}

# Branch drivers per focus: the resistance allele that fits that biology.
BRANCH_DRIVERS_BY_FOCUS = {
    "hr": BRANCH_DRIVERS,
    "mmr": [
        {"gene": "MSH6", "clone": 2, "protein_change": "p.F1088fs*5",
         "variant_classification": "Frame_Shift_Del"},
        {"gene": "MLH1", "clone": 2, "protein_change": "p.R217C",
         "variant_classification": "Missense_Mutation"},
    ],
    "pole": [
        {"gene": "POLE", "clone": 2, "protein_change": "p.P286R",
         "variant_classification": "Missense_Mutation"},
        {"gene": "POLD1", "clone": 2, "protein_change": "p.S478N",
         "variant_classification": "Missense_Mutation"},
    ],
    "ber": [
        {"gene": "MUTYH", "clone": 2, "protein_change": "p.Y179C",
         "variant_classification": "Missense_Mutation"},
    ],
}
TRUNK_DRIVERS_BY_FOCUS = {
    "hr": TRUNK_DRIVERS,
    "mmr": [
        {"gene": "MLH1", "clone": 0, "protein_change": "p.Q701*",
         "variant_classification": "Nonsense_Mutation"},
        {"gene": "MSH2", "clone": 0, "protein_change": "p.R680*",
         "variant_classification": "Nonsense_Mutation"},
        {"gene": "PMS2", "clone": 1, "protein_change": "p.R563*",
         "variant_classification": "Nonsense_Mutation"},
    ],
    "pole": [
        {"gene": "POLE", "clone": 0, "protein_change": "p.V411L",
         "variant_classification": "Missense_Mutation"},
        {"gene": "ARID1A", "clone": 0, "protein_change": "p.Q1334*",
         "variant_classification": "Nonsense_Mutation"},
    ],
    "ber": [
        {"gene": "MUTYH", "clone": 0, "protein_change": "p.G396D",
         "variant_classification": "Missense_Mutation"},
        {"gene": "NTHL1", "clone": 0, "protein_change": "p.Q90*",
         "variant_classification": "Nonsense_Mutation"},
    ],
}

# Genes that must never appear: the baseline's textbook hotspots.
FORBIDDEN = ["TP53", "KRAS", "EGFR", "PIK3CA", "BRAF", "APC", "PTEN",
             "RB1", "NRAS", "IDH1"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="demo/stage_unseen.maf")
    ap.add_argument("--truth-out", default=None)
    ap.add_argument("--vcf-out", default=None)
    ap.add_argument("--synthetic-coordinates", action="store_true",
                    help="place mutations at made-up coordinates instead of real ones")
    ap.add_argument("--seed", type=int, default=20261219)
    ap.add_argument("--n-mutations", type=int, default=2400)
    ap.add_argument("--hidden-signature", default="SBS3")
    ap.add_argument("--branch-ccf", type=float, default=0.11)
    ap.add_argument("--depth", type=int, default=140)
    ap.add_argument("--gene-focus", default="auto",
                    choices=["auto", *GENE_FOCUS],
                    help="which repair machinery the non-passenger mutations hit")
    args = ap.parse_args()

    focus = (SIGNATURE_FOCUS.get(args.hidden_signature, "hr")
             if args.gene_focus == "auto" else args.gene_focus)

    catalog = load_fitting_catalog()
    rng = np.random.default_rng(args.seed)

    pool = [s for s in BACKGROUND + [args.hidden_signature] if s in catalog.signatures]
    tumour = generate_tumour(
        seed=args.seed,
        catalog=catalog,
        signature_pool=pool,
        force_signatures=[args.hidden_signature],
        n_signatures=len(pool),
        n_mutations=args.n_mutations,
        min_weight=0.08,
        sample_id="STAGE-UNSEEN-01",
    )

    # Three populations: a dominant trunk, an intermediate subclone, and the
    # low-CCF resistant branch the engine has to find.
    attach_clonal_structure(
        tumour,
        seed=args.seed + 1,
        clone_ccfs=[1.0, 0.52, args.branch_ccf],
        clone_fractions=[0.62, 0.27, 0.11],
        mean_depth=args.depth,
        purity=0.78,
    )

    # The non-passenger mutations concentrate in the machinery that matches
    # this tumour's biology. Spreading them evenly across every cancer gene
    # would leave no pathway enriched relative to any other, and the
    # aggregator would correctly report nothing -- the signal has to be real
    # to be found.
    repair_focus = [g for g in GENE_FOCUS[focus] if g not in FORBIDDEN]
    trunk_drivers = TRUNK_DRIVERS_BY_FOCUS[focus]
    branch_drivers = BRANCH_DRIVERS_BY_FOCUS[focus]
    assign_genes(
        tumour,
        seed=args.seed + 2,
        driver_genes=trunk_drivers + branch_drivers,
        exclude_canonical=True,
        background_pool=repair_focus,
        passenger_fraction=0.94,
        # Put every mutation at a genuine coordinate inside the gene it is
        # labelled with, so the fixture behaves exactly like a real file --
        # including through the path that reads context from the reference
        # when a file carries no CONTEXT column.
        real_coordinates=not args.synthetic_coordinates,
    )

    present = {r["Hugo_Symbol"] for r in tumour.maf_rows}
    leaked = sorted(present & set(FORBIDDEN))
    if leaked:
        raise SystemExit(f"stage file leaked a canonical hotspot: {leaked}")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    write_maf(tumour, out, include_truth=False)

    if args.vcf_out:
        vout = Path(args.vcf_out)
        vout.parent.mkdir(parents=True, exist_ok=True)
        write_vcf(tumour, vout)

    branch_vafs = [r["tumor_vaf"] for r in tumour.maf_rows if r["clone_id_truth"] == 2]
    truth = {
        "sample_id": tumour.sample_id,
        "seed": args.seed,
        "file": str(out),
        "n_mutations": len(tumour.maf_rows),
        "true_signature_weights": {k: round(v, 4) for k, v in sorted(tumour.true_weights.items())},
        "hidden_dna_repair_signature": args.hidden_signature,
        "hidden_signature_weight": round(tumour.true_weights.get(args.hidden_signature, 0.0), 4),
        "true_clones": tumour.clones,
        "resistant_branch": {
            "clone_index": 2,
            "true_ccf": args.branch_ccf,
            "n_mutations": len(branch_vafs),
            "median_vaf": round(float(np.median(branch_vafs)), 4) if branch_vafs else None,
            "driver_genes": [d["gene"] for d in branch_drivers],
        },
        "gene_focus": focus,
        "trunk_driver_genes": [d["gene"] for d in trunk_drivers],
        "canonical_hotspots_present": [],
        "note": (
            "Ground truth for scripts/score_stage.py. The analysis pipeline "
            "never reads this file."
        ),
    }
    truth_path = Path(args.truth_out) if args.truth_out else out.with_suffix(".truth.json")
    json.dump(truth, open(truth_path, "w", encoding="utf-8"), indent=2)

    print(f"wrote {out}  ({len(tumour.maf_rows)} mutations)")
    print(f"wrote {truth_path}")
    print(f"  hidden signature    : {args.hidden_signature} at "
          f"{truth['hidden_signature_weight']:.1%} of burden")
    print(f"  resistant branch    : CCF {args.branch_ccf}, "
          f"{len(branch_vafs)} mutations, median VAF {truth['resistant_branch']['median_vaf']}")
    print(f"  gene focus          : {focus}")
    print(f"  canonical hotspots  : none (verified against {len(FORBIDDEN)} genes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
