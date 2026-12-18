#!/usr/bin/env python3
"""THE reproducibility command.

    python run_eval.py                      everything, default settings
    python run_eval.py --input <file.maf>   also analyse a judge-supplied file

Runs every pass/fail gate in order, prints the headline numbers, writes the
machine-readable results to results/, and exits non-zero if any gate fails.
No network access at any point.
"""
from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO))

from app.config import SEED, SEEDS  # noqa: E402


def run(label: str, argv: list[str]) -> tuple[bool, str]:
    print("\n" + "=" * 74)
    print(f"  {label}")
    print("=" * 74, flush=True)
    t = time.perf_counter()
    proc = subprocess.run([sys.executable, *argv], cwd=REPO, text=True)
    dt = time.perf_counter() - t
    ok = proc.returncode == 0
    print(f"  -> {'PASS' if ok else 'FAIL'} in {dt:.1f}s", flush=True)
    return ok, f"{dt:.1f}s"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=None,
                    help="a judge-supplied .maf or .vcf to analyse as well")
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--quick", action="store_true",
                    help="smaller cohorts, for a fast smoke check")
    args = ap.parse_args()

    n_sig = 20 if args.quick else 100
    n_coh = 10 if args.quick else 40

    (REPO / "results").mkdir(exist_ok=True)

    print("NutriNex -- HackKumbh 2026 MED-03 reproducibility run")
    print(f"  python   : {platform.python_version()} on {platform.platform()}")
    print(f"  seed     : {args.seed}  (5-seed protocol: {list(SEEDS)})")
    print(f"  commit   : {_git_sha()}")
    print(f"  network  : not used")
    print(f"  cohort   : real TCGA (bundled) + simulated, both reported")

    stage_maf = REPO / "demo" / "stage_unseen.maf"
    if not stage_maf.exists():
        run("Regenerating the stage fixture",
            ["scripts/make_stage_maf.py", "--out", str(stage_maf),
             "--vcf-out", str(REPO / "demo" / "stage_unseen.vcf")])

    gates: dict[str, bool] = {}
    gates["Gate 1: signature recovery cosine >= 0.90"], _ = run(
        "GATE 1  COSMIC signature recovery on synthetic mixed tumours",
        ["scripts/harness_signatures.py", "--n", str(n_sig),
         "--json-out", "results/gate1_signature_recovery.json"])

    gates["Gate 2: beats the top-10 oncogene baseline (real TCGA cohort)"], _ = run(
        "GATE 2  beyond-single-gene benchmark, 1,600 real TCGA tumours",
        ["scripts/eval_baseline.py", "--cohort", "real",
         "--json-out", "results/gate2_baseline_comparison_real.json"])

    # The simulated cohort is kept and reported alongside the real one. It is
    # the only run where the true signature weights behind each sample are
    # known, so it is the only one that can show the benchmark is not rigged.
    run("GATE 2 (supporting)  the same benchmark on the simulated cohort",
        ["scripts/eval_baseline.py", "--cohort", "simulated",
         "--n-per-subtype", str(n_coh),
         "--json-out", "results/gate2_baseline_comparison_simulated.json"])

    gates["Gate 3 + 4: unseen .maf, zero ungrounded drug claims"], _ = run(
        "GATE 3 and 4  unseen .maf stage rehearsal and evidence grounding",
        ["scripts/score_stage.py", "--maf", str(stage_maf),
         "--seed", str(args.seed),
         "--json-out", "results/gate3_stage.json",
         "--result-out", "results/stage_analyze_response.json"])

    run("ABLATION  which feature block drives the lift (real cohort)",
        ["scripts/ablation.py", "--cohort", "real",
         "--json-out", "results/ablation_real.json"])

    run("ABLATION (supporting)  the same ablation on the simulated cohort",
        ["scripts/ablation.py", "--cohort", "simulated",
         "--n-per-subtype", str(n_coh),
         "--json-out", "results/ablation_simulated.json"])

    if args.input:
        path = Path(args.input)
        if not path.exists():
            print(f"\n  input file not found: {path}")
            return 2
        print("\n" + "=" * 74)
        print(f"  JUDGE INPUT  {path.name}")
        print("=" * 74, flush=True)
        from app.pipeline import AnalysisOptions, analyze
        t = time.perf_counter()
        result = analyze(path.read_text(encoding="utf-8"), path.name,
                         AnalysisOptions(seed=args.seed))
        dt = (time.perf_counter() - t) * 1000
        out = REPO / "results" / f"analysis_{path.stem}.json"
        json.dump(result, open(out, "w", encoding="utf-8"), indent=2)
        _print_summary(result, dt)
        print(f"\n  full JSON written to {out}")

    print("\n" + "=" * 74)
    print("  SUMMARY")
    print("=" * 74)
    for label, ok in gates.items():
        print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    all_ok = all(gates.values())
    print(f"\n  {'ALL GATES PASS' if all_ok else 'ONE OR MORE GATES FAILED'}")
    print(f"  machine-readable results in {REPO / 'results'}")
    return 0 if all_ok else 1


