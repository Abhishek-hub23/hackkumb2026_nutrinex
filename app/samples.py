"""The bundled sample tumours, and what is known about each one.

Six real TCGA tumours ship with the service, one per well-documented
mutational aetiology, so the API can be demonstrated and checked without
anyone having to find a file first. Each one carries the study it came from,
the sample barcode, the aetiology reported in the literature, the COSMIC
signatures that aetiology is expected to produce, and the paper to cite.

They exist to be checked, not just shown: `expected_signatures` is what the
engine's answer is scored against by scripts/check_agent.py, so a sample that
stops being recovered is a visible failure rather than a quiet one.

Rebuild with scripts/fetch_sample_tumours.py.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from app.config import DATA_DIR

SAMPLES_DIR = Path(DATA_DIR) / "samples"
MANIFEST = SAMPLES_DIR / "SAMPLES.json"


@lru_cache(maxsize=1)
def manifest() -> list[dict]:
    """Every bundled sample, with its provenance. Empty if none are shipped."""
    if not MANIFEST.exists():
        return []
    data = json.loads(MANIFEST.read_text())
    out = []
    for entry in data.get("samples", []):
        path = SAMPLES_DIR / entry["file"]
        out.append({**entry,
                    "available": path.exists(),
                    "bytes": path.stat().st_size if path.exists() else 0})
    return out


def ids() -> list[str]:
    return [s["id"] for s in manifest()]


def get(sample_id: str) -> dict | None:
    for s in manifest():
        if s["id"] == sample_id:
            return s
    return None


def path_for(sample_id: str) -> Path | None:
    s = get(sample_id)
    if not s:
        return None
    p = SAMPLES_DIR / s["file"]
    return p if p.exists() else None


def read(sample_id: str) -> str | None:
    p = path_for(sample_id)
    return p.read_text(encoding="utf-8", errors="replace") if p else None


def score_recovery(sample_id: str, result: dict) -> dict:
    """Did the engine recover the aetiology this tumour is known for?

    Returns the expected signatures, what was actually fitted, and a verdict.
    A sample is `recovered` when any expected signature carries a weight of at
    least 5%, which is the level below which a signature is not claimed
    anywhere else in this service either.
    """
    s = get(sample_id)
    if not s:
        return {"known": False}
    expected = s.get("expected_signatures") or []
    weights = {d["signature"]: d["weight"]
               for d in (result.get("signatures") or {}).get("sbs", [])}
    hits = {sig: round(weights.get(sig, 0.0), 4) for sig in expected}
    best = max(hits.values()) if hits else 0.0
    return {
        "known": True,
        "expected_etiology": s.get("expected_etiology"),
        "expected_signatures": expected,
        "observed_weights": hits,
        "combined_weight": round(sum(hits.values()), 4),
        "top_fitted_signature": max(weights, key=weights.get) if weights else None,
        "recovered": best >= 0.05,
        "citation": s.get("citation"),
    }
