#!/usr/bin/env python3
"""Ablation: which feature group drives the lift over the baseline?

Required by the handbook's EVAL_REPORT section 4. Same split protocol and the
same seeds as eval_baseline.py, varying only which feature block is supplied.

    python scripts/ablation.py --n-per-subtype 40
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from app.config import SEED, SEEDS
from app.predict.cohort import load_cohort
from app.predict.model import (
    FeatureSet, baseline_features, build_classifier, macro_auroc, nutrinex_features,
)
from scripts.eval_baseline import signatures_seen_in_training, split_cohort

BLOCKS = {
    "baseline_top10_genes_only": None,
    "signatures_only": ("sig:",),
    "pathways_only": ("pathway:",),
    "burden_only": ("log10_mutation_burden",),
    "signatures_plus_burden": ("sig:", "log10_mutation_burden"),
    "pathways_plus_burden": ("pathway:", "log10_mutation_burden"),
    "signatures_plus_pathways": ("sig:", "pathway:"),
    "full_model": ("sig:", "pathway:", "log10_mutation_burden"),
}


def subset(fs: FeatureSet, prefixes) -> FeatureSet:
    cols = [i for i, n in enumerate(fs.feature_names)
            if any(n.startswith(p) or n == p for p in prefixes)]
    return FeatureSet(X=fs.X[:, cols], y=fs.y, sample_ids=fs.sample_ids,
                      feature_names=[fs.feature_names[i] for i in cols],
                      classes=fs.classes)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-per-subtype", type=int, default=40)
    ap.add_argument("--cohort", choices=("auto", "real", "simulated"),
                    default="auto",
                    help="which cohort to evaluate on (default: real if bundled)")
    ap.add_argument("--json-out", type=str, default=None)
    args = ap.parse_args()

    samples, provenance = load_cohort(n_per_subtype=args.n_per_subtype, seed=SEED,
                                      source=args.cohort)
    n_classes = len({s.label for s in samples})
    print("NutriNex ablation (blind-split macro AUROC)")
    print(f"  cohort : {provenance}")
    print(f"  seeds  : {list(SEEDS)}\n")

    acc: dict[str, list[float]] = {k: [] for k in BLOCKS}
    for seed in SEEDS:
        train, dev, blind = split_cohort(samples, seed)
        wl = signatures_seen_in_training(train)
        full = {s: nutrinex_features(x, seed=seed, signature_whitelist=wl)
                for s, x in (("train", train), ("blind", blind))}
        base = {s: baseline_features(x) for s, x in (("train", train), ("blind", blind))}

        for name, prefixes in BLOCKS.items():
            if prefixes is None:
                ftr, fbl = base["train"], base["blind"]
            else:
                ftr, fbl = subset(full["train"], prefixes), subset(full["blind"], prefixes)
            if ftr.X.shape[1] == 0:
                acc[name].append(float("nan")); continue
            m = build_classifier(seed).fit(ftr.X, ftr.y)
            proba = m.predict_proba(fbl.X)
            aligned = np.zeros((proba.shape[0], n_classes))
            for col, cls in enumerate(m.named_steps["clf"].classes_):
                aligned[:, int(cls)] = proba[:, col]
            acc[name].append(macro_auroc(fbl.y, aligned, n_classes))

    base_mean = float(np.nanmean(acc["baseline_top10_genes_only"]))
    rows = []
    print(f"{'feature block':<32}{'AUROC':>9}{'sd':>8}{'vs baseline':>13}")
    for name in BLOCKS:
        v = np.asarray(acc[name], dtype=float)
        mean, sd = float(np.nanmean(v)), float(np.nanstd(v))
        rows.append({"block": name, "blind_auroc_mean": mean,
                     "blind_auroc_sd": sd, "delta_vs_baseline": mean - base_mean})
        print(f"{name:<32}{mean:>9.4f}{sd:>8.4f}{mean - base_mean:>+13.4f}")

    full_m = next(r for r in rows if r["block"] == "full_model")["blind_auroc_mean"]
    sig_m = next(r for r in rows if r["block"] == "signatures_plus_burden")["blind_auroc_mean"]
    pw_m = next(r for r in rows if r["block"] == "pathways_plus_burden")["blind_auroc_mean"]
    print()
    print(f"Dropping pathways from the full model costs {full_m - sig_m:+.4f} AUROC")
    print(f"Dropping signatures from the full model costs {full_m - pw_m:+.4f} AUROC")

    out = {"cohort_provenance": provenance, "seeds": list(SEEDS), "blocks": rows,
           "cost_of_dropping_pathways": full_m - sig_m,
           "cost_of_dropping_signatures": full_m - pw_m}
    if args.json_out:
        Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
        json.dump(out, open(args.json_out, "w", encoding="utf-8"), indent=2)
        print(f"wrote {args.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
