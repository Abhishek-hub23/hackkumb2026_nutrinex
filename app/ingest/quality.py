"""An up-front verdict on whether a file is usable input at all.

The engine degrades gracefully: a file with no VAFs still gets signatures, a
file with no context still gets a 6-channel fit. That is the right behaviour
for a partly usable file, but on its own it has a bad failure mode. Feed in
something that is not a somatic variant file and the response still carries a
cosine similarity, a signature ranking and a clone count, with the real story
buried six lines down in `warnings`. A number on the screen reads as a result
whatever the small print says.

So every response now opens with one verdict, decided before any of that is
believed:

    ok        the file is what it claims to be and the answer stands
    degraded  real data, but something is missing and part of the answer is
              withheld; what remains is still trustworthy
    rejected  this is not usable input. No signature result is reportable,
              and the response says so in the first field rather than the
              last.

Each check carries its own number and threshold so the verdict can be argued
with rather than taken on faith.
"""
from __future__ import annotations

from app.config import (
    MAX_UNUSABLE_ROW_FRACTION,
    MIN_POSITIONS_FOR_REFERENCE_VERDICT,
    MIN_SNVS_FOR_ANY_PROFILE,
    MIN_VARIANTS_FOR_ANY_READOUT,
    TOLERATED_CONTEXT_GAP_FRACTION,
    TOLERATED_ROW_SKIP_FRACTION,
)
from app.ingest.context import MIN_BUILD_AGREEMENT

PASS, WARN, FAIL = "pass", "warn", "fail"


def _check(name: str, label: str, status: str, detail: str, **extra) -> dict:
    return {"check": name, "label": label, "status": status, "detail": detail, **extra}


