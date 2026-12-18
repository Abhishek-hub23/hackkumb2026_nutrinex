"""Unit and API tests. Run with: make test"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from app.clonal.reconstruct import reconstruct, vaf_to_ccf
from app.evidence.lookup import build_oncology_board, load_evidence, match_evidence
from app.ingest.parse import IngestError, parse_any, parse_maf, parse_vcf
from app.pipeline import AnalysisOptions, analyze
from app.signatures.catalog import (
    SBS96_CHANNELS, load_fitting_catalog, load_id_catalog, load_sbs_catalog,
    to_pyrimidine_channel,
)
from app.signatures.decompose import assign_signatures, cosine_similarity
from app.signatures.extract import extract_sbs96
from app.signatures.synth import attach_clonal_structure, assign_genes, generate_tumour

STAGE_MAF = REPO / "demo" / "stage_unseen.maf"
STAGE_VCF = REPO / "demo" / "stage_unseen.vcf"


# ------------------------------------------------------------ catalogue

def test_cosmic_catalogue_shape():
    cat = load_sbs_catalog()
    assert cat.matrix.shape[0] == 96
    assert len(cat.signatures) >= 80
    assert "SBS3" in cat.signatures and "SBS1" in cat.signatures
    # every signature is a probability distribution over the 96 channels
    assert np.allclose(cat.matrix.sum(axis=0), 1.0, atol=1e-6)


def test_artefact_signatures_excluded_from_fitting():
    full, fit = load_sbs_catalog(), load_fitting_catalog()
    assert "SBS27" in full.signatures
    assert "SBS27" not in fit.signatures
    assert len(fit) < len(full)


def test_indel_catalogue_loads():
    assert len(load_id_catalog().channels) == 83


def test_channel_folding_to_pyrimidine():
    # A>G on the forward strand folds to T>C on the reverse, with flanks swapped
    assert to_pyrimidine_channel("C", "T", "A", "G") == "A[C>T]G"
    assert to_pyrimidine_channel("A", "G", "T", "C") == "G[T>C]A"
    assert to_pyrimidine_channel("C", "C", "A", "G") is None  # not a substitution
    assert to_pyrimidine_channel("CA", "T", "A", "G") is None  # not an SNV


# ------------------------------------------------------------ ingestion

MAF_MIN = (
    "Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\tTumor_Seq_Allele2\t"
    "t_ref_count\tt_alt_count\tCONTEXT\tVariant_Classification\n"
    "BRCA1\t17\t41245466\tC\tT\t60\t40\tACG\tNonsense_Mutation\n"
    "TP53\t17\t7577120\tG\tA\t70\t30\tTGC\tMissense_Mutation\n"
)


def test_parse_maf_minimal():
    vs = parse_maf(MAF_MIN)
    assert len(vs) == 2
    assert vs.variants[0].gene == "BRCA1"
    assert vs.variants[0].vaf == pytest.approx(0.40)
    assert vs.variants[0].sbs96 == "A[C>T]G"


def test_parse_vcf_minimal():
    vcf = (
        "##fileformat=VCFv4.2\n"
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tTUMOR\n"
        "17\t41245466\t.\tC\tT\t.\tPASS\tCONTEXT=ACG;GENE=BRCA1\tAD:AF\t60,40:0.4\n"
    )
    vs = parse_vcf(vcf)
    assert len(vs) == 1
    assert vs.variants[0].gene == "BRCA1"
    assert vs.variants[0].vaf == pytest.approx(0.4)
    assert vs.variants[0].sbs96 == "A[C>T]G"


def test_format_sniffing_and_bad_input():
    assert parse_any(MAF_MIN, "x.maf").source_format == "MAF"
    with pytest.raises(IngestError):
        parse_any("not a mutation file at all", "x.maf")


def test_missing_context_falls_back_to_six_channels():
    maf = ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
           "Tumor_Seq_Allele2\ttumor_vaf\n")
    maf += "".join(f"GENE{i}\t1\t{1000+i}\tC\tT\t0.3\n" for i in range(30))
    vs = parse_any(maf, "x.maf")
    profile = extract_sbs96(vs)
    assert profile.resolution == "SBS6"
    assert any("6-channel" in w for w in vs.warnings)


# ------------------------------------------------------------ gate 1

def test_signature_recovery_meets_gate_on_a_sample():
    cat = load_fitting_catalog()
    cosines = []
    for seed in range(42, 62):
        t = generate_tumour(seed=seed, catalog=cat)
        fit = assign_signatures(t.counts, cat)
        cosines.append(cosine_similarity(
            t.true_weight_vector(cat.signatures), fit.weight_vector))
    assert float(np.mean(cosines)) >= 0.90, f"mean cosine {np.mean(cosines):.4f}"


def test_decomposition_is_deterministic():
    cat = load_fitting_catalog()
    t = generate_tumour(seed=7, catalog=cat)
    a = assign_signatures(t.counts, cat)
    b = assign_signatures(t.counts, cat)
    assert a.signatures == b.signatures
    assert a.weights == b.weights


def test_empty_profile_does_not_crash():
    fit = assign_signatures(np.zeros(96), load_fitting_catalog())
    assert fit.signatures == [] and fit.n_mutations == 0


# ------------------------------------------------------------ clonal

def test_vaf_to_ccf_diploid_identity():
    # Fully clonal heterozygous diploid at purity 1.0 -> VAF 0.5 means CCF 1.0
    assert vaf_to_ccf(0.5, 2, 1.0, 1) == pytest.approx(1.0)
    # Halving the CCF halves the VAF
    assert vaf_to_ccf(0.25, 2, 1.0, 1) == pytest.approx(0.5)


def test_clonal_reconstruction_finds_trunk_and_branch():
    cat = load_fitting_catalog()
    t = generate_tumour(seed=11, catalog=cat, n_mutations=1200)
    attach_clonal_structure(t, seed=11, clone_ccfs=[1.0, 0.45, 0.12],
                            clone_fractions=[0.6, 0.27, 0.13], mean_depth=150)
    assign_genes(t, seed=11)
    from app.predict.cohort import _variant_set_from_rows
    recon = reconstruct(_variant_set_from_rows(t), seed=42)
    assert recon is not None
    assert recon.trunk is not None
    assert len(recon.clones) >= 2
    assert min(c.ccf for c in recon.branches) < 0.6


def test_reconstruction_skipped_without_vaf():
    maf = ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
           "Tumor_Seq_Allele2\n")
    maf += "".join(f"GENE{i}\t1\t{1000+i}\tC\tT\n" for i in range(20))
    assert reconstruct(parse_any(maf, "x.maf")) is None


# ------------------------------------------------------------ evidence

def test_every_evidence_row_carries_a_citation():
    for row in load_evidence():
        assert row["drug"], row
        assert row["citation"], row
        assert row["pmid"] or row["doi"], f"{row['evidence_id']} has no PMID or DOI"
        assert row["evidence_direction"] in ("sensitivity", "resistance", "prognostic")


def test_no_therapy_named_without_a_matching_row():
    maf = ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
           "Tumor_Seq_Allele2\ttumor_vaf\tCONTEXT\tVariant_Classification\n")
    # Genes that appear in no evidence row at all
    maf += "".join(
        f"ZZZGENE{i}\t1\t{1000+i}\tC\tT\t0.3\tACG\tMissense_Mutation\n"
        for i in range(40))
    vs = parse_any(maf, "x.maf")
    board = build_oncology_board(match_evidence(vs, {}), n_variants=len(vs))
    assert board["supported_therapies"] == []
    assert board["therapies_with_resistance_evidence"] == []
    assert board["n_ungrounded_claims"] == 0
    assert "no_evidence_notice" in board


def test_uncorroborated_mmr_gene_is_not_recommended():
    """A lone MLH1 nonsense call with no MMR signature must not surface a drug."""
    maf = ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
           "Tumor_Seq_Allele2\ttumor_vaf\tCONTEXT\tVariant_Classification\n"
           "MLH1\t3\t37053568\tC\tT\t0.35\tACG\tNonsense_Mutation\n")
    vs = parse_any(maf, "x.maf")
    # Signature profile shows UV damage, nothing to do with mismatch repair
    matches = match_evidence(vs, {"SBS7a": 0.8, "SBS1": 0.2})
    board = build_oncology_board(matches, n_variants=len(vs))
    assert board["supported_therapies"] == []
    assert any(u["drug"] == "Pembrolizumab"
               for u in board["unconfirmed_gene_level_findings"])


def test_corroborated_mmr_gene_is_recommended():
    maf = ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
           "Tumor_Seq_Allele2\ttumor_vaf\tCONTEXT\tVariant_Classification\n"
           "MLH1\t3\t37053568\tC\tT\t0.35\tACG\tNonsense_Mutation\n")
    vs = parse_any(maf, "x.maf")
    matches = match_evidence(vs, {"SBS6": 0.45, "SBS15": 0.25, "SBS1": 0.30})
    board = build_oncology_board(matches, n_variants=len(vs))
    drugs = [g["drug"] for g in board["supported_therapies"]]
    assert "Pembrolizumab" in drugs


# ------------------------------------------------------------ pipeline

@pytest.mark.skipif(not STAGE_MAF.exists(), reason="run `make stage` first")
def test_full_pipeline_on_stage_file():
    result = analyze(STAGE_MAF.read_text(), STAGE_MAF.name, AnalysisOptions(bootstrap=5))
    sigs = {s["signature"] for s in result["signatures"]["sbs"]}
    assert "SBS3" in sigs
    assert result["clonal_evolution"] is not None
    assert len(result["clonal_evolution"]["clones"]) >= 2
    assert result["oncology_board"]["n_ungrounded_claims"] == 0
    assert result["therapy_rotation"]["available"] is True
    # Every named therapy is cited
    for group in (result["oncology_board"]["supported_therapies"]
                  + result["oncology_board"]["therapies_with_resistance_evidence"]):
        for b in group["biomarkers"]:
            assert b["citation"]["pmid"] or b["citation"]["doi"]


@pytest.mark.skipif(not STAGE_MAF.exists(), reason="run `make stage` first")
def test_pipeline_is_reproducible():
    a = analyze(STAGE_MAF.read_text(), "a.maf", AnalysisOptions(seed=42, bootstrap=5))
    b = analyze(STAGE_MAF.read_text(), "b.maf", AnalysisOptions(seed=42, bootstrap=5))
    assert ([s["signature"] for s in a["signatures"]["sbs"]]
            == [s["signature"] for s in b["signatures"]["sbs"]])
    assert ([c["ccf"] for c in a["clonal_evolution"]["clones"]]
            == [c["ccf"] for c in b["clonal_evolution"]["clones"]])


@pytest.mark.skipif(not STAGE_VCF.exists(), reason="run `make stage` first")
def test_vcf_and_maf_of_the_same_tumour_agree():
    a = analyze(STAGE_MAF.read_text(), "x.maf", AnalysisOptions(bootstrap=0))
    b = analyze(STAGE_VCF.read_text(), "x.vcf", AnalysisOptions(bootstrap=0))
    sa = {s["signature"] for s in a["signatures"]["sbs"]}
    sb = {s["signature"] for s in b["signatures"]["sbs"]}
    # The VCF carries no Variant_Classification, so pathway and evidence output
    # differ, but the signature call must be identical.
    assert sa == sb


# ------------------------------------------------------------ API

def test_api_endpoints():
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/reference").json()["network_calls_at_runtime"] == 0
    assert client.get("/evidence?gene=BRCA1").json()["n_rows"] >= 1

    r = client.post("/analyze", files={"file": ("t.maf", MAF_MIN, "text/plain")},
                    data={"bootstrap": "0", "pathway_permutations": "10"})
    assert r.status_code == 200, r.text
    assert r.json()["input"]["n_variants"] == 2

    assert client.post("/analyze",
                       files={"file": ("t.maf", "garbage", "text/plain")}).status_code == 422
    assert client.post("/analyze",
                       files={"file": ("t.maf", "", "text/plain")}).status_code == 400


# ------------------------------------------------------ robustness regressions

def test_tcga_style_header_with_version_and_blank_lines():
    """Real TCGA MAFs open with '#version 2.4' and may carry blank lines."""
    maf = ("#version 2.4\t\n"
           "\n"
           "Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
           "Tumor_Seq_Allele2\n"
           "\n"
           "TP53\t17\t7577120\tG\tA\n"
           "\n")
    vs = parse_any(maf, "x.maf")
    assert len(vs) == 1 and vs.variants[0].gene == "TP53"


def test_identical_vafs_do_not_warn_or_crash():
    """Duplicate CCF values must not make the mixture ask for more components
    than there are distinct points."""
    import warnings
    maf = ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
           "Tumor_Seq_Allele2\ttumor_vaf\tCONTEXT\n")
    maf += "".join(f"TP53\t17\t{100+i}\tC\tT\t0.3\tACG\n" for i in range(30))
    with warnings.catch_warnings():
        warnings.simplefilter("error", category=UserWarning)
        recon = reconstruct(parse_any(maf, "x.maf"), seed=42)
    assert recon is not None and len(recon.clones) == 1


@pytest.mark.parametrize("text", [
    "",
    "this is not a mutation file",
    "\x00\x01\x02 PK\x03\x04",
    "Hugo_Symbol\tChromosome\n",
])
def test_malformed_input_raises_ingest_error_not_a_crash(text):
    with pytest.raises(IngestError):
        parse_any(text, "x.maf")


@pytest.mark.parametrize("maf,expect", [
    # VAF stored as a percentage
    ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
     "Tumor_Seq_Allele2\ttumor_vaf\nTP53\t17\t100\tG\tA\t35.5\n", 0.355),
    # VAF derived from allele counts
    ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
     "Tumor_Seq_Allele2\tt_ref_count\tt_alt_count\nTP53\t17\t100\tG\tA\t75\t25\n", 0.25),
])
def test_vaf_normalisation(maf, expect):
    assert parse_any(maf, "x.maf").variants[0].vaf == pytest.approx(expect, abs=1e-3)


def test_chr_prefix_and_lowercase_alleles():
    maf = ("Hugo_Symbol\tchromosome\tstart_position\treference_allele\t"
           "tumor_seq_allele2\tCONTEXT\nTP53\tchr17\t7577120\tg\ta\ttGc\n")
    v = parse_any(maf, "x.maf").variants[0]
    assert v.chrom == "17" and v.ref == "G" and v.alt == "A"
    assert v.sbs96 is not None


def test_analysis_never_500s_on_degenerate_input():
    """Everything that parses must produce a response, however degraded."""
    degenerate = [
        # a single variant
        "Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
        "Tumor_Seq_Allele2\nTP53\t17\t100\tG\tA\n",
        # zero sequencing depth
        ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
         "Tumor_Seq_Allele2\tt_ref_count\tt_alt_count\tCONTEXT\n"
         + "".join(f"TP53\t17\t{100+i}\tC\tT\t0\t0\tACG\n" for i in range(20))),
        # NA in every optional field
        ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
         "Tumor_Seq_Allele2\ttumor_vaf\ttotal_cn\tCONTEXT\n"
         + "".join(f"TP53\t17\t{100+i}\tC\tT\tNA\tNA\tNA\n" for i in range(25))),
        # implausible copy number
        ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
         "Tumor_Seq_Allele2\ttumor_vaf\ttotal_cn\tCONTEXT\n"
         + "".join(f"TP53\t17\t{100+i}\tC\tT\t0.3\t40\tACG\n" for i in range(20))),
        # indels only
        ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
         "Tumor_Seq_Allele2\ttumor_vaf\tVariant_Classification\n"
         + "".join(f"BRCA1\t17\t{100+i}\t-\tA\t0.3\tFrame_Shift_Ins\n"
                   for i in range(30))),
        # a multi-allelic VCF record
        ("##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\t"
         "FORMAT\tT\n17\t100\t.\tC\tT,G\t.\tPASS\tCONTEXT=ACG\tAD:AF\t"
         "50,30,20:0.3\n"),
    ]
    for text in degenerate:
        result = analyze(text, "x.maf", AnalysisOptions(bootstrap=0,
                                                        pathway_permutations=10))
        assert "signatures" in result
        assert result["oncology_board"]["n_ungrounded_claims"] == 0


# ------------------------------------------------------------ static + demo

def test_dashboard_and_demo_endpoints():
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)

    r = client.get("/")
    assert r.status_code == 200
    assert "NutriNex" in r.text
    # The board must not depend on anything fetched over the network: stage
    # day is offline.
    for bad in ("http://", "https://cdn", "cdnjs", "unpkg", "jsdelivr",
                "googleapis", "<script src"):
        assert bad not in r.text.replace('href="https://pubmed', ""), bad

    assert client.get("/api").json()["version"]
    assert "fixtures" in client.get("/demo").json()

    d = client.get("/demo/stage_unseen.maf")
    assert d.status_code == 200 and "Hugo_Symbol" in d.text

    # Path traversal and non-fixture types must be refused.
    for bad in ("../app/config.py", "..%2Fapp%2Fconfig.py", "MANIFEST.md"):
        assert client.get(f"/demo/{bad}").status_code in (404, 400)


# ------------------------------------------------------------------ reader
# hardening. Each case below is a shape a real file actually arrives in, taken
# from the adversarial sweep over GDC and cBioPortal exports.

_MINI_MAF = (
    "#version 2.4\n"
    "Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
    "Tumor_Seq_Allele1\tTumor_Seq_Allele2\tt_ref_count\tt_alt_count\tCONTEXT\n"
    "TP53\t17\t7577120\tC\tC\tT\t60\t40\tACG\n"
    "KRAS\t12\t25398284\tC\tC\tA\t70\t30\tTCA\n"
    "BRCA1\t17\t41245466\tG\tG\tT\t80\t20\tCGT\n"
)


def test_reader_accepts_renamed_columns():
    from app.ingest.parse import parse_any
    text = (_MINI_MAF
            .replace("Start_Position", "Start Position")
            .replace("Reference_Allele", "ref.allele")
            .replace("Tumor_Seq_Allele2", "Alternate_Allele")
            .replace("CONTEXT", "sequence context"))
    vs = parse_any(text, "renamed.maf")
    assert len(vs.variants) == 3
    assert len(vs.with_context()) == 3


def test_reader_accepts_comma_separated_and_says_so():
    from app.ingest.parse import parse_any
    vs = parse_any(_MINI_MAF.replace("\t", ","), "excel.csv")
    assert len(vs.variants) == 3
    assert any("comma-separated" in w for w in vs.warnings)


def test_reader_skips_preamble_lines():
    from app.ingest.parse import parse_any
    vs = parse_any("Exported by LIMS\nnot a header\n" + _MINI_MAF, "preamble.maf")
    assert len(vs.variants) == 3
    assert any("preamble" in w for w in vs.warnings)


def test_reader_does_not_mistake_gnomad_af_for_tumour_vaf():
    from app.ingest.parse import _resolve
    cols = _resolve(["Chromosome", "Start_Position", "Reference_Allele",
                     "Tumor_Seq_Allele2", "gnomAD_AF", "gnomAD_non_cancer_AF"])
    assert "vaf" not in cols


def test_reader_discards_a_context_column_that_disagrees_with_the_reference():
    from app.ingest.parse import parse_any
    header = ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
              "Tumor_Seq_Allele2\tCONTEXT\n")
    rows = "".join(f"GENE{i}\t1\t{1000 + i}\tC\tT\tAAA\n" for i in range(40))
    vs = parse_any(header + rows, "lying.maf")
    assert len(vs.variants) == 40
    assert not vs.with_context()
    assert any("disagreed with the reference allele" in w for w in vs.warnings)


def test_reader_decodes_a_gzipped_upload():
    import gzip as _gzip
    from app.ingest.parse import decode_upload, parse_any
    text = decode_upload(_gzip.compress(_MINI_MAF.encode()), "x.maf.gz")
    assert len(parse_any(text, "x.maf").variants) == 3


def test_reader_flags_a_multi_sample_cohort_file():
    from app.ingest.parse import parse_any
    header = ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
              "Tumor_Seq_Allele2\tTumor_Sample_Barcode\n")
    rows = "".join(f"GENE{i}\t1\t{1000 + i}\tC\tT\tSAMPLE_{i % 3}\n" for i in range(30))
    vs = parse_any(header + rows, "cohort.maf")
    assert len(vs.sample_ids) == 3
    assert any("different tumour samples" in w for w in vs.warnings)


def test_reader_reports_a_non_grch37_build():
    from app.ingest.parse import parse_any
    header = ("Chromosome\tStart_Position\tReference_Allele\tTumor_Seq_Allele2\t"
              "NCBI_Build\n")
    vs = parse_any(header + "chr1\t1000\tC\tT\tGRCh38\n", "b38.maf")
    assert vs.genome_builds == ["GRCh38"]
    assert any("GRCh38" in w for w in vs.warnings)


def test_reader_skips_rows_where_the_alternate_repeats_the_reference():
    from app.ingest.parse import parse_any
    header = ("Chromosome\tStart_Position\tReference_Allele\tTumor_Seq_Allele2\n")
    vs = parse_any(header + "1\t1000\tC\tC\n1\t1001\tC\tT\n", "refonly.maf")
    assert len(vs.variants) == 1
    assert any("matched the reference" in w for w in vs.warnings)


# ------------------------------------------------------------- safety gate


def test_clinical_readout_is_withheld_for_a_pooled_cohort_file():
    from app.pipeline import analyze
    header = ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
              "Tumor_Seq_Allele2\tt_ref_count\tt_alt_count\tCONTEXT\t"
              "Tumor_Sample_Barcode\n")
    rows = "".join(
        f"BRCA1\t17\t{41245000 + i}\tC\tT\t60\t40\tACG\tSAMPLE_{i % 4}\n"
        for i in range(200))
    out = analyze(header + rows, "cohort.maf", {})
    board = out["oncology_board"]
    assert board["withheld"] is True
    assert board["supported_therapies"] == []
    assert out["therapy_rotation"]["available"] is False
    # A pooled cohort file now also fails the up-front input-quality check, so
    # the rejection leads the findings rather than the softer withheld notice.
    # Either way nothing clinical may be reported from it.
    assert out["headline_findings"][0]["kind"] in ("input_rejected",
                                                   "not_reportable")
    assert out["input_quality"]["status"] == "rejected"
    assert out["signatures"]["reportable"] is False


def test_clinical_readout_is_withheld_when_there_are_too_few_mutations():
    from app.pipeline import analyze
    header = ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
              "Tumor_Seq_Allele2\tt_ref_count\tt_alt_count\tCONTEXT\n")
    rows = "".join(f"BRCA1\t17\t{41245000 + i}\tC\tT\t60\t40\tACG\n"
                   for i in range(5))
    out = analyze(header + rows, "tiny.maf", {})
    assert out["oncology_board"]["withheld"] is True
    assert "usable mutations" in out["headline_findings"][0]["headline"]


def test_a_normal_single_tumour_is_not_withheld():
    from app.pipeline import analyze
    out = analyze(Path("demo/stage_unseen.maf").read_text(), "stage_unseen.maf", {})
    assert not out["oncology_board"].get("withheld", False)
    assert out["oncology_board"]["n_ungrounded_claims"] == 0


# ------------------------------------------------------------ API surface


def _client():
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


def test_api_index_lists_every_route_that_exists():
    client = _client()
    listed = client.get("/api").json()["endpoints"]
    paths = {p.split(" ", 1)[1] for p in listed}
    from app.main import app
    real = {r.path for r in app.routes if getattr(r, "path", "").startswith("/")}
    missing = {p for p in paths if "{" not in p and p != "/docs"} - real
    assert not missing, f"index advertises routes that do not exist: {missing}"


def test_introspection_endpoints_answer():
    client = _client()
    cfg = client.get("/config").json()
    assert cfg["seeds"]["default"] == 42
    assert cfg["context_sources"]["bundled_builds"], "no context resource bundled"
    assert len(cfg["signature_fitting"]["excluded_signatures"]) == 19

    tables = client.get("/reference/tables").json()
    names = {t["file"] for t in tables["tables"]}
    for required in ("therapy_evidence.tsv", "signature_corroboration.tsv",
                     "variant_impact.tsv", "excluded_signatures.tsv",
                     "baseline_genes_top10.tsv"):
        assert required in names

    sigs = client.get("/signatures").json()
    assert sigs["n_signatures"] == 86 and sigs["n_used_for_fitting"] == 67

    paths = client.get("/pathways").json()
    assert paths["n_pathways"] >= 10 and paths["n_graph_genes"] > 100

    assert client.get("/cohort").json()["available"] is True
    assert client.get("/gates").status_code == 200


def test_parse_endpoint_reports_what_the_reader_found():
    client = _client()
    text = ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
            "Tumor_Seq_Allele2\n"
            "TP53\t17\t7577121\tG\tA\n"
            "KRAS\t12\t25398284\tC\tT\n")
    r = client.post("/parse", files={"file": ("x.maf", text.encode())})
    assert r.status_code == 200
    body = r.json()
    assert body["detected_format"] == "MAF"
    assert body["n_snvs"] == 2
    # No CONTEXT column, but the bundled reference supplies it.
    assert body["context_source_used"] == "GRCh37"
    assert body["resolution_that_would_be_used"] == "SBS96"


def test_cohort_endpoint_analyses_each_sample_separately():
    client = _client()
    header = ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
              "Tumor_Seq_Allele2\tt_ref_count\tt_alt_count\t"
              "Tumor_Sample_Barcode\n")
    rows = "".join(
        f"BRCA1\t17\t{41245000 + i}\tC\tT\t60\t40\tSAMPLE_{i % 3}\n"
        for i in range(60))
    r = client.post("/analyze/cohort",
                    files={"file": ("cohort.maf", (header + rows).encode())},
                    data={"max_samples": "3", "pathway_permutations": "10"})
    assert r.status_code == 200
    body = r.json()
    assert body["input"]["n_samples_in_file"] == 3
    assert len(body["samples"]) == 3
    assert {s["sample_id"] for s in body["samples"]} == {
        "SAMPLE_0", "SAMPLE_1", "SAMPLE_2"}
    # Each result is per-sample, so none may be flagged as a pooled file.
    assert not any(s.get("error") for s in body["samples"])


def test_cohort_endpoint_refuses_a_single_sample_file():
    client = _client()
    text = ("Chromosome\tStart_Position\tReference_Allele\tTumor_Seq_Allele2\t"
            "Tumor_Sample_Barcode\n"
            "17\t7577121\tG\tA\tONLY_ONE\n")
    r = client.post("/analyze/cohort", files={"file": ("x.maf", text.encode())})
    assert r.status_code == 400
    assert "/analyze" in r.json()["detail"]


# ------------------------------------------- context from bundled reference


def test_context_is_derived_when_the_file_has_no_context_column():
    """The bug behind 'works on your sample, not on mine'."""
    from app.ingest.parse import parse_any
    text = ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
            "Tumor_Seq_Allele2\n"
            "TP53\t17\t7577121\tG\tA\n"
            "KRAS\t12\t25398284\tC\tT\n"
            "PIK3CA\t3\t178936091\tG\tA\n")
    vs = parse_any(text, "nocontext.maf")
    assert len(vs.with_context()) == 3
    assert vs.context_source == "GRCh37"


def test_build_is_detected_from_the_alleles_not_a_column():
    """A GRCh38 file with no build column must still resolve to GRCh38."""
    from app.ingest.context import load_resource
    from app.ingest.parse import parse_any
    res38 = load_resource("GRCh38")
    assert res38 is not None
    # Take real GRCh38 positions out of the bundled resource itself, so the
    # test cannot drift from the data.
    rows = []
    for chrom, pos in (("17", 7675088), ("12", 25245350), ("3", 179218303)):
        base = res38.base(chrom, pos)
        if base and base != "N":
            alt = "A" if base != "A" else "G"
            rows.append(f"GENE\tchr{chrom}\t{pos}\t{base}\t{alt}")
    if len(rows) < 2:
        pytest.skip("bundled GRCh38 resource does not cover the probe positions")
    text = ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
            "Tumor_Seq_Allele2\n") + "\n".join(rows) + "\n"
    vs = parse_any(text, "b38.maf")
    assert vs.context_source == "GRCh38"


def test_a_wrong_reference_allele_never_gets_a_context():
    """If the file's reference allele disagrees, no context is invented."""
    from app.ingest.parse import parse_any
    text = ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
            "Tumor_Seq_Allele2\n"
            "TP53\t17\t7577121\tG\tA\n"       # correct
            "FAKE\t17\t7577122\tZ\tA\n")      # impossible base
    vs = parse_any(text, "mixed.maf")
    contexts = {v.gene: v.context for v in vs.variants}
    assert contexts.get("TP53") is not None
    assert contexts.get("FAKE") is None


