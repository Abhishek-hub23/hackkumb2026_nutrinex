#!/usr/bin/env python3
"""Gate 2 harness: beat the naive top-10 canonical oncogene baseline.

Split hygiene, which the handbook's anti-gaming rules require:
  - the cohort is split ONCE into train / dev / blind, stratified by subtype
  - the signature feature columns are fixed from the TRAIN split only
  - no threshold, no hyperparameter and no feature choice ever looks at blind
  - the headline number is blind-split macro AUROC, averaged over 5 seeds

    python scripts/eval_baseline.py --n-per-subtype 40
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from app.config import SEED, SEEDS
from app.predict.cohort import SUBTYPE_NAMES, load_cohort
from app.predict.model import (
    CANONICAL_TOP10,
    baseline_features,
    build_classifier,
    macro_auroc,
    nutrinex_features,
)
from app.signatures.catalog import load_fitting_catalog
from app.signatures.decompose import assign_signatures
from app.signatures.extract import extract_sbs96


def split_cohort(samples, seed: int):
    """Stratified 60 / 20 / 20 train / dev / blind split."""
    from sklearn.model_selection import train_test_split

    y = [s.label for s in samples]
    idx = np.arange(len(samples))
    tr, rest = train_test_split(idx, test_size=0.40, random_state=seed, stratify=y)
    rest_y = [y[i] for i in rest]
    dev, blind = train_test_split(rest, test_size=0.50, random_state=seed, stratify=rest_y)
    pick = lambda ii: [samples[i] for i in ii]
    return pick(tr), pick(dev), pick(blind)


def signatures_seen_in_training(train_samples) -> list[str]:
    """Signature feature columns, fixed from the training split alone."""
    catalog = load_fitting_catalog()
    seen: set[str] = set()
    for s in train_samples:
        profile = extract_sbs96(s.variant_set)
        fit = assign_signatures(profile.counts, catalog, resolution=profile.resolution)
        seen.update(fit.signatures)
    return sorted(seen)


def run_arm(name, feats_train, feats_dev, feats_blind, seed, n_classes):
    model = build_classifier(seed)
    model.fit(feats_train.X, feats_train.y)
    out = {"arm": name}
    for split, fs in (("dev", feats_dev), ("blind", feats_blind)):
        proba = model.predict_proba(fs.X)
        # Align probability columns to the global class list.
        full = np.zeros((proba.shape[0], n_classes))
        for col, cls in enumerate(model.named_steps["clf"].classes_):
            full[:, int(cls)] = proba[:, col]
        pred = full.argmax(axis=1)
        out[f"{split}_auroc"] = macro_auroc(fs.y, full, n_classes)
        out[f"{split}_accuracy"] = float((pred == fs.y).mean())
        out[f"{split}_balanced_accuracy"] = _balanced_accuracy(fs.y, pred, n_classes)
    out["n_features"] = feats_train.X.shape[1]
    return out


def _balanced_accuracy(y, pred, n_classes) -> float:
    recalls = []
    for k in range(n_classes):
        m = y == k
        if m.sum():
            recalls.append(float((pred[m] == k).mean()))
    return float(np.mean(recalls)) if recalls else float("nan")


def run_one_seed(samples, seed: int, verbose: bool) -> dict:
    train, dev, blind = split_cohort(samples, seed)
    classes = sorted({s.label for s in samples})
    n_classes = len(classes)

    whitelist = signatures_seen_in_training(train)

    base = {
        "train": baseline_features(train),
        "dev": baseline_features(dev),
        "blind": baseline_features(blind),
    }
    ours = {
        "train": nutrinex_features(train, seed=seed, signature_whitelist=whitelist),
        "dev": nutrinex_features(dev, seed=seed, signature_whitelist=whitelist),
        "blind": nutrinex_features(blind, seed=seed, signature_whitelist=whitelist),
    }

    r_base = run_arm("top10_oncogene_baseline", base["train"], base["dev"],
                     base["blind"], seed, n_classes)
    r_ours = run_arm("nutrinex_signature_plus_pathway", ours["train"], ours["dev"],
                     ours["blind"], seed, n_classes)

    if verbose:
        print(f"  seed={seed}  n_train={len(train)} n_dev={len(dev)} n_blind={len(blind)}"
              f"  signature columns from train: {len(whitelist)}")

    return {
        "seed": seed,
        "n_train": len(train), "n_dev": len(dev), "n_blind": len(blind),
        "signature_columns_from_train": whitelist,
        "baseline": r_base,
        "nutrinex": r_ours,
        "blind_auroc_delta": r_ours["blind_auroc"] - r_base["blind_auroc"],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-per-subtype", type=int, default=40)
    ap.add_argument("--cohort", choices=("auto", "real", "simulated"),
                    default="auto",
                    help="which cohort to evaluate on (default: real if bundled)")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--json-out", type=str, default=None)
    args = ap.parse_args()

    seeds = [args.seed] if args.seed is not None else list(SEEDS)

    samples, provenance = load_cohort(n_per_subtype=args.n_per_subtype, seed=SEED,
                                      source=args.cohort)
    print("NutriNex beyond-single-gene benchmark (gate 2)")
    print(f"  cohort    : {provenance}")
    print(f"  subtypes  : {sorted({s.label for s in samples})}")
    print(f"  baseline  : presence/absence of {CANONICAL_TOP10}")
    print(f"  split     : stratified 60/20/20 train/dev/blind, "
          f"signature columns fixed from train only")
    print(f"  seeds     : {seeds}")
    print()

    results = [run_one_seed(samples, s, args.verbose) for s in seeds]

    print(f"{'seed':>6}{'base dev':>10}{'base blind':>12}"
          f"{'ours dev':>10}{'ours blind':>12}{'delta':>9}")
    for r in results:
        print(f"{r['seed']:>6}"
              f"{r['baseline']['dev_auroc']:>10.4f}"
              f"{r['baseline']['blind_auroc']:>12.4f}"
              f"{r['nutrinex']['dev_auroc']:>10.4f}"
              f"{r['nutrinex']['blind_auroc']:>12.4f}"
              f"{r['blind_auroc_delta']:>+9.4f}")

    base_blind = np.array([r["baseline"]["blind_auroc"] for r in results])
    ours_blind = np.array([r["nutrinex"]["blind_auroc"] for r in results])
    base_bacc = np.array([r["baseline"]["blind_balanced_accuracy"] for r in results])
    ours_bacc = np.array([r["nutrinex"]["blind_balanced_accuracy"] for r in results])

    overall = {
        "cohort_provenance": provenance,
        "seeds": seeds,
        "baseline_blind_auroc_mean": float(base_blind.mean()),
        "baseline_blind_auroc_std": float(base_blind.std()),
        "nutrinex_blind_auroc_mean": float(ours_blind.mean()),
        "nutrinex_blind_auroc_std": float(ours_blind.std()),
        "blind_auroc_delta_mean": float((ours_blind - base_blind).mean()),
        "baseline_blind_balanced_accuracy_mean": float(base_bacc.mean()),
        "nutrinex_blind_balanced_accuracy_mean": float(ours_bacc.mean()),
        "wins": int((ours_blind > base_blind).sum()),
        "n_seeds": len(seeds),
    }
    overall["gate_passed"] = bool(
        overall["nutrinex_blind_auroc_mean"] > overall["baseline_blind_auroc_mean"]
        and overall["wins"] == overall["n_seeds"]
    )

    print()
    print("=" * 70)
    print("GATE 2  blind-split macro AUROC (one-vs-rest), mean over seeds")
    print(f"  top-10 oncogene baseline      : {overall['baseline_blind_auroc_mean']:.4f} "
          f"(sd {overall['baseline_blind_auroc_std']:.4f})")
    print(f"  NutriNex signature + pathway  : {overall['nutrinex_blind_auroc_mean']:.4f} "
          f"(sd {overall['nutrinex_blind_auroc_std']:.4f})")
    print(f"  lift                          : "
          f"{overall['blind_auroc_delta_mean']:+.4f}")
    print(f"  balanced accuracy             : "
          f"{overall['baseline_blind_balanced_accuracy_mean']:.4f} -> "
          f"{overall['nutrinex_blind_balanced_accuracy_mean']:.4f}")
    print(f"  seeds won                     : {overall['wins']}/{overall['n_seeds']}")
    print(f"  beats baseline                : "
          f"{'PASS' if overall['gate_passed'] else 'FAIL'}")
    print("=" * 70)

    if args.json_out:
        Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump({"overall": overall, "per_seed": results}, fh, indent=2)
        print(f"wrote {args.json_out}")

    return 0 if overall["gate_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
