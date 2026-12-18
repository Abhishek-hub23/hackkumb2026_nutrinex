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

from app.config import REPO_ROOT, SEED
from app.evidence.lookup import load_evidence
from app.ingest.parse import IngestError, decode_upload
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


@app.get("/")
def root():
    """Serve the built-in board. The React frontend replaces this; until then
    there is still something a judge can click."""
    index = STATIC_DIR / "dashboard.html"
    if index.exists():
        return FileResponse(index, media_type="text/html")
    return RedirectResponse("/api")


@app.get("/api")
def api_index() -> dict:
    return {
        "service": "NutriNex",
        "version": VERSION,
        "track": "HackKumbh 2026 MED-03",
        "endpoints": {
            "POST /analyze": "upload a .maf or .vcf, get the full analysis",
            "GET /": "the built-in oncology decision board",
            "GET /health": "liveness and reference-data check",
            "GET /reference": "what reference data is bundled",
            "GET /evidence": "browse the therapy evidence table",
            "GET /demo/{name}": "the bundled demo fixtures",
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
        raise HTTPException(status_code=422, detail=f"Could not read this file: {exc}") from exc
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
        raise HTTPException(status_code=422, detail=f"Could not read this file: {exc}") from exc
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