def test_small_file_keeps_variant_evidence_but_drops_signature_claims():
    from app.pipeline import analyze
    text = ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
            "Tumor_Seq_Allele2\tVariant_Classification\tHGVSp_Short\t"
            "t_ref_count\tt_alt_count\n"
            "PIK3CA\t3\t178936091\tG\tA\tMissense_Mutation\tp.E545K\t58\t42\n"
            "KRAS\t12\t25398284\tC\tA\tMissense_Mutation\tp.G12D\t70\t30\n")
    out = analyze(text, "tiny.maf", {})
    board = out["oncology_board"]
    assert board["withheld"] is True
    assert board["withheld_scope"] == "signature_derived"
    # The observed hotspots still carry their cited evidence.
    assert board["supported_therapies"], "variant-level evidence was lost"
    assert board["n_ungrounded_claims"] == 0


def test_the_no_context_demo_recovers_its_context_from_the_reference():
    """The fixture that used to demonstrate the 6-channel fallback."""
    from app.ingest.parse import parse_any
    path = Path("demo/no_context.maf")
    if not path.exists():
        pytest.skip("run `make demo` first")
    vs = parse_any(path.read_text(encoding="utf-8"), path.name)
    assert "CONTEXT" not in {c.upper() for c in vs.columns_seen}
    assert vs.context_source == "GRCh37"
    assert len(vs.with_context()) / max(1, len(vs.snvs())) > 0.95


