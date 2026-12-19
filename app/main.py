"""NutriNex FastAPI service.

One endpoint does the work:

    POST /analyze   multipart file upload (.maf / .vcf) -> one JSON object

Everything the React/Next frontend needs is in that single response.
"""
from __future__ import annotations

import logging
import os

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.config import REPO_ROOT, SEED
from app.evidence.lookup import load_evidence
from app.ingest.parse import IngestError, decode_upload
from app.ingest.quality import unreadable as unreadable_verdict
from app import pipeline
from app.pipeline import VERSION, AnalysisOptions, analyze
from app.signatures.catalog import load_fitting_catalog, load_sbs_catalog

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("nutrinex")

MAX_UPLOAD_BYTES = int(os.environ.get("NUTRINEX_MAX_UPLOAD_MB", "64")) * 1024 * 1024

app = FastAPI(
    title="NutriNex",
    version=VERSION,
    description=(
        "Somatic mutational signature, clonal evolution and cancer resistance "
        "forecaster. HackKumbh 2026, track MED-03. Research and "
        "decision-support output only; not a diagnosis and not a treatment "
        "recommendation."
    ),
)

# The frontend is deployed separately on Vercel, so the browser calls this
# service cross-origin. Set NUTRINEX_ALLOWED_ORIGINS to a comma-separated list
# to lock this down for a real deployment.
_origins = os.environ.get("NUTRINEX_ALLOWED_ORIGINS", "*")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if _origins == "*" else [o.strip() for o in _origins.split(",")],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


STATIC_DIR = REPO_ROOT / "app" / "static"
DEMO_DIR = REPO_ROOT / "demo"


class ApiPrefix:
    """Let the React app call /api/... on this same server, as it does through
    its development proxy. /api/health and /health reach the same route."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith("/api/"):
            scope = {**scope, "path": scope["path"][4:], "raw_path": scope["path"][4:].encode()}
        await self.inner(scope, receive, send)


app.add_middleware(ApiPrefix)

# The built React app (cd frontend && npm run build).
UI_DIR = REPO_ROOT / "frontend" / "dist"


def _ui(name: str, media_type: str) -> FileResponse:
    path = UI_DIR / name
    if not path.is_file():
        raise HTTPException(404, "The interface has not been built. Run: cd frontend && npm run build")
    # Always revalidated, so a new build shows on the next load.
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": "no-cache"})


@app.get("/", include_in_schema=False)
def root():
    """Serve the React interface, or the built-in board when it is not built."""
    if (UI_DIR / "index.html").is_file():
        return _ui("index.html", "text/html")
    return classic_board()


@app.get("/classic", include_in_schema=False)
def classic_board():
    """The earlier single-file board."""
    index = STATIC_DIR / "dashboard.html"
    if index.exists():
        return FileResponse(index, media_type="text/html")
    return RedirectResponse("/api")


@app.get("/doctor", include_in_schema=False)
@app.get("/doctor/{page:path}", include_in_schema=False)
@app.get("/patient", include_in_schema=False)
@app.get("/patient/{page:path}", include_in_schema=False)
def interface_page(page: str = ""):
    return _ui("index.html", "text/html")


@app.get("/sw.js", include_in_schema=False)
def ui_worker():
    return _ui("sw.js", "text/javascript")


@app.get("/manifest.webmanifest", include_in_schema=False)
def ui_manifest():
    return _ui("manifest.webmanifest", "application/manifest+json")


@app.get("/icon.svg", include_in_schema=False)
def ui_icon():
    return _ui("icon.svg", "image/svg+xml")


app.mount("/assets", StaticFiles(directory=UI_DIR / "assets", check_dir=False), name="assets")


@app.get("/api")
def api_index() -> dict:
    return {
        "service": "NutriNex",
        "version": VERSION,
        "track": "HackKumbh 2026 MED-03",
        "endpoints": {
            "POST /analyze": "upload one tumour's .maf or .vcf, get the full analysis",
            "POST /analyze/cohort": "upload a multi-sample file, get one analysis per sample",
            "POST /parse": "dry run: what the reader finds in a file, without analysing it",
            "GET /": "the built-in oncology decision board",
            "GET /health": "liveness and reference-data check",
            "GET /config": "effective seeds, thresholds and context resources",
            "GET /reference": "what reference data is bundled",
            "GET /reference/tables": "every reference table with row counts",
            "GET /signatures": "the COSMIC catalogue and aetiologies in use",
            "GET /pathways": "the pathway set and interaction graph in use",
            "GET /evidence": "browse the therapy evidence table",
            "GET /cohort": "the bundled TCGA benchmark cohort summary",
            "GET /gates": "the recorded pass/fail gate results",
            "GET /gates/{name}": "one gate result in full",
            "GET /demo": "the bundled demo fixtures",
            "GET /demo/{name}": "one demo fixture",
            "GET /samples": "bundled real TCGA tumours with provenance",
            "GET /samples/{id}": "one sample's provenance, ?download=true for the MAF",
            "POST /analyze/sample/{id}": "analyse a bundled sample and score it "
                                         "against its published aetiology",
            "GET /docs": "interactive OpenAPI docs",
        },
    }


@app.get("/demo/{name}")
def demo_file(name: str):
    """Serve a bundled demo fixture, so the board's demo button works offline."""
    # Resolve and confine to the demo directory: never serve an arbitrary path.
    candidate = (DEMO_DIR / name).resolve()
    if DEMO_DIR.resolve() not in candidate.parents or not candidate.is_file():
        raise HTTPException(status_code=404, detail=f"No demo fixture named {name!r}.")
    if candidate.suffix not in (".maf", ".vcf", ".json"):
        raise HTTPException(status_code=404, detail="Not a demo fixture.")
    return FileResponse(candidate, media_type="text/plain")


