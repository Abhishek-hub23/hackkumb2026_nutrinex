#!/usr/bin/env python3
"""External validation: do the real TCGA cohorts carry the signatures they should?

Gate 1 measures signature recovery against synthetic tumours whose true
weights we chose. That proves the unmixing maths, not that it recovers real
biology. This script runs the same decomposition over the 1,600 real TCGA
tumours and asks a question with a published answer: does each cancer type
come out carrying the aetiology it is known for?

    python scripts/validate_real_signatures.py --json-out results/real_signature_validation.json
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from app.predict.cohort import load_cohort
from app.signatures.catalog import load_fitting_catalog
from app.signatures.decompose import assign_signatures
from app.signatures.extract import extract_sbs96

# What the published literature says each cohort should be dominated by.
# Written down before the numbers were looked at.
EXPECTED = {
    "SKCM_melanoma": (["SBS7a", "SBS7b", "SBS7c", "SBS7d"], "UV light"),
    "LUAD_lung_adeno": (["SBS4"], "tobacco smoking"),
    "LUSC_lung_squamous": (["SBS4"], "tobacco smoking"),
    "COADREAD_colorectal": (["SBS6", "SBS15", "SBS20", "SBS21", "SBS26", "SBS44",
                             "SBS10a", "SBS10b"], "mismatch repair / POLE"),
    "UCEC_endometrial": (["SBS6", "SBS14", "SBS15", "SBS20", "SBS21", "SBS26",
                          "SBS44", "SBS10a", "SBS10b"], "mismatch repair / POLE"),
    "BLCA_bladder": (["SBS2", "SBS13"], "APOBEC"),
    "BRCA_breast": (["SBS2", "SBS13", "SBS3"], "APOBEC and HRD"),
    "OV_ovarian": (["SBS3"], "homologous recombination deficiency"),
}

MIN_MUTATIONS = 30      # below this the fit is not identifiable
PRESENT_AT = 0.10       # weight at which we call a signature present


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json-out", default=None)
    args = ap.parse_args()

    samples, provenance = load_cohort(source="real")
    catalog = load_fitting_catalog()
    print("Real-cohort signature validation")
    print(f"  cohort : {provenance}\n")

    weights: dict[str, list[dict]] = defaultdict(list)
    for s in samples:
        profile = extract_sbs96(s.variant_set)
        if profile.total < MIN_MUTATIONS:
            continue
        fit = assign_signatures(profile.counts, catalog, resolution=profile.resolution)
        weights[s.label].append(fit.weights)

    rows = []
    print(f"{'cancer type':24s}{'n':>5}{'expected aetiology':>34}"
          f"{'% carrying it':>15}{'mean weight':>13}")
    for label in sorted(weights):
        expected, name = EXPECTED[label]
        fits = weights[label]
        carried = [max((w.get(e, 0.0) for e in expected), default=0.0) for w in fits]
        total = [sum(w.get(e, 0.0) for e in expected) for w in fits]
        frac = float(np.mean([c >= PRESENT_AT for c in carried]))
        mean_w = float(np.mean(total))
        rows.append({"label": label, "n": len(fits), "expected": expected,
                     "aetiology": name, "fraction_carrying": round(frac, 4),
                     "mean_total_weight": round(mean_w, 4)})
        print(f"{label:24s}{len(fits):>5}{name:>34}{frac:>14.0%}{mean_w:>13.3f}")

    overall = float(np.mean([r["fraction_carrying"] for r in rows]))
    print(f"\n  cohorts where the expected aetiology is the majority call: "
          f"{sum(r['fraction_carrying'] >= 0.5 for r in rows)}/{len(rows)}")
    print(f"  mean fraction of tumours carrying their expected signature: {overall:.0%}")

    if args.json_out:
        Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
        json.dump({"provenance": provenance, "present_at_weight": PRESENT_AT,
                   "min_mutations": MIN_MUTATIONS, "cohorts": rows,
                   "mean_fraction_carrying": round(overall, 4)},
                  open(args.json_out, "w"), indent=2)
        print(f"  wrote {args.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