def test_synthetic_fixtures_sit_at_real_coordinates():
    """A mutation labelled with a gene must actually be inside that gene."""
    import csv as _csv
    from app.reference_tables import gene_coordinates
    path = Path("demo/stage_unseen.maf")
    if not path.exists():
        pytest.skip("run `make stage` first")
    spans = gene_coordinates()
    inside = outside = 0
    with open(path, encoding="utf-8") as fh:
        next(fh)
        for row in _csv.DictReader(fh, delimiter="\t"):
            span = spans.get((row.get("Hugo_Symbol") or "").upper())
            if not span:
                continue
            pos = int(row["Start_Position"])
            if row["Chromosome"] == span[0] and span[1] <= pos <= span[2]:
                inside += 1
            else:
                outside += 1
    assert inside > 1000
    assert outside / max(1, inside + outside) < 0.05


# --------------------------------------------------------- input quality

def _maf(rows: str, extra_cols: str = "") -> str:
    header = ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
              "Tumor_Seq_Allele2\tt_ref_count\tt_alt_count" + extra_cols + "\n")
    return header + rows


def test_a_real_sample_passes_every_input_check():
    """A genuine TCGA tumour must come back clean, not amber.

    A verdict that flags every real file teaches whoever reads it to ignore
    the verdict, which is worse than not having one.
    """
    from app.pipeline import analyze
    import app.samples as S
    if not S.ids():
        pytest.skip("no bundled samples")
    out = analyze(S.read("melanoma_uv"), "melanoma_uv.maf",
                  AnalysisOptions(bootstrap=0, pathway_permutations=20))
    q = out["input_quality"]
    assert q["status"] == "ok", [c for c in q["checks"] if c["status"] != "pass"]
    assert q["signatures_reportable"] is True
    assert out["signatures"]["reportable"] is True