@app.get("/demo")
def demo_index() -> dict:
    import json as _json
    manifest = DEMO_DIR / "MANIFEST.json"
    if manifest.exists():
        return _json.loads(manifest.read_text(encoding="utf-8"))
    return {"fixtures": [{"file": p.name} for p in sorted(DEMO_DIR.glob("*.maf"))]}


@app.get("/health")
def health() -> dict:
    """Liveness plus proof the bundled reference data actually loaded."""
    try:
        full = load_sbs_catalog()
        fitting = load_fitting_catalog()
        evidence = load_evidence()
        return {
            "status": "ok",
            "version": VERSION,
            "seed": SEED,
            "cosmic_sbs_signatures": len(full),
            "fitting_candidate_signatures": len(fitting),
            "evidence_rows": len(evidence),
            "offline": True,
        }
    except Exception as exc:  # noqa: BLE001 - health must report, not raise
        log.exception("health check failed")
        return JSONResponse(status_code=503, content={"status": "error", "detail": str(exc)})


@app.get("/reference")
def reference() -> dict:
    from app.config import (
        COSMIC_ID_FILE, COSMIC_SBS_FILE, EVIDENCE_FILE,
        PATHWAY_GRAPH_FILE, PATHWAY_SETS_FILE, SIGNATURE_ETIOLOGY_FILE,
    )
    from app.pathway.aggregate import load_graph, load_pathway_sets

    genes, _ = load_graph()
    sets = load_pathway_sets()
    files = [COSMIC_SBS_FILE, COSMIC_ID_FILE, EVIDENCE_FILE,
             PATHWAY_GRAPH_FILE, PATHWAY_SETS_FILE, SIGNATURE_ETIOLOGY_FILE]
    return {
        "bundled_files": [
            {"name": f.name, "bytes": f.stat().st_size if f.exists() else None}
            for f in files
        ],
        "cosmic_sbs_signatures": len(load_sbs_catalog()),
        "pathway_graph_genes": len(genes),
        "pathways": sorted(sets),
        "evidence_rows": len(load_evidence()),
        "network_calls_at_runtime": 0,
    }


@app.get("/evidence")
def evidence(gene: str | None = None, drug: str | None = None) -> dict:
    rows = load_evidence()
    if gene:
        rows = [r for r in rows if r["gene"].upper() == gene.upper()]
    if drug:
        rows = [r for r in rows if drug.lower() in r["drug"].lower()]
    return {"n_rows": len(rows), "rows": rows}


