"""Grounded therapy evidence lookup.

The hard rule this module enforces: a therapy may only appear in a NutriNex
response if a row in the bundled evidence table names it. There is no language
model, no heuristic and no fallback path that can emit a drug name. If the
table has no row, the response says so explicitly.

Matching works three ways, strongest first:
  1. specific variant   -- the exact protein change the row names (e.g. T790M)
  2. gene-level         -- the gene is mutated and the row describes a class of
                           alteration consistent with the observed variant
  3. signature-level    -- a recovered COSMIC signature is itself the biomarker
                           (SBS3 for HRD, SBS6 for MMR deficiency, ...)
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from functools import lru_cache

from app.config import EVIDENCE_FILE, REFERENCE_DIR
from app.ingest.parse import Variant, VariantSet

LOF_CLASSES = {
    "nonsense_mutation", "frame_shift_del", "frame_shift_ins", "splice_site",
    "translation_start_site", "nonstop_mutation", "frameshift_variant",
    "stop_gained", "splice_acceptor_variant", "splice_donor_variant",
}
ACTIVATING_CLASSES = {"missense_mutation", "in_frame_del", "in_frame_ins",
                      "missense_variant"}

# How much of a signature's weight must be present before we treat it as a
# biomarker. Below this the signature is reported but not used to pull therapy
# evidence.
SIGNATURE_EVIDENCE_MIN_WEIGHT = 0.10


@dataclass
class EvidenceMatch:
    row: dict
    matched_on: str  # "specific_variant" | "gene" | "signature"
    matched_value: str
    supporting_variants: list[str] = field(default_factory=list)
    clone_id: int | None = None

    def to_dict(self) -> dict:
        r = self.row
        return {
            "evidence_id": r["evidence_id"],
            "drug": r["drug"],
            "direction": r["evidence_direction"],
            "evidence_level": r["evidence_level"],
            "biomarker": {
                "gene_or_signature": r["gene"],
                "alteration": r["alteration"],
                "alteration_type": r["alteration_type"],
            },
            "disease_context": r["disease"],
            "matched_on": self.matched_on,
            "matched_value": self.matched_value,
            "supporting_variants": self.supporting_variants,
            "clone_id": self.clone_id,
            "citation": {
                "source_database": r["source_db"],
                "reference": r["citation"],
                "pmid": r["pmid"] or None,
                "doi": r["doi"] or None,
                "url": r["url"],
            },
            "summary": r["summary"],
        }


@lru_cache(maxsize=1)
def load_evidence() -> list[dict]:
    """The bundled evidence table, plus any CIViC release the team has added."""
    rows: list[dict] = []
    with open(EVIDENCE_FILE, "r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh, delimiter="\t"):
            rows.append({k: (v or "").strip() for k, v in row.items()})
    rows.extend(load_civic_tsv())
    return rows


def load_civic_tsv() -> list[dict]:
    """Ingest a full CIViC ClinicalEvidenceSummaries TSV if one is bundled.

    Drop any file matching data/reference/*ClinicalEvidenceSummaries*.tsv into
    the repo and its rows join the table automatically. This is how the team
    upgrades from the curated subset to the full database without code changes.
    """
    rows: list[dict] = []
    for path in sorted(REFERENCE_DIR.glob("*ClinicalEvidenceSummaries*.tsv")):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                for r in csv.DictReader(fh, delimiter="\t"):
                    drug = (r.get("drugs") or r.get("therapies") or "").strip()
                    gene = (r.get("gene") or r.get("feature_name") or "").strip()
                    if not drug or not gene:
                        continue
                    direction = (r.get("evidence_direction") or "").strip().lower()
                    sig = (r.get("clinical_significance") or
                           r.get("significance") or "").strip().lower()
                    if "resistance" in sig:
                        ed = "resistance"
                    elif "sensitiv" in sig or "response" in sig:
                        ed = "sensitivity"
                    elif "prognos" in (r.get("evidence_type") or "").lower():
                        ed = "prognostic"
                    else:
                        continue
                    if direction == "does not support":
                        continue
                    pmid = (r.get("citation_id") or r.get("pubmed_id") or "").strip()
                    eid = (r.get("evidence_id") or r.get("evidence_civic_url") or "").strip()
                    rows.append({
                        "evidence_id": f"CIVIC-{eid}" if eid else "CIVIC",
                        "gene": gene.upper(),
                        "alteration": (r.get("variant") or r.get("molecular_profile") or "").strip(),
                        "alteration_type": "specific_variant",
                        "drug": drug.split(",")[0].strip(),
                        "evidence_direction": ed,
                        "evidence_level": (r.get("evidence_level") or "").strip(),
                        "disease": (r.get("disease") or "").strip(),
                        "source_db": "CIViC",
                        "citation": (r.get("citation") or "").strip(),
                        "pmid": pmid,
                        "doi": "",
                        "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid.isdigit() else "",
                        "summary": (r.get("evidence_statement") or "").strip()[:500],
                    })
        except (OSError, csv.Error):
            continue
    return rows


# ----------------------------------------------------------------- matching

_PROTEIN = re.compile(r"p\.?([A-Z])(\d+)([A-Z*=]|fs|del|ins|dup)?", re.IGNORECASE)
_SHORT = re.compile(r"\b([A-Z])(\d+)([A-Z*])\b")


def _variant_tokens(v: Variant) -> set[str]:
    """Normalised forms of a protein change, e.g. {'T790M', 'p.T790M'}."""
    out: set[str] = set()
    pc = (v.protein_change or "").strip()
    if not pc:
        return out
    out.add(pc.upper())
    m = _PROTEIN.search(pc) or _SHORT.search(pc.upper())
    if m:
        ref, pos, alt = m.group(1).upper(), m.group(2), (m.group(3) or "").upper()
        out.add(f"{ref}{pos}{alt}")
        out.add(f"P.{ref}{pos}{alt}")
        out.add(f"{ref}{pos}")  # codon-level, e.g. R132 for IDH1
    return out


def _row_variant_tokens(row: dict) -> set[str]:
    alt = row["alteration"].upper()
    out = {alt}
    for m in _SHORT.finditer(alt):
        out.add(f"{m.group(1)}{m.group(2)}{m.group(3)}")
        out.add(f"{m.group(1)}{m.group(2)}")
    return out


def _class_consistent(row: dict, variants: list[Variant]) -> bool:
    """Does the observed variant class fit the alteration class the row names?"""
    at = row["alteration_type"]
    classes = {(v.variant_class or "").lower().replace(" ", "_") for v in variants}
    if at == "loss_of_function":
        return bool(classes & LOF_CLASSES) or not classes or classes == {""}
    if at == "activating":
        return bool(classes & ACTIVATING_CLASSES) or not classes or classes == {""}
    # amplification, fusion and reversion need calls this pipeline does not make
    # from a plain MAF, so they are never matched at gene level.
    return False


def match_evidence(
    vs: VariantSet,
    signature_weights: dict[str, float] | None = None,
    *,
    clone_assignments: dict[str, int] | None = None,
) -> list[EvidenceMatch]:
    """Every evidence row this tumour genuinely supports. Never invents one."""
    rows = load_evidence()
    signature_weights = signature_weights or {}
    clone_assignments = clone_assignments or {}

    by_gene: dict[str, list[Variant]] = {}
    for v in vs.variants:
        g = (v.gene or "").strip().upper()
        if g:
            by_gene.setdefault(g, []).append(v)

    matches: list[EvidenceMatch] = []
    seen: set[tuple[str, str]] = set()

    for row in rows:
        gene = row["gene"].upper()
        key_base = (row["evidence_id"], row["drug"])

        # ---- signature-level biomarker ----
        if row["alteration_type"] == "signature":
            weight = signature_weights.get(gene, 0.0)
            if weight >= SIGNATURE_EVIDENCE_MIN_WEIGHT:
                if key_base in seen:
                    continue
                seen.add(key_base)
                matches.append(EvidenceMatch(
                    row=row, matched_on="signature",
                    matched_value=f"{gene} weight {weight:.3f}",
                ))
            continue

        variants = by_gene.get(gene)
        if not variants:
            continue

        # ---- exact protein change ----
        row_tokens = _row_variant_tokens(row)
        hit_specific = [
            v for v in variants if _variant_tokens(v) & row_tokens
        ]
        if hit_specific and row["alteration_type"] == "specific_variant":
            if key_base in seen:
                continue
            seen.add(key_base)
            clone = clone_assignments.get(hit_specific[0].key())
            matches.append(EvidenceMatch(
                row=row, matched_on="specific_variant",
                matched_value=hit_specific[0].protein_change or row["alteration"],
                supporting_variants=[v.key() for v in hit_specific],
                clone_id=clone,
            ))
            continue

        # ---- gene-level alteration class ----
        if _class_consistent(row, variants):
            relevant = [
                v for v in variants
                if (v.variant_class or "").lower().replace(" ", "_") in (
                    LOF_CLASSES if row["alteration_type"] == "loss_of_function"
                    else ACTIVATING_CLASSES
                )
            ] or variants
            if key_base in seen:
                continue
            seen.add(key_base)
            clone = clone_assignments.get(relevant[0].key())
            matches.append(EvidenceMatch(
                row=row, matched_on="gene",
                matched_value=f"{gene} {row['alteration']}",
                supporting_variants=[v.key() for v in relevant[:8]],
                clone_id=clone,
            ))

    # Highest-confidence evidence first.
    level_rank = {"A": 0, "B": 1, "C": 2, "D": 3, "E": 4, "": 5}
    match_rank = {"specific_variant": 0, "signature": 1, "gene": 2}
    matches.sort(key=lambda m: (
        level_rank.get(m.row["evidence_level"], 5),
        match_rank.get(m.matched_on, 3),
        m.row["drug"],
    ))
    return matches


def build_oncology_board(
    matches: list[EvidenceMatch],
    *,
    n_variants: int,
) -> dict:
    """The explainable oncology board payload.

    Separates therapies the tumour's biomarkers support from those the same
    biomarkers argue against, and states plainly when nothing is grounded.
    """
    sensitivity = [m for m in matches if m.row["evidence_direction"] == "sensitivity"]
    resistance = [m for m in matches if m.row["evidence_direction"] == "resistance"]
    prognostic = [m for m in matches if m.row["evidence_direction"] == "prognostic"]

    all_rows = load_evidence()
    sources = sorted({r["source_db"] for r in all_rows})

    board = {
        "grounding_policy": (
            "Every therapy named below comes from a row in the bundled evidence "
            "table, reproduced with its citation. NutriNex has no path that can "
            "name a therapy without a matching row. Where no row matches, the "
            "board reports that instead of suggesting anything."
        ),
        "evidence_table": {
            "file": EVIDENCE_FILE.name,
            "total_rows": len(all_rows),
            "source_databases": sources,
            "rows_matched_by_this_tumour": len(matches),
        },
        "supported_therapies": [m.to_dict() for m in sensitivity],
        "therapies_with_resistance_evidence": [m.to_dict() for m in resistance],
        "prognostic_evidence": [m.to_dict() for m in prognostic],
        "n_ungrounded_claims": 0,
        "disclaimer": (
            "Research and decision-support output. Not a diagnosis and not a "
            "treatment recommendation. Every row must be read against the "
            "patient's own disease context, which may differ from the disease "
            "the cited study enrolled."
        ),
    }

    if not matches:
        board["no_evidence_notice"] = (
            f"None of the {n_variants} variants in this file, and none of the "
            f"recovered signatures, matched any row in the bundled evidence "
            f"table ({len(all_rows)} rows). No therapy is named. That is the "
            f"correct output, not a failure: a tumour with no actionable "
            f"biomarker should produce no therapy claim."
        )
    return board
