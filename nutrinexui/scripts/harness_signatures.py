#!/usr/bin/env python3
"""Gate 1 harness: recover COSMIC signature weights from synthetic mixed tumours.

Generates tumours by mixing known COSMIC signatures at known Dirichlet weights,
runs the decomposer, and reports cosine similarity between the true and the
recovered weight vectors.

    python scripts/harness_signatures.py --n 100 --seed 42
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from app.config import SEED, SEEDS
from app.signatures.catalog import load_fitting_catalog
from app.signatures.decompose import assign_signatures, cosine_similarity
from app.signatures.synth import generate_cohort


def run_one_seed(seed: int, n: int, n_mutations: int | None, verbose: bool) -> dict:
    catalog = load_fitting_catalog()
    tumours = generate_cohort(n, seed=seed, catalog=catalog, n_mutations=n_mutations)

    weight_cos, recon_cos, rows = [], [], []
    for t in tumours:
        fit = assign_signatures(t.counts, catalog)
        truth = t.true_weight_vector(catalog.signatures)
        wc = cosine_similarity(truth, fit.weight_vector)
        weight_cos.append(wc)
        recon_cos.append(fit.reconstruction_cosine)

        true_set = set(t.true_weights)
        found_set = set(fit.signatures)
        rows.append({
            "sample": t.sample_id,
            "n_mutations": t.n_mutations,
            "true": {k: round(v, 3) for k, v in sorted(t.true_weights.items())},
            "recovered": {k: round(v, 3) for k, v in fit.top(8)},
            "weight_cosine": round(wc, 4),
            "reconstruction_cosine": round(fit.reconstruction_cosine, 4),
            "recall": len(true_set & found_set) / len(true_set),
            "precision": len(true_set & found_set) / max(len(found_set), 1),
        })
        if verbose:
            flag = "  " if wc >= 0.90 else "!!"
            print(f"{flag} {t.sample_id} n={t.n_mutations:5d} "
                  f"weight_cos={wc:.4f} recon_cos={fit.reconstruction_cosine:.4f} "
                  f"true={sorted(true_set)} found={sorted(found_set)}")

    wc = np.asarray(weight_cos)
    return {
        "seed": seed,
        "n_tumours": n,
        "mean_weight_cosine": float(wc.mean()),
        "median_weight_cosine": float(np.median(wc)),
        "p10_weight_cosine": float(np.percentile(wc, 10)),
        "min_weight_cosine": float(wc.min()),
        "frac_above_0.90": float((wc >= 0.90).mean()),
        "mean_reconstruction_cosine": float(np.mean(recon_cos)),
        "mean_recall": float(np.mean([r["recall"] for r in rows])),
        "mean_precision": float(np.mean([r["precision"] for r in rows])),
        "rows": rows,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=100, help="tumours per seed")
    ap.add_argument("--seed", type=int, default=None, help="single seed (default: all 5)")
    ap.add_argument("--n-mutations", type=int, default=None,
                    help="fix the mutation burden instead of sampling it")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--json-out", type=str, default=None)
    args = ap.parse_args()

    seeds = [args.seed] if args.seed is not None else list(SEEDS)
    print(f"NutriNex signature-recovery harness")
    print(f"  catalogue : {load_fitting_catalog().name} "
          f"({len(load_fitting_catalog())} candidate signatures)")
    print(f"  seeds     : {seeds}  (config SEED={SEED})")
    print(f"  tumours   : {args.n} per seed")
    print()

    results = [run_one_seed(s, args.n, args.n_mutations, args.verbose) for s in seeds]
    for r in results:
        print(f"seed={r['seed']:>4}  mean_weight_cos={r['mean_weight_cosine']:.4f}  "
              f"median={r['median_weight_cosine']:.4f}  p10={r['p10_weight_cosine']:.4f}  "
              f">=0.90: {r['frac_above_0.90']*100:5.1f}%  "
              f"recon_cos={r['mean_reconstruction_cosine']:.4f}")

    means = [r["mean_weight_cosine"] for r in results]
    overall = {
        "seeds": seeds,
        "tumours_per_seed": args.n,
        "total_tumours": args.n * len(seeds),
        "mean_weight_cosine": float(np.mean(means)),
        "std_weight_cosine_across_seeds": float(np.std(means)),
        "mean_frac_above_0.90": float(np.mean([r["frac_above_0.90"] for r in results])),
        "mean_reconstruction_cosine": float(np.mean(
            [r["mean_reconstruction_cosine"] for r in results])),
        "mean_recall": float(np.mean([r["mean_recall"] for r in results])),
        "mean_precision": float(np.mean([r["mean_precision"] for r in results])),
        "gate_target": 0.90,
    }
    overall["gate_passed"] = overall["mean_weight_cosine"] >= 0.90

    print()
    print("=" * 64)
    print(f"GATE 1  signature weight cosine similarity")
    print(f"  mean across {overall['total_tumours']} tumours : "
          f"{overall['mean_weight_cosine']:.4f}")
    print(f"  std across seeds                 : "
          f"{overall['std_weight_cosine_across_seeds']:.4f}")
    print(f"  tumours at or above 0.90         : "
          f"{overall['mean_frac_above_0.90']*100:.1f}%")
    print(f"  mean reconstruction cosine       : "
          f"{overall['mean_reconstruction_cosine']:.4f}")
    print(f"  signature recall / precision     : "
          f"{overall['mean_recall']:.3f} / {overall['mean_precision']:.3f}")
    print(f"  target >= 0.90                   : "
          f"{'PASS' if overall['gate_passed'] else 'FAIL'}")
    print("=" * 64)

    if args.json_out:
        Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump({"overall": overall, "per_seed": results}, fh, indent=2)
        print(f"wrote {args.json_out}")

    return 0 if overall["gate_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
