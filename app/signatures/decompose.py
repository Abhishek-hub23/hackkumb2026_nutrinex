"""Deterministic signature assignment: sparse NNLS with greedy forward selection.

Why not plain NNLS over all 86 COSMIC signatures: the catalogue is highly
collinear (SBS3, SBS5 and SBS40 are all broad and flat), so an unconstrained
fit spreads weight across many correlated signatures and the recovered weight
vector has poor cosine similarity to the truth even when the reconstruction is
near-perfect. Forward selection with a minimum-gain threshold, followed by a
backward pruning pass, recovers a sparse set that matches how the tumour was
actually generated.

The procedure is fully deterministic -- no random state -- so the same input
always gives the same answer. A standalone NMF path is also provided for de-novo
extraction across a cohort.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import nnls

from app.config import (
    FORWARD_SELECTION_MIN_GAIN,
    MAX_SIGNATURES_PER_SAMPLE,
    MIN_SIGNATURE_WEIGHT,
    SEED,
)
from app.signatures.catalog import Catalog


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    a = np.asarray(a, dtype=float).ravel()
    b = np.asarray(b, dtype=float).ravel()
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na == 0 or nb == 0:
        return 0.0
    return float(np.clip(np.dot(a, b) / (na * nb), -1.0, 1.0))


@dataclass
class SignatureFit:
    """The result of assigning reference signatures to one sample."""

    signatures: list[str]
    weights: dict[str, float]  # proportion of the mutation burden, sums to ~1
    counts: dict[str, float]  # absolute mutations attributed
    weight_vector: np.ndarray  # dense, aligned to catalog.signatures
    catalog_signatures: tuple[str, ...]
    reconstruction_cosine: float
    reconstructed: np.ndarray
    n_mutations: float
    resolution: str
    notes: list[str] = field(default_factory=list)

    def top(self, k: int = 5) -> list[tuple[str, float]]:
        return sorted(self.weights.items(), key=lambda kv: -kv[1])[:k]


def _fit_subset(target: np.ndarray, catalog: Catalog, idx: list[int]) -> tuple[np.ndarray, float]:
    """Non-negative least squares over a subset of signature columns."""
    if not idx:
        return np.zeros(0), 0.0
    sub = catalog.matrix[:, idx]
    coef, _ = nnls(sub, target)
    recon = sub @ coef
    return coef, cosine_similarity(recon, target)


def assign_signatures(
    counts: np.ndarray,
    catalog: Catalog,
    *,
    min_gain: float = FORWARD_SELECTION_MIN_GAIN,
    max_signatures: int = MAX_SIGNATURES_PER_SAMPLE,
    min_weight: float = MIN_SIGNATURE_WEIGHT,
    resolution: str = "SBS96",
    restrict_to: list[str] | None = None,
) -> SignatureFit:
    """Assign reference signatures to one mutation-count vector.

    restrict_to narrows the candidate set (used for cohort-level fitting where
    the tumour type is known). It is never keyed to a specific input file.
    """
    counts = np.asarray(counts, dtype=float).ravel()
    total = float(counts.sum())
    notes: list[str] = []

    if restrict_to:
        keep = [s for s in restrict_to if s in catalog.signatures]
        catalog = catalog.subset(keep)

    n_sig = len(catalog.signatures)
    if total <= 0:
        return SignatureFit(
            signatures=[], weights={}, counts={},
            weight_vector=np.zeros(n_sig),
            catalog_signatures=catalog.signatures,
            reconstruction_cosine=0.0,
            reconstructed=np.zeros_like(counts),
            n_mutations=0.0, resolution=resolution,
            notes=["No mutations to decompose."],
        )

    target = counts / total  # fit on the normalised profile

    # ---- greedy forward selection -------------------------------------
    selected: list[int] = []
    best_cos = 0.0
    remaining = list(range(n_sig))

    while len(selected) < max_signatures and remaining:
        cand_best, cand_cos = None, best_cos
        for j in remaining:
            _, cos = _fit_subset(target, catalog, selected + [j])
            if cos > cand_cos + 1e-12:
                cand_best, cand_cos = j, cos
        if cand_best is None:
            break
        gain = cand_cos - best_cos
        # The first signature is always admitted; later ones must earn their place.
        if selected and gain < min_gain:
            break
        selected.append(cand_best)
        remaining.remove(cand_best)
        best_cos = cand_cos

    selected.sort()

    # ---- backward pruning ---------------------------------------------
    # Drop any selected signature whose removal costs less than min_gain, and
    # any that ends up below the minimum weight threshold.
    improved = True
    while improved and len(selected) > 1:
        improved = False
        coef, cos_full = _fit_subset(target, catalog, selected)
        for pos in range(len(selected)):
            trial = selected[:pos] + selected[pos + 1:]
            _, cos_trial = _fit_subset(target, catalog, trial)
            if cos_full - cos_trial < min_gain:
                selected = trial
                improved = True
                break

    coef, recon_cos = _fit_subset(target, catalog, selected)

    # ---- weight floor ---------------------------------------------------
    if coef.size:
        prop = coef / coef.sum() if coef.sum() > 0 else coef
        keep_mask = prop >= min_weight
        if keep_mask.any() and not keep_mask.all():
            selected = [s for s, k in zip(selected, keep_mask) if k]
            coef, recon_cos = _fit_subset(target, catalog, selected)

    # ---- package ---------------------------------------------------------
    weight_vector = np.zeros(n_sig)
    coef_sum = float(coef.sum()) if coef.size else 0.0
    if coef_sum > 0:
        for j, c in zip(selected, coef):
            weight_vector[j] = c / coef_sum

    sig_names = [catalog.signatures[j] for j in selected]
    weights = {catalog.signatures[j]: float(weight_vector[j]) for j in selected}
    abs_counts = {s: float(w * total) for s, w in weights.items()}
    reconstructed = (catalog.matrix @ weight_vector) * total

    if recon_cos < 0.85:
        notes.append(
            f"Reconstruction cosine is only {recon_cos:.3f}; this profile is not well "
            "explained by the COSMIC catalogue (low mutation count, or an unusual "
            "sequencing artefact)."
        )
    if total < 200:
        notes.append(
            f"Only {int(total)} mutations in the profile. Signature weight "
            f"estimates below roughly 200 mutations carry wide uncertainty: "
            f"treat the ordering as indicative and check bootstrap_stability "
            f"before acting on any single signature."
        )

    return SignatureFit(
        signatures=sig_names,
        weights=weights,
        counts=abs_counts,
        weight_vector=weight_vector,
        catalog_signatures=catalog.signatures,
        reconstruction_cosine=recon_cos,
        reconstructed=reconstructed,
        n_mutations=total,
        resolution=resolution,
        notes=notes,
    )


def bootstrap_stability(
    counts: np.ndarray,
    catalog: Catalog,
    *,
    n_boot: int = 20,
    seed: int = SEED,
    **kwargs,
) -> dict[str, float]:
    """How often each signature survives resampling of the mutation counts.

    Multinomial resampling of the observed counts, refit each time. Returns the
    selection frequency per signature. Seeded, so it reproduces exactly.
    """
    counts = np.asarray(counts, dtype=float).ravel()
    total = int(counts.sum())
    if total <= 0 or n_boot <= 0:
        return {}
    rng = np.random.default_rng(seed)
    p = counts / total
    hits: dict[str, int] = {}
    for _ in range(n_boot):
        resampled = rng.multinomial(total, p).astype(float)
        fit = assign_signatures(resampled, catalog, **kwargs)
        for s in fit.signatures:
            hits[s] = hits.get(s, 0) + 1
    return {s: n / n_boot for s, n in sorted(hits.items(), key=lambda kv: -kv[1])}


def denovo_nmf(
    matrix: np.ndarray,
    n_components: int,
    *,
    seed: int = SEED,
) -> tuple[np.ndarray, np.ndarray]:
    """De-novo NMF extraction across a cohort (channels x samples).

    Returns (signatures channels x k, exposures k x samples). Used for cohort
    analysis; single-sample stage inputs use the reference-fitting path above.
    """
    from sklearn.decomposition import NMF

    model = NMF(
        n_components=n_components,
        init="nndsvda",
        solver="mu",
        beta_loss="kullback-leibler",
        max_iter=2000,
        random_state=seed,
    )
    W = model.fit_transform(np.asarray(matrix, dtype=float).T + 1e-9)  # samples x k
    H = model.components_  # k x channels
    signatures = H.T
    colsum = signatures.sum(axis=0, keepdims=True)
    colsum[colsum == 0] = 1.0
    return signatures / colsum, W.T


def match_denovo_to_cosmic(
    denovo: np.ndarray, catalog: Catalog
) -> list[tuple[str, float]]:
    """Best-matching COSMIC signature for each de-novo component."""
    out = []
    for k in range(denovo.shape[1]):
        sims = [cosine_similarity(denovo[:, k], catalog.matrix[:, j])
                for j in range(len(catalog.signatures))]
        j = int(np.argmax(sims))
        out.append((catalog.signatures[j], float(sims[j])))
    return out