def test_invented_coordinates_are_rejected_before_any_number_is_reported():
    """The core of the complaint: a wrong file must not show a cosine.

    Positions with reference alleles that do not match the genome cannot be
    real somatic calls. The file is rejected on that alone, and nothing
    derived from it may be marked reportable.
    """
    import random
    from app.pipeline import analyze
    rng = random.Random(11)
    rows = ""
    for i in range(80):
        pos = rng.randint(1_000_000, 120_000_000)
        ref = rng.choice("ACGT")
        alt = rng.choice([b for b in "ACGT" if b != ref])
        rows += f"GENE{i}\t17\t{pos}\t{ref}\t{alt}\t70\t30\n"
    out = analyze(_maf(rows), "invented.maf",
                  AnalysisOptions(bootstrap=0, pathway_permutations=10))
    q = out["input_quality"]
    assert q["status"] == "rejected"
    assert out["signatures"]["reportable"] is False
    assert out["signatures"]["not_reportable_reason"]
    assert out["headline_findings"][0]["kind"] == "input_rejected"
    assert not (out["oncology_board"].get("supported_therapies") or [])
    coord = next(c for c in q["checks"] if c["check"] == "genomic_coordinates")
    assert coord["status"] == "fail"


def test_a_shredded_file_is_rejected_rather_than_partially_believed():
    from app.pipeline import analyze
    rows = "GENE\t1\t\t\t\t1\t1\n" * 90
    rows += "TP53\t17\t7577121\tG\tA\t70\t30\n" * 10
    out = analyze(_maf(rows), "shredded.maf",
                  AnalysisOptions(bootstrap=0, pathway_permutations=10))
    assert out["input_quality"]["status"] == "rejected"
    integrity = next(c for c in out["input_quality"]["checks"]
                     if c["check"] == "row_integrity")
    assert integrity["status"] == "fail"