def assess(vs, profile, fit, *, min_mutations: int, min_cosine: float) -> dict:
    """Judge the input. Returns the `input_quality` block of the response."""
    checks: list[dict] = []

    # --- 1. did anything parse at all ------------------------------------
    n = len(vs.variants)
    if n == 0:
        checks.append(_check(
            "variants_parsed", "Variants read from the file", FAIL,
            "No usable variant rows could be read. The file may not be a MAF "
            "or VCF, or every row was missing a position or an allele.",
            value=0))
    elif n < MIN_VARIANTS_FOR_ANY_READOUT:
        checks.append(_check(
            "variants_parsed", "Variants read from the file", WARN,
            f"Only {n} variant(s) could be read, below the "
            f"{MIN_VARIANTS_FOR_ANY_READOUT} needed for any aggregate read-out.",
            value=n))
    else:
        checks.append(_check(
            "variants_parsed", "Variants read from the file", PASS,
            f"{n} variants read.", value=n))

    # --- 2. how much of the file fell on the floor ------------------------
    read = vs.rows_read or n
    dropped = max(0, read - n)
    frac = (dropped / read) if read else 0.0
    reasons = ", ".join(f"{k.replace('_', ' ')}: {v}"
                        for k, v in (vs.skipped or {}).items() if v)
    if read and frac > MAX_UNUSABLE_ROW_FRACTION:
        checks.append(_check(
            "row_integrity", "Rows that parsed cleanly", FAIL,
            f"{dropped} of {read} rows ({frac:.0%}) were unusable, above the "
            f"{MAX_UNUSABLE_ROW_FRACTION:.0%} limit"
            + (f" ({reasons})" if reasons else "")
            + ". A file this malformed is not safe to interpret.",
            value=round(frac, 3)))
    elif dropped and frac <= TOLERATED_ROW_SKIP_FRACTION:
        checks.append(_check(
            "row_integrity", "Rows that parsed cleanly", PASS,
            f"{n} of {read} rows parsed; {dropped} ({frac:.0%}) skipped"
            + (f" ({reasons})" if reasons else "")
            + ", within the tolerance a real export is expected to lose.",
            value=round(frac, 3)))
    elif dropped:
        checks.append(_check(
            "row_integrity", "Rows that parsed cleanly", WARN,
            f"{dropped} of {read} rows ({frac:.0%}) were skipped"
            + (f" ({reasons})" if reasons else "") + ".",
            value=round(frac, 3)))
    else:
        checks.append(_check(
            "row_integrity", "Rows that parsed cleanly", PASS,
            f"All {read} rows parsed." if read else "Nothing to parse.",
            value=0.0))

    # --- 3. are these genuine human genomic coordinates -------------------
    #
    # The single strongest test of whether a file is what it claims to be.
    # We look up the file's own positions in the bundled reference and ask
    # whether the base sitting there is the reference allele the file
    # reports. Real somatic data agrees almost perfectly. A file with
    # invented coordinates, the wrong genome build, or an off-by-one does
    # not, and no amount of downstream maths will fix it.
    agree, checked = vs.reference_agreement, vs.reference_positions_checked
    if checked == 0:
        checks.append(_check(
            "genomic_coordinates", "Positions match a human reference build", WARN,
            "No position in this file could be looked up in the bundled "
            "reference, so its coordinates could not be verified. They may lie "
            "outside coding regions, or on a build that is not bundled.",
            value=None))
    elif (agree is not None and agree < MIN_BUILD_AGREEMENT
            and checked < MIN_POSITIONS_FOR_REFERENCE_VERDICT
            and (agree or 0) > 0):
        # Too few covered positions to condemn the file outright, but the
        # disagreement is real and worth saying out loud.
        checks.append(_check(
            "genomic_coordinates", "Positions match a human reference build", WARN,
            f"Only {checked} position(s) could be verified and the reference "
            f"allele matched at {agree:.0%} of them. That is too small a "
            "sample to judge the file on, but it is lower than real data "
            "normally gives.", value=round(agree, 3)))
    elif agree is not None and agree < MIN_BUILD_AGREEMENT:
        checks.append(_check(
            "genomic_coordinates", "Positions match a human reference build", FAIL,
            f"The reference allele matched the genome at only {agree:.0%} of "
            f"{checked} checked positions, against the {MIN_BUILD_AGREEMENT:.0%} "
            "expected of real data. These coordinates and alleles do not "
            "describe the same genome, so nothing derived from them is "
            "meaningful.",
            value=round(agree, 3)))
    else:
        checks.append(_check(
            "genomic_coordinates", "Positions match a human reference build", PASS,
            f"Reference alleles agree with {vs.context_source or 'the bundled '
            'reference'} at {agree:.0%} of {checked} checked positions.",
            value=round(agree or 0.0, 3)))

    # --- 4. one tumour, or many -------------------------------------------
    if len(vs.sample_ids) > 1:
        checks.append(_check(
            "single_tumour", "One tumour per file", FAIL,
            f"{len(vs.sample_ids)} different tumour samples are pooled in this "
            "file. A per-patient read-out of a pooled profile describes no "
            "patient. Use POST /analyze/cohort for cohort-level analysis.",
            value=len(vs.sample_ids)))
    else:
        checks.append(_check(
            "single_tumour", "One tumour per file", PASS,
            "A single tumour sample.", value=len(vs.sample_ids)))

    # --- 5. enough substitutions to profile -------------------------------
    n_snv = len(vs.snvs())
    if n_snv < MIN_SNVS_FOR_ANY_PROFILE:
        checks.append(_check(
            "substitutions", "Substitutions available to profile", WARN,
            f"Only {n_snv} single-base substitution(s). Mutational signature "
            "analysis needs substitutions; indels alone cannot produce an SBS "
            "profile.", value=n_snv))
    else:
        checks.append(_check(
            "substitutions", "Substitutions available to profile", PASS,
            f"{n_snv} substitutions.", value=n_snv))

    # --- 6. trinucleotide context -----------------------------------------
    n_ctx = len(vs.with_context())
    if n_snv and n_ctx == 0:
        checks.append(_check(
            "trinucleotide_context", "Trinucleotide context", WARN,
            "No trinucleotide context for any substitution, so the profile "
            "collapses from 96 channels to 6. COSMIC signatures are close to "
            "indistinguishable at 6 channels.", value=0))
    elif n_snv and (n_snv - n_ctx) / n_snv <= TOLERATED_CONTEXT_GAP_FRACTION:
        gap = n_snv - n_ctx
        checks.append(_check(
            "trinucleotide_context", "Trinucleotide context", PASS,
            f"Full 96-channel context for {n_ctx} of {n_snv} substitutions"
            + (f"; {gap} position(s) could not be resolved, which is within "
               "the normal loss for a real export." if gap else "."),
            value=n_ctx))
    elif n_snv and n_ctx < n_snv:
        checks.append(_check(
            "trinucleotide_context", "Trinucleotide context", WARN,
            f"Context available for only {n_ctx} of {n_snv} substitutions "
            f"({n_ctx / n_snv:.0%}), so {n_snv - n_ctx} substitutions are "
            "missing from the SBS-96 profile.",
            value=n_ctx))
    elif n_snv:
        checks.append(_check(
            "trinucleotide_context", "Trinucleotide context", PASS,
            f"Full 96-channel context for all {n_snv} substitutions"
            + (f", derived from the bundled {vs.context_source} reference."
               if vs.context_source else " from the file's own column."),
            value=n_ctx))

    # --- 7. is the signature fit identifiable -----------------------------
    total = int(getattr(profile, "total", 0) or 0)
    cosine = float(getattr(fit, "reconstruction_cosine", 0.0) or 0.0)
    if total < min_mutations:
        checks.append(_check(
            "signature_identifiability", "Mutations classified", WARN,
            f"{total} classified mutations, below the {min_mutations} needed to "
            "tell one COSMIC signature from another. Weights are shown for "
            "inspection only.", value=total))
    else:
        checks.append(_check(
            "signature_identifiability", "Mutations classified", PASS,
            f"{total} classified mutations.", value=total))

    if total and cosine < min_cosine:
        checks.append(_check(
            "catalogue_fit", "COSMIC catalogue explains the profile", WARN,
            f"The fitted combination reproduces the observed profile at cosine "
            f"{cosine:.3f}, below {min_cosine:.2f}. The catalogue does not "
            "explain this profile, so the weights are not reportable.",
            value=round(cosine, 4)))
    elif total:
        checks.append(_check(
            "catalogue_fit", "COSMIC catalogue explains the profile", PASS,
            f"Reconstruction cosine {cosine:.3f}.", value=round(cosine, 4)))

    # --- 8. clonal inputs --------------------------------------------------
    n_vaf = len(vs.with_vaf())
    if n_vaf == 0:
        checks.append(_check(
            "allele_fractions", "Variant allele fractions", WARN,
            "No VAF or read-count columns, so no clone tree can be built.",
            value=0))
    else:
        checks.append(_check(
            "allele_fractions", "Variant allele fractions", PASS,
            f"{n_vaf} variants carry a usable VAF.", value=n_vaf))

    # --- verdict ------------------------------------------------------------
    failed = [c for c in checks if c["status"] == FAIL]
    warned = [c for c in checks if c["status"] == WARN]

    # Report the most consequential problem first, not the first one in list
    # order: a reader acts on the headline and little else.
    priority = ("variants_parsed", "genomic_coordinates", "single_tumour",
                "row_integrity", "substitutions", "trinucleotide_context",
                "signature_identifiability", "catalogue_fit",
                "allele_fractions")

    def _rank(c):
        return priority.index(c["check"]) if c["check"] in priority else 99

    failed.sort(key=_rank)
    warned.sort(key=_rank)

    if failed:
        status = "rejected"
        verdict = ("This file is not usable input: "
                   + failed[0]["detail"].split(".")[0].rstrip() + ".")
    elif warned:
        status = "degraded"
        lead = warned[0]["detail"].split(".")[0].rstrip() + "."
        verdict = "Partial answer only. " + lead
    else:
        status = "ok"
        verdict = ("The file passed every input check. The full read-out below "
                   "stands on its own.")

    signatures_reportable = (
        status != "rejected"
        and total >= min_mutations
        and cosine >= min_cosine
        and n_ctx > 0
    )
    if status == "degraded" and not signatures_reportable:
        verdict += (" The COSMIC signature weights are shown as diagnostics "
                    "only and must not be read as a finding.")
    elif status == "rejected":
        verdict += (" No signature, clone or therapy result from this file is "
                    "reportable.")

    return {
        "status": status,
        "verdict": verdict,
        "signatures_reportable": signatures_reportable,
        "n_failed": len(failed),
        "n_warnings": len(warned),
        "blocking_reasons": [c["detail"] for c in failed],
        "checks": checks,
        "thresholds": {
            "min_variants": MIN_VARIANTS_FOR_ANY_READOUT,
            "max_unusable_row_fraction": MAX_UNUSABLE_ROW_FRACTION,
            "min_reference_agreement": MIN_BUILD_AGREEMENT,
            "min_mutations_for_signature_readout": min_mutations,
            "min_reconstruction_cosine": min_cosine,
        },
    }


def unreadable(reason: str) -> dict:
    """The same verdict shape for a file that could not be parsed at all.

    An unreadable file and a readable-but-invalid one are the same event to a
    frontend, so they get the same structure and one rendering path, rather
    than a JSON object in one case and a bare error string in the other.
    """
    return {
        "status": "rejected",
        "verdict": "This file could not be read as a MAF or VCF at all: " + reason,
        "signatures_reportable": False,
        "n_failed": 1,
        "n_warnings": 0,
        "blocking_reasons": [reason],
        "checks": [_check(
            "readable", "File can be read as MAF or VCF", FAIL, reason)],
        "thresholds": {},
    }
