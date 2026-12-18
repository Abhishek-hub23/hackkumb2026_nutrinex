#!/usr/bin/env python3
"""The self-check agent: one command that decides whether the backend is sound.

It is not a test suite. A test suite checks that code does what the code was
written to do. This checks the three things a reviewer actually cares about,
end to end, against inputs the engine has never been tuned on:

  1. REAL DATA        Six genuine TCGA tumours, each labelled with the
                      aetiology published for it. Does the engine recover the
                      signature that aetiology is known to produce?
  2. ADMISSIONS       Files that are not valid input -- invented coordinates,
                      pooled cohorts, shredded rows, a spreadsheet of names.
                      Is each one rejected up front, with no reportable
                      number attached to it?
  3. GROUNDING        Across every file above, is there a single therapy claim
                      without a real evidence row and citation behind it?

Every case states its expectation before the run, so the agent can only pass
by meeting a claim made in advance.

    python scripts/check_agent.py              # bundled samples and fixtures
    python scripts/check_agent.py --dir PATH   # also sweep a directory
    python scripts/check_agent.py --json       # machine-readable report

Exit code 0 when every case passes, 1 otherwise.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
import traceback
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from app import samples as S  # noqa: E402
from app.config import SEED  # noqa: E402

DEMO_DIR = REPO / "demo"
from app.ingest.parse import IngestError  # noqa: E402
from app.pipeline import AnalysisOptions, analyze  # noqa: E402

OK, BAD = "PASS", "FAIL"


class Case:
    """One check, with its expectation fixed before the engine is run."""

    def __init__(self, group: str, name: str, expectation: str):
        self.group, self.name, self.expectation = group, name, expectation
        self.status = OK
        self.notes: list[str] = []
        self.detail: dict = {}

    def require(self, condition: bool, message: str) -> bool:
        if not condition:
            self.status = BAD
            self.notes.append(message)
        return bool(condition)

    def to_dict(self) -> dict:
        return {"group": self.group, "name": self.name,
                "expectation": self.expectation, "status": self.status,
                "notes": self.notes, **self.detail}


# ------------------------------------------------------------- 1. real data

def check_real_samples(opt: AnalysisOptions) -> list[Case]:
    cases = []
    for sid in S.ids():
        entry = S.get(sid) or {}
        exp = ", ".join(entry.get("expected_signatures") or [])
        c = Case("real_tumours", sid,
                 f"{entry.get('expected_etiology')} -> recovers one of {exp}")
        try:
            result = analyze(S.read(sid) or "", entry.get("file"), opt)
        except Exception as exc:  # noqa: BLE001
            c.status = BAD
            c.notes.append(f"raised {type(exc).__name__}: {exc}")
            cases.append(c)
            continue
        score = S.score_recovery(sid, result)
        q = result["input_quality"]
        c.detail = {
            "n_variants": result["input"]["n_variants"],
            "input_quality": q["status"],
            "observed_weights": score["observed_weights"],
            "top_fitted_signature": score["top_fitted_signature"],
            "reconstruction_cosine":
                result["signatures"]["reconstruction_cosine_similarity"],
            "citation": entry.get("citation"),
        }
        c.require(q["status"] != "rejected",
                  f"a real TCGA tumour was rejected as input: {q['verdict']}")
        c.require(score["recovered"],
                  f"expected signatures {exp} not recovered; "
                  f"observed {score['observed_weights']}")
        c.require(result["signatures"]["reportable"],
                  "signatures were not reportable on a real tumour")
        cases.append(c)
    return cases


# ------------------------------------------------------------ 2. admissions

def _bad_inputs(seed: int) -> list[tuple[str, str, str, str]]:
    """(name, filename, text, why it must be rejected)."""
    rng = random.Random(seed)
    hdr = ("Hugo_Symbol\tChromosome\tStart_Position\tEnd_Position\t"
           "Reference_Allele\tTumor_Seq_Allele2\tVariant_Classification\t"
           "t_ref_count\tt_alt_count\n")

    rows = []
    for i in range(80):
        chrom = rng.choice(["1", "2", "3", "7", "17"])
        pos = rng.randint(1_000_000, 120_000_000)
        ref = rng.choice("ACGT")
        alt = rng.choice([b for b in "ACGT" if b != ref])
        rows.append(f"GENE{i}\t{chrom}\t{pos}\t{pos}\t{ref}\t{alt}\t"
                    "Missense_Mutation\t70\t30")
    invented = hdr + "\n".join(rows) + "\n"

    pooled = ("Tumor_Sample_Barcode\t" + hdr + "\n".join(
        f"S{i % 25}\tTP53\t17\t7577121\t7577121\tG\tA\tMissense_Mutation\t70\t30"
        for i in range(150)) + "\n")

    shredded = hdr + "\n".join(
        ["GENE\t1\t\t\t\t\tMissense_Mutation\t1\t1"] * 90
        + ["TP53\t17\t7577121\t7577121\tG\tA\tMissense_Mutation\t70\t30"] * 10
    ) + "\n"

    spreadsheet = "name,age,city\nalice,30,delhi\nbob,41,mumbai\n"
    empty_table = hdr
    prose = ("This is a clinical note about a patient. It mentions TP53 and "
             "KRAS but is not a variant file.\n")

    return [
        ("invented_coordinates", "invented.maf", invented,
         "reference alleles do not match any human build"),
        ("pooled_cohort", "pooled.maf", pooled,
         "many tumours in one file cannot give a per-patient read-out"),
        ("shredded_rows", "shredded.maf", shredded,
         "most rows are unusable"),
        ("not_a_variant_file", "contacts.csv", spreadsheet,
         "no variant columns at all"),
        ("header_only", "empty.maf", empty_table,
         "no variant rows"),
        ("free_text", "note.txt", prose,
         "prose, not tabular variant data"),
    ]


def check_admissions(opt: AnalysisOptions) -> list[Case]:
    cases = []
    for name, filename, text, why in _bad_inputs(opt.seed):
        c = Case("admissions", name, f"must be rejected up front: {why}")
        try:
            result = analyze(text, filename, opt)
        except IngestError as exc:
            # Unreadable is a valid way to reject, as long as it is the
            # documented error and not a crash.
            c.detail = {"outcome": "IngestError", "message": str(exc)[:200]}
            cases.append(c)
            continue
        except Exception as exc:  # noqa: BLE001
            c.status = BAD
            c.notes.append(f"crashed instead of rejecting: "
                           f"{type(exc).__name__}: {exc}")
            cases.append(c)
            continue

        q = result["input_quality"]
        board = result["oncology_board"]
        c.detail = {
            "outcome": q["status"],
            "verdict": q["verdict"],
            "signatures_reportable": result["signatures"]["reportable"],
            "therapies_offered": len(board.get("supported_therapies") or []),
        }
        c.require(q["status"] == "rejected",
                  f"verdict was {q['status']!r}, expected 'rejected'")
        c.require(not result["signatures"]["reportable"],
                  "signature weights were still marked reportable")
        c.require(q["verdict"] == result["headline_findings"][0].get(
                      "headline", "").replace("File rejected: ", "")
                  or result["headline_findings"][0]["kind"] == "input_rejected",
                  "the rejection is not the first headline finding")
        c.require(not (board.get("supported_therapies") or []),
                  "therapies were offered on a rejected file")
        cases.append(c)
    return cases


# -------------------------------------------------------------- 3. grounding

def check_grounding(opt: AnalysisOptions, extra: list[Path]) -> list[Case]:
    files: list[tuple[str, str, str]] = []
    for sid in S.ids():
        files.append((f"sample:{sid}", S.get(sid)["file"], S.read(sid) or ""))
    for p in sorted(DEMO_DIR.glob("*.maf")) + sorted(DEMO_DIR.glob("*.vcf")):
        files.append((f"demo:{p.name}", p.name,
                      p.read_text(encoding="utf-8", errors="replace")))
    for p in extra:
        files.append((f"file:{p.name}", p.name,
                      p.read_text(encoding="utf-8", errors="replace")))

    cases = []
    for label, filename, text in files:
        c = Case("grounding", label,
                 "every therapy carries a real evidence row and a citation")
        try:
            result = analyze(text, filename, opt)
        except IngestError as exc:
            c.detail = {"outcome": "IngestError", "message": str(exc)[:160]}
            cases.append(c)
            continue
        except Exception as exc:  # noqa: BLE001
            c.status = BAD
            c.notes.append(f"crashed: {type(exc).__name__}: {exc}")
            c.detail = {"traceback": traceback.format_exc()[-800:]}
            cases.append(c)
            continue

        board = result["oncology_board"]
        therapies = ((board.get("supported_therapies") or [])
                     + (board.get("therapies_with_resistance_evidence") or []))
        # A therapy is grounded only if every biomarker that put it on the
        # board carries a citation of its own. Checking the therapy entry
        # alone would pass a drug whose supporting rows have no source.
        def _grounded(entry: dict) -> bool:
            rows = entry.get("biomarkers") or []
            if not rows:
                return False
            for row in rows:
                cite = row.get("citation") or {}
                if not (cite.get("reference") or cite.get("pmid")
                        or cite.get("url") or cite.get("source_database")):
                    return False
            return True

        ungrounded = [t for t in therapies if not _grounded(t)]
        c.detail = {
            "n_variants": result["input"]["n_variants"],
            "input_quality": result["input_quality"]["status"],
            "n_therapies": len(therapies),
            "n_ungrounded": len(ungrounded),
        }
        c.require(not ungrounded,
                  f"{len(ungrounded)} therapy claim(s) with no citation: "
                  + ", ".join(sorted(t.get("drug", "?") for t in ungrounded)))
        reported = board.get("n_ungrounded_claims")
        if reported is not None:
            c.require(reported == 0,
                      f"the service reports {reported} ungrounded claims")
        cases.append(c)
    return cases


# ------------------------------------------------------------------- report

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", help="extra directory of .maf/.vcf files to sweep")
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--json", action="store_true", help="emit JSON only")
    ap.add_argument("--out", help="also write the JSON report here")
    args = ap.parse_args()

    extra: list[Path] = []
    if args.dir:
        root = Path(args.dir)
        for pattern in ("*.maf", "*.vcf", "*.txt", "*.tsv"):
            extra.extend(sorted(root.rglob(pattern)))

    # Bootstrap and permutations cost time and change nothing these checks
    # look at, so they are turned down rather than off: the code paths still
    # run, which is the point of an end-to-end check.
    opt = AnalysisOptions(seed=args.seed, bootstrap=5, pathway_permutations=50)

    t0 = time.perf_counter()
    cases: list[Case] = []
    cases += check_real_samples(opt)
    cases += check_admissions(opt)
    cases += check_grounding(opt, extra)
    elapsed = time.perf_counter() - t0

    failed = [c for c in cases if c.status == BAD]
    report = {
        "seed": args.seed,
        "n_cases": len(cases),
        "n_failed": len(failed),
        "verdict": "PASS" if not failed else "FAIL",
        "elapsed_s": round(elapsed, 1),
        "cases": [c.to_dict() for c in cases],
    }
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=2) + "\n")

    if args.json:
        print(json.dumps(report, indent=2))
        return 0 if not failed else 1

    group = None
    for c in cases:
        if c.group != group:
            group = c.group
            print(f"\n== {group.replace('_', ' ')} "
                  + "=" * max(0, 58 - len(group)))
        mark = "ok  " if c.status == OK else "FAIL"
        print(f"  [{mark}] {c.name}")
        print(f"         expected: {c.expectation}")
        for k, v in c.detail.items():
            if k != "traceback":
                print(f"         {k}: {v}")
        for note in c.notes:
            print(f"         !! {note}")
    print(f"\n{report['verdict']}: {len(cases) - len(failed)} of {len(cases)} "
          f"checks passed in {elapsed:.1f}s")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