@app.get("/samples")
def samples_index() -> dict:
    """The bundled real tumours, with provenance and the aetiology each shows.

    Six genuine TCGA tumours, one per documented mutational aetiology. They
    let the frontend offer a working demo with no upload, and they let anyone
    check the engine against a published expectation rather than against
    itself.
    """
    from app import samples as S
    return {
        "n_samples": len(S.manifest()),
        "note": (
            "Real TCGA tumours fetched from the public cBioPortal API and "
            "committed to this repository, so the demo runs offline. Each "
            "carries the signatures its aetiology is expected to produce; "
            "POST /analyze/sample/{id} scores the engine against them."
        ),
        "samples": S.manifest(),
    }


@app.get("/samples/{sample_id}")
def sample_detail(sample_id: str, download: bool = False):
    """One sample's provenance, or the MAF itself with ?download=true."""
    from app import samples as S
    entry = S.get(sample_id)
    if entry is None:
        raise HTTPException(
            status_code=404,
            detail=f"No sample {sample_id!r}. Available: {S.ids()}")
    path = S.path_for(sample_id)
    if path is None:
        raise HTTPException(
            status_code=404,
            detail=f"Sample {sample_id!r} is listed but its file is missing.")
    if download:
        return FileResponse(path, media_type="text/plain", filename=path.name)
    return entry


@app.post("/analyze/sample/{sample_id}")
def analyze_sample(sample_id: str, seed: int = SEED, bootstrap: int = 20) -> dict:
    """Run the full pipeline over one bundled sample and score the result.

    Identical to POST /analyze on the same file, with one addition: the
    response carries `expectation`, which says what the literature predicts
    for this tumour and whether the engine recovered it. That turns the demo
    into a test anyone can repeat.
    """
    from app import samples as S
    text = S.read(sample_id)
    if text is None:
        raise HTTPException(
            status_code=404,
            detail=f"No sample {sample_id!r}. Available: {S.ids()}")
    entry = S.get(sample_id) or {}
    try:
        result = analyze(text, entry.get("file"),
                         AnalysisOptions(seed=seed, bootstrap=max(0, bootstrap)))
    except IngestError as exc:
        raise HTTPException(status_code=422, detail=unreadable_verdict(str(exc))) from exc
    result["sample"] = entry
    result["expectation"] = S.score_recovery(sample_id, result)
    return result


@app.post("/analyze")
async def analyze_endpoint(
    file: UploadFile = File(..., description="A .maf or .vcf somatic mutation file"),
    seed: int = Form(SEED),
    purity: float | None = Form(None),
    bootstrap: int = Form(20),
    pathway_permutations: int = Form(200),
    include_raw_profile: bool = Form(True),
) -> dict:
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=(
                f"File is {len(raw) / 1e6:.1f} MB; the limit is "
                f"{MAX_UPLOAD_BYTES / 1e6:.0f} MB. Raise NUTRINEX_MAX_UPLOAD_MB "
                f"to allow larger uploads."
            ),
        )

    try:
        text = decode_upload(raw, file.filename)
    except IngestError as exc:
        raise HTTPException(status_code=422, detail=unreadable_verdict(str(exc))) from exc
    options = AnalysisOptions(
        seed=seed,
        purity=purity,
        bootstrap=max(0, bootstrap),
        pathway_permutations=max(0, pathway_permutations),
        include_raw_profile=include_raw_profile,
    )

    try:
        result = analyze(text, file.filename, options)
    except IngestError as exc:
        raise HTTPException(status_code=422, detail=unreadable_verdict(str(exc))) from exc
    except Exception as exc:  # noqa: BLE001
        log.exception("analysis failed for %s", file.filename)
        raise HTTPException(
            status_code=500,
            detail=f"Analysis failed: {type(exc).__name__}: {exc}",
        ) from exc

    log.info(
        "analysed %s: %d variants, %d signatures, %s clones, %d evidence rows, %.0f ms",
        file.filename,
        result["input"]["n_variants"],
        len(result["signatures"]["sbs"]),
        (result["clonal_evolution"] or {}).get("n_clones", "no"),
        result["oncology_board"]["evidence_table"]["rows_matched_by_this_tumour"],
        result["timings_ms"]["total_ms"],
    )
    return result

# --------------------------------------------------------------- introspection