def test_an_unreadable_file_gets_the_same_verdict_shape():
    """A frontend should need one rendering path, not two."""
    from app.ingest.quality import unreadable
    v = unreadable("MAF is missing a required column for 'chrom'")
    assert v["status"] == "rejected"
    assert v["signatures_reportable"] is False
    assert v["blocking_reasons"]
    assert v["checks"][0]["status"] == "fail"


def test_reference_alleles_are_verified_even_when_context_is_supplied():
    """A file with its own CONTEXT column still gets its coordinates checked.

    Without this, the one check that can tell genuine data from invented data
    would be skipped by exactly the files that look most complete.
    """
    from app.ingest.parse import parse_maf
    import app.samples as S
    if not S.ids():
        pytest.skip("no bundled samples")
    vs = parse_maf(S.read("melanoma_uv"))
    assert vs.reference_positions_checked > 0
    assert vs.reference_agreement is not None
    assert vs.reference_agreement > 0.9


def test_bundled_samples_recover_their_published_etiology():
    """Each shipped tumour must still show the signature it is labelled with."""
    from app.pipeline import analyze
    import app.samples as S
    if not S.ids():
        pytest.skip("no bundled samples")
    failures = []
    for sid in S.ids():
        out = analyze(S.read(sid), sid + ".maf",
                      AnalysisOptions(bootstrap=0, pathway_permutations=10))
        score = S.score_recovery(sid, out)
        if not score["recovered"]:
            failures.append((sid, score["observed_weights"]))
    assert not failures, failures


def test_sample_endpoints_serve_provenance_and_score_the_result():
    from fastapi.testclient import TestClient
    from app.main import app
    import app.samples as S
    if not S.ids():
        pytest.skip("no bundled samples")
    client = TestClient(app)
    index = client.get("/samples")
    assert index.status_code == 200
    body = index.json()
    assert body["n_samples"] == len(S.ids())
    for entry in body["samples"]:
        assert entry["citation"] and entry["sample_barcode"]
        assert entry["available"] is True
    one = client.get("/samples/" + S.ids()[0])
    assert one.status_code == 200
    assert client.get("/samples/does_not_exist").status_code == 404
    run = client.post("/analyze/sample/ovarian_hrd?bootstrap=0")
    assert run.status_code == 200
    payload = run.json()
    assert payload["expectation"]["known"] is True
    assert payload["expectation"]["recovered"] is True
    assert payload["sample"]["study"].startswith("ov_tcga")