def _print_summary(result: dict, dt_ms: float) -> None:
    print(f"  variants           : {result['input']['n_variants']}")
    print(f"  format             : {result['input']['detected_format']}")
    print(f"  runtime            : {dt_ms:.0f} ms")
    print(f"\n  Signatures (reconstruction cosine "
          f"{result['signatures']['reconstruction_cosine_similarity']:.4f}):")
    for s in result["signatures"]["sbs"]:
        flag = ""
        if s["dna_repair_defect"]:
            flag = f"   <-- {s['dna_repair_defect']}"
        elif s["treatment_exposure"]:
            flag = f"   <-- prior {s['treatment_exposure']}"
        print(f"    {s['signature']:<9} {s['weight']:>6.1%}  "
              f"{s['proposed_etiology'][:46]:<46}{flag}")

    clonal = result["clonal_evolution"]
    if clonal:
        print(f"\n  Clonal architecture (purity {clonal['purity']:.2f}):")
        for c in clonal["clones"]:
            parent = "root" if c["parent"] is None else f"child of {c['parent']}"
            print(f"    clone {c['clone_id']}  {c['role']:<9} CCF {c['ccf']:.3f}  "
                  f"n={c['n_mutations']:<5} {parent}")
            if c["driver_genes"]:
                print(f"               drivers: {', '.join(c['driver_genes'])}")

    sig_paths = result["pathways"]["significant_pathways"]
    print(f"\n  Disrupted pathways (p <= 0.05): "
          f"{', '.join(sig_paths) if sig_paths else 'none'}")

    board = result["oncology_board"]
    print(f"\n  Grounded therapies ({board['n_ungrounded_claims']} ungrounded claims):")
    for g in board["supported_therapies"]:
        bio = ", ".join(b["biomarker"]["gene_or_signature"] for b in g["biomarkers"])
        print(f"    {g['drug']:<16} sensitivity  level {g['best_evidence_level']}  "
              f"via {bio}")
        for b in g["biomarkers"][:1]:
            print(f"                     {b['citation']['reference'][:72]}")
    for g in board["therapies_with_resistance_evidence"]:
        bio = ", ".join(b["biomarker"]["gene_or_signature"] for b in g["biomarkers"])
        print(f"    {g['drug']:<16} RESISTANCE   level {g['best_evidence_level']}  "
              f"via {bio}")
    if not board["supported_therapies"] and not board["therapies_with_resistance_evidence"]:
        print(f"    none. {board.get('no_evidence_notice', '')[:120]}")

    rot = result["therapy_rotation"]
    if rot.get("available") and rot.get("recommended_rotation"):
        r = rot["recommended_rotation"]
        print(f"\n  Therapy rotation   : {' -> '.join(r['schedule'])}")
        print(f"    resistance reached at cycle "
              f"{r['time_to_resistance_cycles'] or 'never (within the horizon)'}")

    if result["warnings"]:
        print("\n  Warnings:")
        for w in result["warnings"]:
            print(f"    - {w}")


def _git_sha() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO, text=True,
            capture_output=True, check=True,
        ).stdout.strip()[:12]
    except Exception:  # noqa: BLE001
        return "unknown"


if __name__ == "__main__":
    raise SystemExit(main())