@app.get("/config")
def config_endpoint() -> dict:
    """Every tunable the engine runs on, and where context can come from.

    Exposed because the reproducibility criterion asks for fixed, logged seeds
    and because an operator debugging a file needs to know which reference
    builds are available without reading the source.
    """
    from app import config as cfg
    from app.ingest import context as ctx

    resources = {}
    for build, path in ctx.available_resources().items():
        try:
            res = ctx.load_resource(build)
            resources[build] = {
                "file": path.name,
                "bytes": path.stat().st_size,
                "bases_covered": res.n_bases if res else None,
            }
        except Exception as exc:  # noqa: BLE001
            resources[build] = {"file": path.name, "error": str(exc)}

    fasta = os.environ.get("NUTRINEX_GENOME_FASTA")
    return {
        "version": VERSION,
        "seeds": {"default": cfg.SEED, "protocol": list(cfg.SEEDS)},
        "signature_fitting": {
            "forward_selection_min_gain": cfg.FORWARD_SELECTION_MIN_GAIN,
            "min_signature_weight": cfg.MIN_SIGNATURE_WEIGHT,
            "max_signatures_per_sample": cfg.MAX_SIGNATURES_PER_SAMPLE,
            "excluded_signatures": sorted(cfg.ARTEFACT_SIGNATURES),
        },
        "clonal": {
            "branch_ccf_ceiling": cfg.BRANCH_CCF_CEILING,
            "trunk_ccf_floor": cfg.TRUNK_CCF_FLOOR,
            "min_cluster_mutations": cfg.MIN_CLUSTER_MUTATIONS,
            "max_clones": cfg.MAX_CLONES,
        },
        "confidence_gate": {
            "min_mutations_for_signature_readout": pipeline.MIN_MUTATIONS_FOR_CLINICAL_READOUT,
            "min_reconstruction_cosine": pipeline.MIN_COSINE_FOR_CLINICAL_READOUT,
            "min_weight_for_headline": pipeline.MIN_WEIGHT_FOR_HEADLINE,
        },
        "context_sources": {
            "bundled_builds": resources,
            "genome_fasta_override": fasta or None,
            "note": (
                "A file without a CONTEXT column has its trinucleotide context "
                "read from these bundled builds. The build is chosen by checking "
                "the file's own reference alleles, not by trusting a column."
            ),
        },
        "max_upload_bytes": MAX_UPLOAD_BYTES,
    }


@app.get("/reference/tables")
def reference_tables() -> dict:
    """Every bundled reference table, with row counts."""
    from app.reference_tables import table_manifest
    tables = table_manifest()
    return {
        "tables": tables,
        "total_bytes": sum(t["bytes"] for t in tables),
        "note": (
            "Every clinical and biological rule the engine applies is a row in "
            "one of these files, with its own source, rather than a literal in "
            "the code. Nothing is fetched at runtime."
        ),
    }


@app.get("/signatures")
def signatures_endpoint(q: str | None = None) -> dict:
    """The COSMIC catalogue in use, with proposed aetiologies."""
    from app.pipeline import _signature_etiology

    catalog = load_sbs_catalog()
    fitting = load_fitting_catalog()
    etio = _signature_etiology()
    fitting_names = set(fitting.signatures)
    rows = []
    for name in catalog.signatures:
        meta = etio.get(name, {})
        if q and q.lower() not in name.lower() and \
                q.lower() not in str(meta.get("proposed_etiology", "")).lower():
            continue
        rows.append({
            "signature": name,
            "used_for_fitting": name in fitting_names,
            "proposed_etiology": meta.get("proposed_etiology"),
            "dna_repair_defect": meta.get("dna_repair_defect") or None,
            "treatment_exposure": meta.get("treatment_exposure") or None,
        })
    return {
        "catalogue": catalog.name,
        "channels": 96,
        "n_signatures": len(catalog.signatures),
        "n_used_for_fitting": len(fitting_names),
        "signatures": rows,
    }


