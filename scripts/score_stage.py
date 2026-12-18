#!/usr/bin/env python3
"""Gate 3 scorer: run the real pipeline on an unseen .maf and grade it.

Runs app.pipeline.analyze() -- the exact code path POST /analyze uses -- then
compares the answer against the truth file. The pipeline never sees the truth
file, so this is a genuine blind check rather than a self-report.

    python scripts/score_stage.py --maf demo/stage_unseen.maf
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import SEED
from app.pipeline import AnalysisOptions, analyze


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--maf", default="demo/stage_unseen.maf")
    ap.add_argument("--truth", default=None)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--json-out", default=None)
    ap.add_argument("--result-out", default=None,
                    help="also write the full /analyze response here")
    args = ap.parse_args()

    maf = Path(args.maf)
    truth_path = Path(args.truth) if args.truth else maf.with_suffix(".truth.json")
    truth = json.loads(truth_path.read_text(encoding="utf-8")) if truth_path.exists() else None

    text = maf.read_text(encoding="utf-8")
    result = analyze(text, maf.name, AnalysisOptions(seed=args.seed))

    if args.result_out:
        Path(args.result_out).parent.mkdir(parents=True, exist_ok=True)
        json.dump(result, open(args.result_out, "w", encoding="utf-8"), indent=2)

    sigs = {s["signature"]: s["weight"] for s in result["signatures"]["sbs"]}
    clonal = result["clonal_evolution"] or {}
    clones = clonal.get("clones", [])
    board = result["oncology_board"]

    print("=" * 72)
    print(f"GATE 3  unseen .maf stage rehearsal: {maf.name}")
    print("=" * 72)
    print(f"variants read            : {result['input']['n_variants']}")
    print(f"runtime                  : {result['timings_ms']['total_ms']:.0f} ms")
    print()

    checks: list[tuple[str, bool, str]] = []

    # ---- 1. no textbook hotspots in the input ----
    canonical = ["TP53", "KRAS", "EGFR", "PIK3CA", "BRAF", "APC", "PTEN",
                 "RB1", "NRAS", "IDH1"]
    hotspots_found = sorted({
        g for p in result["pathways"]["pathways"] for g in p["mutated_genes"]
    } & set(canonical))
    checks.append((
        "input genuinely lacks textbook hotspots",
        not hotspots_found,
        f"canonical genes mutated: {hotspots_found or 'none'}",
    ))

    # ---- 2. hidden DNA-repair signature recovered ----
    repair = [s for s in result["signatures"]["sbs"] if s["dna_repair_defect"]]
    hidden = truth["hidden_dna_repair_signature"] if truth else "SBS3"
    recovered = hidden in sigs
    detail = (
        f"{hidden} recovered at {sigs.get(hidden, 0):.1%}"
        + (f" (true {truth['hidden_signature_weight']:.1%})" if truth else "")
        if recovered else
        f"{hidden} NOT recovered; DNA-repair signatures found: "
        f"{[s['signature'] for s in repair] or 'none'}"
    )
    checks.append(("hidden DNA-repair signature recovered", recovered, detail))
    checks.append((
        "a DNA-repair deficiency is surfaced in headline findings",
        any(f["kind"] == "dna_repair_deficiency" for f in result["headline_findings"]),
        next((f["headline"] for f in result["headline_findings"]
              if f["kind"] == "dna_repair_deficiency"), "not surfaced"),
    ))

    # ---- 3. trunk/branch tree reconstructed ----
    trunk = [c for c in clones if c["role"] == "trunk"]
    branches = [c for c in clones if c["role"] != "trunk"]
    checks.append((
        "trunk/branch tree reconstructed",
        bool(trunk) and bool(branches),
        f"{len(clones)} clones: "
        + ", ".join(f"{c['role']} CCF {c['ccf']:.2f} (n={c['n_mutations']})" for c in clones),
    ))

    # ---- 4. low-CCF resistant branch found ----
    low = min(branches, key=lambda c: c["ccf"]) if branches else None
    true_ccf = truth["resistant_branch"]["true_ccf"] if truth else None
    found_low = low is not None and low["ccf"] <= 0.60
    ccf_err = abs(low["ccf"] - true_ccf) if (low and true_ccf is not None) else None
    checks.append((
        "low-CCF resistant branch clone found",
        found_low,
        (f"lowest branch CCF {low['ccf']:.3f}"
         + (f", true {true_ccf:.3f}, absolute error {ccf_err:.3f}" if ccf_err is not None else "")
         + f", {low['n_mutations']} mutations") if low else "no branch clone",
    ))

    if truth and low:
        expected = set(truth["resistant_branch"]["driver_genes"])
        got = set(low.get("genes", []))
        checks.append((
            "resistant-branch driver genes assigned to that clone",
            bool(expected & got),
            f"expected {sorted(expected)}, found in branch: {sorted(expected & got) or 'none'}",
        ))

    # ---- 5. zero ungrounded drug claims ----
    groups = board["supported_therapies"] + board["therapies_with_resistance_evidence"]
    named = [g["drug"] for g in groups]
    all_cited = all(
        (b["citation"]["pmid"] or b["citation"]["doi"])
        for g in groups for b in g["biomarkers"]
    )
    checks.append((
        "every named therapy carries a citation",
        all_cited,
        f"{len(named)} therapies named, each with a PMID or DOI"
        if named else "no therapy named (and none claimed)",
    ))
    checks.append(("ungrounded claim count is zero", board["n_ungrounded_claims"] == 0,
                   f"n_ungrounded_claims = {board['n_ungrounded_claims']}"))

    # ---- 6. therapy rotation produced ----
    rot = result["therapy_rotation"]
    checks.append((
        "therapy-rotation simulation produced a schedule",
        bool(rot.get("available")) and bool(rot.get("recommended_rotation")),
        (f"recommended {' -> '.join(rot['recommended_rotation']['schedule'])}, "
         f"resistance at cycle "
         f"{rot['recommended_rotation']['time_to_resistance_cycles'] or 'never'}")
        if rot.get("available") else rot.get("reason", "unavailable"),
    ))

    for label, ok, detail in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
        print(f"         {detail}")

    passed = sum(1 for _, ok, _ in checks if ok)
    print()
    print(f"  {passed}/{len(checks)} checks passed")
    print("=" * 72)

    if named:
        print("\nTherapies named, with their grounding:")
        for g in groups:
            bio = ", ".join(b["biomarker"]["gene_or_signature"] for b in g["biomarkers"])
            cites = sorted({b["citation"]["pmid"] or b["citation"]["doi"]
                            for b in g["biomarkers"]})
            print(f"  {g['drug']:<16} {g['direction']:<12} level "
                  f"{g['best_evidence_level']}  corroborated="
                  f"{str(g['signature_corroborated']):<5}  {bio}")
            print(f"                   citations: {', '.join(cites)}")
        if board["unconfirmed_gene_level_findings"]:
            print("\nGrounded but NOT recommended (no signature corroboration):")
            for u in board["unconfirmed_gene_level_findings"]:
                print(f"  {u['drug']:<16} {u['biomarker']['gene_or_signature']:<8} "
                      f"-- {u['signature_corroboration_detail'][:90]}")

    out = {
        "maf": str(maf),
        "seed": args.seed,
        "checks": [{"check": c, "passed": ok, "detail": d} for c, ok, d in checks],
        "n_passed": passed,
        "n_checks": len(checks),
        "all_passed": passed == len(checks),
        "recovered_signatures": sigs,
        "clones": clones,
        "therapies_named": named,
        "runtime_ms": result["timings_ms"]["total_ms"],
    }
    if args.json_out:
        Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
        json.dump(out, open(args.json_out, "w", encoding="utf-8"), indent=2)
        print(f"\nwrote {args.json_out}")

    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
