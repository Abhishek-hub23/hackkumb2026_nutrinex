"""The single orchestrator behind POST /analyze.

Everything the frontend needs comes out of one call: signatures, clone tree,
pathway scores and grounded therapy evidence. Each stage degrades
independently -- a file with no VAFs still gets signatures and pathways, and
says in `warnings` why the clone tree is missing, rather than failing the whole
request.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

from app.config import SEED
from app.clonal.reconstruct import reconstruct
from app.clonal.therapy import attribute_signatures_per_clone, search_rotations
from app.evidence.lookup import build_oncology_board, match_evidence
from app.ingest.parse import VariantSet, parse_any
from app.ingest.quality import assess as assess_input
from app.pathway.aggregate import score_pathways
from app.predict.model import CANONICAL_TOP10
from app.signatures.catalog import (
    load_fitting_catalog,
    load_id_catalog,
    load_sbs_catalog,
)
from app.signatures.decompose import SignatureFit, assign_signatures, bootstrap_stability
from app.signatures.extract import extract_id83, extract_sbs96

VERSION = "1.0.0"


@dataclass
class AnalysisOptions:
    seed: int = SEED
    purity: float | None = None
    bootstrap: int = 20
    pathway_permutations: int = 200
    therapy_cycles: int = 24
    include_raw_profile: bool = True


def _signature_etiology() -> dict[str, dict[str, str]]:
    from app.config import SIGNATURE_ETIOLOGY_FILE
    out: dict[str, dict[str, str]] = {}
    with open(SIGNATURE_ETIOLOGY_FILE, "r", encoding="utf-8") as fh:
        next(fh)
        for line in fh:
            p = line.rstrip("\n").split("\t")
            if len(p) >= 5:
                out[p[0]] = {
                    "proposed_etiology": p[1],
                    "dna_repair_defect": p[2],
                    "treatment_exposure": p[3],
                    "source": p[4],
                }
    return out


def _describe_signatures(fit: SignatureFit, stability: dict[str, float]) -> list[dict]:
    etio = _signature_etiology()
    out = []
    for sig, weight in sorted(fit.weights.items(), key=lambda kv: -kv[1]):
        meta = etio.get(sig, {})
        out.append({
            "signature": sig,
            "weight": round(weight, 4),
            "mutations_attributed": round(fit.counts.get(sig, 0.0), 1),
            "proposed_etiology": meta.get("proposed_etiology", "Not annotated"),
            "dna_repair_defect": meta.get("dna_repair_defect") or None,
            "treatment_exposure": meta.get("treatment_exposure") or None,
            "bootstrap_stability": round(stability.get(sig, 0.0), 3) if stability else None,
            "reference": meta.get("source", "COSMIC Mutational Signatures v3.4"),
        })
    return out


def analyze(
    text: str,
    filename: str | None = None,
    options: AnalysisOptions | None = None,
) -> dict:
    """Run the full pipeline over one MAF or VCF and return one JSON object."""
    opt = options or AnalysisOptions()
    t0 = time.perf_counter()
    warnings: list[str] = []

    # ---- 1. ingest -------------------------------------------------
    vs: VariantSet = parse_any(text, filename)
    warnings.extend(vs.warnings)
    timings = {"ingest_ms": round((time.perf_counter() - t0) * 1000, 1)}

    # ---- 2. signatures ---------------------------------------------
    t = time.perf_counter()
    catalog = load_fitting_catalog()
    profile = extract_sbs96(vs)

    if profile.resolution == "SBS6":
        from app.signatures.catalog import load_collapsed6_catalog
        fit_catalog = load_collapsed6_catalog()
    else:
        fit_catalog = catalog

    fit = assign_signatures(profile.counts, fit_catalog, resolution=profile.resolution)
    warnings.extend(fit.notes)

    stability = {}
    if opt.bootstrap and profile.total >= 100:
        stability = bootstrap_stability(
            profile.counts, fit_catalog, n_boot=opt.bootstrap, seed=opt.seed,
            resolution=profile.resolution,
        )

    id_catalog = load_id_catalog()
    id_profile = extract_id83(vs, id_catalog.channels)
    id_fit = None
    if id_profile.total >= 20:
        id_fit = assign_signatures(id_profile.counts, id_catalog, resolution="ID83")
    elif vs.indels():
        warnings.append(
            f"Only {len(vs.indels())} indels in this file; indel signature "
            "assignment needs about 20 and was skipped."
        )
    timings["signatures_ms"] = round((time.perf_counter() - t) * 1000, 1)

    # ---- 3. clonal reconstruction ----------------------------------
    t = time.perf_counter()
    driver_set = set(CANONICAL_TOP10) | _evidence_gene_set()
    recon = reconstruct(vs, purity=opt.purity, seed=opt.seed, driver_genes=driver_set)
    clone_assignments: dict[str, int] = {}
    if recon is not None:
        attribute_signatures_per_clone(recon, catalog)
        warnings.extend(recon.warnings)
        for m in recon.mutations:
            clone_assignments[m.variant.key()] = m.cluster
    else:
        warnings.append(
            "Clonal reconstruction was skipped: too few variants with usable "
            "VAF or allele counts."
        )
    timings["clonal_ms"] = round((time.perf_counter() - t) * 1000, 1)

    # ---- 4. pathways ------------------------------------------------
    t = time.perf_counter()
    pathways = score_pathways(vs, seed=opt.seed, n_permutations=opt.pathway_permutations)
    timings["pathways_ms"] = round((time.perf_counter() - t) * 1000, 1)

    # ---- 5. grounded evidence ---------------------------------------
    t = time.perf_counter()
    matches = match_evidence(vs, fit.weights, clone_assignments=clone_assignments)
    board = build_oncology_board(matches, n_variants=len(vs))
    timings["evidence_ms"] = round((time.perf_counter() - t) * 1000, 1)

    # ---- 6. therapy rotation ----------------------------------------
    t = time.perf_counter()
    rotation = {"available": False, "reason": "no clonal reconstruction available"}
    if recon is not None:
        # Only corroborated rows drive the simulation. An uncorroborated gene
        # call must not put a drug into a proposed schedule.
        rotation = search_rotations(
            recon,
            [m.row for m in matches if m.is_actionable],
            cycles=opt.therapy_cycles,
            seed=opt.seed,
        )
    timings["therapy_ms"] = round((time.perf_counter() - t) * 1000, 1)
    timings["total_ms"] = round((time.perf_counter() - t0) * 1000, 1)

    # ---- 7. headline findings ---------------------------------------
    findings = _headline_findings(fit, recon, pathways, matches)

    # ---- 8. confidence gate -----------------------------------------
    #
    # Two inputs produce an answer that LOOKS confident and is not:
    #
    #   * a whole-cohort file, where hundreds of tumours have been pooled into
    #     one profile. Nothing in it belongs to a patient, so nothing clinical
    #     may be reported.
    #   * a profile with too few mutations, or too poor a fit, to identify a
    #     signature. Here the signature-derived conclusions are unsafe, but a
    #     directly observed hotspot is not: a KRAS G12D with a CIViC row behind
    #     it is just as real in a ten-mutation file as in a ten-thousand one.
    #     So the gate removes the signature-derived claims and keeps the
    #     variant-level ones, rather than throwing the whole answer away.
    gate = _confidence_gate(vs, profile, fit)
    if gate is not None:
        if gate["scope"] == "all":
            withheld = gate_count(board)
            board = {
                **board,
                "supported_therapies": [],
                "therapies_with_resistance_evidence": [],
                "withheld": True,
                "withheld_scope": "all",
                "withheld_reason": gate["reason"],
                "withheld_therapy_count": withheld,
                "no_evidence_notice": gate["reason"],
            }
            rotation = {"available": False, "reason": gate["reason"]}
            findings = [{
                "kind": "not_reportable",
                "headline": gate["headline"],
                "detail": gate["reason"],
            }] + [dict(f, advisory_only=True) for f in findings]
        else:
            before = gate_count(board)
            matches = [m for m in matches if m.matched_on != "signature"]
            board = build_oncology_board(matches, n_variants=len(vs))
            board = {
                **board,
                "withheld": True,
                "withheld_scope": "signature_derived",
                "withheld_reason": gate["reason"],
                "withheld_therapy_count": max(0, before - gate_count(board)),
            }
            rotation = {"available": False, "reason": gate["reason"]}
            if recon is not None:
                rotation = search_rotations(
                    recon,
                    [m.row for m in matches if m.is_actionable],
                    cycles=opt.therapy_cycles,
                    seed=opt.seed,
                )
            notice = {
                "kind": "signatures_not_reportable",
                "headline": gate["headline"],
                "detail": gate["reason"],
            }
            # Rebuild the headline list from the filtered matches so no
            # signature-derived therapy survives in it, then mark the
            # signature findings themselves as advisory.
            rebuilt = _headline_findings(fit, recon, pathways, matches)
            findings = [notice] + [
                dict(f, advisory_only=True)
                if f.get("kind") in ("dna_repair_deficiency", "prior_treatment_exposure")
                else f
                for f in rebuilt
            ]
        warnings.insert(0, gate["reason"])

    # ---- 9. input quality verdict -----------------------------------
    #
    # Decided last because it needs the fit, but reported FIRST, because a
    # cosine similarity printed above a quiet warning reads as a result. If
    # the file is rejected, nothing downstream of the profile is reportable
    # and the response says so in its opening field.
    quality = assess_input(
        vs, profile, fit,
        min_mutations=MIN_MUTATIONS_FOR_CLINICAL_READOUT,
        min_cosine=MIN_COSINE_FOR_CLINICAL_READOUT,
    )
    if quality["status"] == "rejected":
        rejection = {
            "kind": "input_rejected",
            "headline": "File rejected: " + quality["verdict"],
            "detail": " ".join(quality["blocking_reasons"]),
        }
        findings = [rejection] + [
            dict(f, advisory_only=True) for f in findings
            if f.get("kind") != "input_rejected"
        ]
        for reason in reversed(quality["blocking_reasons"]):
            if reason not in warnings:
                warnings.insert(0, reason)

    return {
        "nutrinex_version": VERSION,
        "seed": opt.seed,
        "input_quality": quality,
        "input": {
            "filename": filename,
            "detected_format": vs.source_format,
            "sample_ids": vs.sample_ids,
            "n_variants": len(vs),
            "n_snvs": len(vs.snvs()),
            "n_indels": len(vs.indels()),
            "n_snvs_with_trinucleotide_context": len(vs.with_context()),
            "n_variants_with_vaf": len(vs.with_vaf()),
        },
        "headline_findings": findings,
        "signatures": {
            # Read this first. When false, every number below it is a
            # diagnostic, not a finding, and must not be displayed as a
            # result.
            "reportable": quality["signatures_reportable"],
            "not_reportable_reason": (
                None if quality["signatures_reportable"]
                else quality["verdict"]
            ),
            "resolution": profile.resolution,
            "reference_catalogue": fit_catalog.name,
            "candidate_signatures": len(fit_catalog),
            "mutations_classified": int(profile.total),
            "reconstruction_cosine_similarity": round(fit.reconstruction_cosine, 4),
            "sbs": _describe_signatures(fit, stability),
            "indel": (
                {
                    "mutations_classified": int(id_profile.total),
                    "reconstruction_cosine_similarity": round(
                        id_fit.reconstruction_cosine, 4),
                    "signatures": [
                        {"signature": s, "weight": round(w, 4)}
                        for s, w in sorted(id_fit.weights.items(), key=lambda kv: -kv[1])
                    ],
                }
                if id_fit else None
            ),
            "profile_96": profile.as_dict() if opt.include_raw_profile else None,
        },
        "clonal_evolution": recon.to_dict() if recon else None,
        "pathways": pathways.to_dict(),
        "oncology_board": board,
        "therapy_rotation": rotation,
        "warnings": warnings,
        "timings_ms": timings,
        "reproducibility": {
            "seed": opt.seed,
            "deterministic": True,
            "note": (
                "Signature assignment is deterministic. Bootstrap stability, "
                "clone clustering and the pathway permutation null are seeded "
                "from this value, so the same file gives the same answer."
            ),
        },
    }


def gate_count(board: dict) -> int:
    """How many therapy entries the confidence gate took off the board."""
    return (len(board.get("supported_therapies") or [])
            + len(board.get("therapies_with_resistance_evidence") or []))


# Below this many classified mutations the top signature is not identifiable.
MIN_MUTATIONS_FOR_CLINICAL_READOUT = 30
# Below this reconstruction cosine the COSMIC catalogue does not explain the
# profile, so no weight in it should drive a therapy decision.
MIN_COSINE_FOR_CLINICAL_READOUT = 0.80
# Minimum signature weight before a finding is put on the front page.
MIN_WEIGHT_FOR_HEADLINE = 0.10


def _confidence_gate(vs, profile, fit) -> dict | None:
    """Decide what, if anything, this input may carry as a clinical read-out.

    scope "all"               nothing clinical may be reported
    scope "signature_derived" signature-based claims are withheld, directly
                              observed variant evidence is kept
    """
    if len(vs.sample_ids) > 1:
        return {
            "scope": "all",
            "headline": f"Not reportable: {len(vs.sample_ids)} tumours in one file",
            "reason": (
                f"This file contains {len(vs.sample_ids)} different tumour samples, "
                "so every mutation has been pooled into a single profile. "
                "Signature weights, the clone tree and any therapy match would be "
                "a cohort average belonging to no individual patient, so the "
                "clinical read-out has been withheld. Split the file by "
                "Tumor_Sample_Barcode and upload one sample at a time."
            ),
        }
    total = int(getattr(profile, "total", 0) or 0)
    if total < MIN_MUTATIONS_FOR_CLINICAL_READOUT:
        return {
            "scope": "signature_derived",
            "headline": f"Signature calls not reportable: only {total} usable mutations",
            "reason": (
                f"Only {total} mutations could be classified, below the "
                f"{MIN_MUTATIONS_FOR_CLINICAL_READOUT} needed to tell one COSMIC "
                "signature from another, so the fitted weights are shown for "
                "inspection only and no therapy has been recommended on the "
                "strength of a signature. Directly observed variants are "
                "unaffected: a named hotspot with an evidence row behind it is "
                "just as valid in a small file as in a large one."
            ),
        }
    cosine = float(getattr(fit, "reconstruction_cosine", 0.0) or 0.0)
    if cosine < MIN_COSINE_FOR_CLINICAL_READOUT:
        return {
            "scope": "signature_derived",
            "headline": (
                f"Signature calls not reportable: profile poorly explained "
                f"(cosine {cosine:.2f})"
            ),
            "reason": (
                f"The fitted signatures reconstruct this profile with cosine "
                f"{cosine:.3f}, below the {MIN_COSINE_FOR_CLINICAL_READOUT:.2f} "
                "threshold, so the mutation pattern is not well described by the "
                "COSMIC catalogue. No therapy has been recommended on the "
                "strength of a signature. Directly observed variant evidence is "
                "unaffected."
            ),
        }
    return None


def _evidence_gene_set() -> set[str]:
    from app.evidence.lookup import load_evidence
    return {r["gene"].upper() for r in load_evidence()}


def _headline_findings(fit, recon, pathways, matches) -> list[dict]:
    """The three or four things a clinician reads first."""
    out: list[dict] = []
    etio = _signature_etiology()

    # A signature holding a few per cent of the burden is within the noise of
    # the fit. Announcing "mismatch repair deficiency" off a 5% weight is the
    # kind of confident-but-wrong headline this pipeline must not produce, so
    # a finding has to clear a floor before it reaches the front page.
    repair = [
        (s, w) for s, w in sorted(fit.weights.items(), key=lambda kv: -kv[1])
        if etio.get(s, {}).get("dna_repair_defect")
        and w >= MIN_WEIGHT_FOR_HEADLINE
    ]
    if repair:
        s, w = repair[0]
        out.append({
            "kind": "dna_repair_deficiency",
            "headline": (
                f"{etio[s]['dna_repair_defect'].capitalize()} detected: "
                f"{s} carries {w:.0%} of the mutation burden."
            ),
            "detail": (
                f"{s} proposed aetiology: {etio[s]['proposed_etiology']}. This is "
                f"a functional readout of the defect and does not require a "
                f"pathogenic variant to have been called in any single gene."
            ),
            "evidence": "COSMIC Mutational Signatures v3.4",
        })

    treatment = [
        (s, w) for s, w in sorted(fit.weights.items(), key=lambda kv: -kv[1])
        if etio.get(s, {}).get("treatment_exposure")
        and w >= MIN_WEIGHT_FOR_HEADLINE
    ]
    if treatment:
        s, w = treatment[0]
        out.append({
            "kind": "prior_treatment_exposure",
            "headline": (
                f"Signature of prior {etio[s]['treatment_exposure']} exposure "
                f"present ({s}, {w:.0%} of burden)."
            ),
            "detail": (
                "A treatment-exposure signature confined to a late subclone is "
                "evidence that the therapy itself shaped the tumour's evolution."
            ),
            "evidence": "COSMIC Mutational Signatures v3.4",
        })

    if recon is not None and recon.branches:
        low = min(recon.branches, key=lambda c: c.ccf)
        if low.ccf <= 0.60:
            out.append({
                "kind": "low_ccf_resistant_branch",
                "headline": (
                    f"Low-fraction branch subclone at CCF {low.ccf:.2f} "
                    f"({low.n_mutations} mutations)."
                ),
                "detail": (
                    "A subclone present in a minority of tumour cells is the "
                    "reservoir that expands under therapy. Driver genes in this "
                    "clone: "
                    + (", ".join(low.driver_genes) if low.driver_genes
                       else "none in the evidence table.")
                ),
                "evidence": (
                    f"Copy-number-corrected CCF clustering, purity "
                    f"{recon.purity:.2f} ({recon.purity_source})."
                ),
            })

    sig_pathways = pathways.significant()
    if sig_pathways:
        top = sig_pathways[0]
        out.append({
            "kind": "pathway_disruption",
            "headline": (
                f"{top.pathway} is disrupted beyond chance "
                f"(z = {top.z_score:.2f}, p = {top.p_value:.3f})."
            ),
            "detail": (
                f"{top.n_mutated_genes} of {top.n_genes} pathway members are "
                f"mutated: {', '.join(top.mutated_genes[:8])}"
                + (" ..." if len(top.mutated_genes) > 8 else "")
                + ". Network propagation also implicates "
                + (", ".join(top.propagated_genes[:5]) or "no further genes")
                + ", which carry no mutation themselves."
            ),
            "evidence": "Reactome pathway membership, permutation null over 200 draws",
        })

    if matches:
        sens = [m for m in matches if m.row["evidence_direction"] == "sensitivity"]
        if sens:
            m = sens[0]
            out.append({
                "kind": "grounded_therapy",
                "headline": (
                    f"{m.row['drug']} has level-{m.row['evidence_level']} "
                    f"sensitivity evidence for this tumour's "
                    f"{m.row['gene']} finding."
                ),
                "detail": m.row["summary"],
                "evidence": m.row["citation"],
            })
    else:
        out.append({
            "kind": "no_grounded_therapy",
            "headline": "No therapy evidence row matched this tumour.",
            "detail": (
                "NutriNex names no drug here. A tumour with no actionable "
                "biomarker in the bundled evidence table should produce no "
                "therapy claim."
            ),
            "evidence": "data/reference/therapy_evidence.tsv",
        })

    return out