@app.get("/pathways")
def pathways_endpoint() -> dict:
    """The pathway set and the interaction graph the propagation runs over."""
    import numpy as _np

    from app.pathway.aggregate import load_graph, load_pathway_sets

    pathways = load_pathway_sets()
    genes, adjacency = load_graph()
    return {
        "n_pathways": len(pathways),
        "n_graph_genes": len(genes),
        "n_graph_edges": int(_np.count_nonzero(adjacency) // 2),
        "pathways": [
            {"pathway": name, "n_members": len(members),
             "members": sorted(members)}
            for name, members in sorted(pathways.items())
        ],
    }


@app.get("/cohort")
def cohort_endpoint() -> dict:
    """Summary of the bundled benchmark cohort."""
    from app.config import DATA_DIR
    import csv as _csv

    directory = DATA_DIR / "cohorts"
    labels_path = directory / "labels.tsv"
    if not labels_path.exists():
        return {"available": False,
                "note": f"no cohort bundled in {directory}"}
    counts: dict[str, int] = {}
    with open(labels_path, encoding="utf-8") as fh:
        for row in _csv.DictReader(fh, delimiter="\t"):
            label = (row.get("label") or "").strip()
            if label:
                counts[label] = counts.get(label, 0) + 1
    provenance = directory / "PROVENANCE.md"
    files = [{"file": p.name, "bytes": p.stat().st_size}
             for p in sorted(directory.glob("*")) if p.is_file()]
    return {
        "available": True,
        "n_samples": sum(counts.values()),
        "classes": dict(sorted(counts.items())),
        "files": files,
        "provenance": (provenance.read_text(encoding="utf-8")
                       if provenance.exists() else None),
    }


@app.get("/gates")
def gates_endpoint() -> dict:
    """The recorded pass/fail gate results, as written by run_eval.py.

    Serving these from the API means a judge can see the evidence without a
    terminal, and they are read from disk rather than restated here, so they
    cannot drift from what the evaluation actually produced.
    """
    import json as _json

    results_dir = REPO_ROOT / "results"
    out: dict[str, object] = {"results_directory": str(results_dir), "runs": {}}
    if not results_dir.exists():
        out["note"] = "no results yet; run `python run_eval.py`"
        return out
    for path in sorted(results_dir.glob("*.json")):
        try:
            payload = _json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            out["runs"][path.stem] = {"error": str(exc)}  # type: ignore[index]
            continue
        if isinstance(payload, dict):
            summary = {k: v for k, v in payload.items()
                       if not isinstance(v, (list, dict))}
            summary["_keys"] = sorted(payload.keys())
        else:
            summary = {"type": type(payload).__name__}
        out["runs"][path.stem] = {  # type: ignore[index]
            "file": path.name,
            "bytes": path.stat().st_size,
            "summary": summary,
        }
    return out


@app.get("/gates/{name}")
def gate_detail(name: str) -> dict:
    """One gate result in full, nested values included. `/gates` lists the names."""
    import json as _json

    # Same confinement as /demo/{name}: never serve a path outside results/.
    results_dir = (REPO_ROOT / "results").resolve()
    candidate = (results_dir / f"{name}.json").resolve()
    if candidate.parent != results_dir or not candidate.is_file():
        raise HTTPException(status_code=404, detail=f"No recorded result named {name!r}.")
    try:
        payload = _json.loads(candidate.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise HTTPException(status_code=500, detail=f"{name}.json is not valid JSON: {exc}") from exc
    return payload if isinstance(payload, dict) else {"rows": payload}


# ------------------------------------------------------------------ parsing


@app.post("/parse")
async def parse_endpoint(
    file: UploadFile = File(..., description="A .maf or .vcf to inspect"),
) -> dict:
    """Dry run the reader without analysing, to see what a file gives you.

    This is the endpoint to reach for when a file "does not work": it reports
    which columns were recognised, which were not, what the reader had to
    derive, and every warning the analysis would raise, without spending the
    time on a full analysis.
    """
    from app.ingest.parse import parse_any

    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File is too large.")
    try:
        text = decode_upload(raw, file.filename)
        vs = parse_any(text, file.filename)
    except IngestError as exc:
        raise HTTPException(status_code=422,
                            detail=f"Could not read this file: {exc}") from exc

    snvs = vs.snvs()
    return {
        "filename": file.filename,
        "detected_format": vs.source_format,
        "columns_seen": vs.columns_seen,
        "n_variants": len(vs.variants),
        "n_snvs": len(snvs),
        "n_indels": len(vs.indels()),
        "n_snvs_with_trinucleotide_context": len(vs.with_context()),
        "n_variants_with_vaf": len(vs.with_vaf()),
        "sample_ids": vs.sample_ids,
        "genome_builds_declared": vs.genome_builds,
        "context_source_used": vs.context_source,
        "resolution_that_would_be_used": (
            "SBS96" if vs.with_context() else "SBS6"),
        "warnings": vs.warnings,
    }


@app.post("/analyze/cohort")
async def analyze_cohort_endpoint(
    file: UploadFile = File(..., description="A multi-sample .maf"),
    seed: int = Form(SEED),
    max_samples: int = Form(50),
    bootstrap: int = Form(0),
    pathway_permutations: int = Form(50),
) -> dict:
    """Analyse a multi-sample file one tumour at a time.

    A whole-cohort data_mutations.txt is a perfectly reasonable thing to
    upload, and pooling it into one profile is never the right answer: the
    result belongs to no patient. This splits on Tumor_Sample_Barcode and
    returns a per-sample result, so the file is usable rather than refused.

    Bootstrap and permutation defaults are lower than /analyze because this
    runs the pipeline once per sample.
    """
    from app.ingest.parse import parse_any

    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File is too large.")
    try:
        text = decode_upload(raw, file.filename)
        probe = parse_any(text, file.filename)
    except IngestError as exc:
        raise HTTPException(status_code=422,
                            detail=f"Could not read this file: {exc}") from exc

    if len(probe.sample_ids) <= 1:
        raise HTTPException(
            status_code=400,
            detail=(
                "This file holds "
                f"{len(probe.sample_ids) or 'no'} sample barcode(s). Use "
                "POST /analyze for a single tumour."
            ),
        )

    max_samples = max(1, min(int(max_samples), 500))
    chosen = probe.sample_ids[:max_samples]

    # Split the text by barcode once, reusing the reader rather than
    # reimplementing it.
    lines = [ln for ln in text.splitlines()
             if not ln.startswith("#") and ln.strip()]
    header = lines[0]
    cols = [c.strip().strip('"').lower() for c in header.split("\t")]
    idx = next((cols.index(n) for n in
                ("tumor_sample_barcode", "sample_id", "sample", "tumor_sample_id")
                if n in cols), None)
    if idx is None:
        raise HTTPException(status_code=400,
                            detail="No Tumor_Sample_Barcode column to split on.")

    wanted = set(chosen)
    rows: dict[str, list[str]] = {s: [] for s in chosen}
    for line in lines[1:]:
        parts = line.split("\t")
        if idx < len(parts):
            sid = parts[idx].strip()
            if sid in wanted:
                rows[sid].append(line)

    options = AnalysisOptions(seed=seed, bootstrap=max(0, bootstrap),
                              pathway_permutations=max(0, pathway_permutations),
                              include_raw_profile=False)
    samples = []
    for sid in chosen:
        if not rows[sid]:
            continue
        sample_text = header + "\n" + "\n".join(rows[sid]) + "\n"
        try:
            result = analyze(sample_text, f"{sid}.maf", options)
        except Exception as exc:  # noqa: BLE001
            samples.append({"sample_id": sid, "error":
                            f"{type(exc).__name__}: {exc}"})
            continue
        board = result["oncology_board"]
        samples.append({
            "sample_id": sid,
            "n_variants": result["input"]["n_variants"],
            "resolution": result["signatures"]["resolution"],
            "reconstruction_cosine": result["signatures"][
                "reconstruction_cosine_similarity"],
            "signatures": [
                {"signature": x["signature"], "weight": x["weight"]}
                for x in result["signatures"]["sbs"]
            ],
            "n_clones": (result["clonal_evolution"] or {}).get("n_clones"),
            "clones": (result["clonal_evolution"] or {}).get("clones"),
            "significant_pathways": [
                p["pathway"] for p in result["pathways"].get("pathways", [])
                if p.get("significant")
            ],
            "supported_therapies": [
                t.get("drug") for t in (board.get("supported_therapies") or [])
            ],
            "n_ungrounded_claims": board.get("n_ungrounded_claims"),
            "withheld": board.get("withheld", False),
            "headline": (result["headline_findings"][0]["headline"]
                         if result["headline_findings"] else None),
            "warnings": result["warnings"],
        })

    return {
        "nutrinex_version": VERSION,
        "seed": seed,
        "input": {
            "filename": file.filename,
            "n_samples_in_file": len(probe.sample_ids),
            "n_samples_analysed": len(samples),
            "max_samples": max_samples,
        },
        "samples": samples,
        "note": (
            "Each sample was analysed on its own. Nothing here is pooled, "
            "because a pooled profile belongs to no patient."
        ),
    }
