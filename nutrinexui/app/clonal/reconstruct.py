"""Clonal evolution reconstruction from VAF and copy number.

Pipeline:
  1. Estimate tumour purity from the VAF distribution (or take it as given).
  2. Convert each mutation's VAF into a cancer cell fraction (CCF), correcting
     for local total copy number and mutation multiplicity.
  3. Cluster mutations into subclones in CCF space.
  4. Order clusters into a trunk/branch tree by the pigeonhole principle.
  5. Emit fishplot-ready series.

The clustering is a seeded 1-D Gaussian-mixture fit with a BIC model search, so
the number of clones is inferred rather than assumed, and the result is
reproducible from the logged seed.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from app.config import (
    BRANCH_CCF_CEILING,
    MAX_CLONES,
    MIN_CLUSTER_MUTATIONS,
    SEED,
    TRUNK_CCF_FLOOR,
)
from app.ingest.parse import Variant, VariantSet

DEFAULT_PURITY = 0.8
DEFAULT_TOTAL_CN = 2


@dataclass
class ClonalMutation:
    variant: Variant
    vaf: float
    total_cn: int
    multiplicity: int
    ccf: float
    cluster: int = -1


@dataclass
class Clone:
    clone_id: int
    ccf: float
    ccf_sd: float
    n_mutations: int
    role: str  # "trunk" | "branch" | "subclone"
    parent: int | None
    genes: list[str] = field(default_factory=list)
    driver_genes: list[str] = field(default_factory=list)
    signature_weights: dict[str, float] = field(default_factory=dict)
    label: str = ""

    def to_dict(self) -> dict:
        return {
            "clone_id": self.clone_id,
            "label": self.label,
            "role": self.role,
            "parent": self.parent,
            "ccf": round(self.ccf, 4),
            "ccf_sd": round(self.ccf_sd, 4),
            "n_mutations": self.n_mutations,
            "genes": self.genes[:40],
            "driver_genes": self.driver_genes,
            "signature_weights": {k: round(v, 4) for k, v in self.signature_weights.items()},
        }


@dataclass
class ClonalReconstruction:
    purity: float
    purity_source: str
    clones: list[Clone]
    mutations: list[ClonalMutation]
    fishplot: dict
    tree_edges: list[tuple[int | None, int]]
    seed: int
    warnings: list[str] = field(default_factory=list)

    @property
    def trunk(self) -> Clone | None:
        for c in self.clones:
            if c.role == "trunk":
                return c
        return self.clones[0] if self.clones else None

    @property
    def branches(self) -> list[Clone]:
        return [c for c in self.clones if c.role != "trunk"]

    def to_dict(self) -> dict:
        # Binned server-side so the board can draw the observed VAF/CCF
        # distributions without shipping every mutation in the response.
        def _hist(values: list[float]) -> dict:
            counts, _ = np.histogram(np.clip(values, 0.0, 1.0),
                                     bins=20, range=(0.0, 1.0))
            return {"n_bins": 20, "range": [0.0, 1.0],
                    "counts": [int(c) for c in counts]}

        return {
            "purity": round(self.purity, 4),
            "purity_source": self.purity_source,
            "n_clones": len(self.clones),
            "clones": [c.to_dict() for c in self.clones],
            "tree_edges": [{"parent": p, "child": c} for p, c in self.tree_edges],
            "fishplot": self.fishplot,
            "vaf_histogram": _hist([m.vaf for m in self.mutations]),
            "ccf_histogram": _hist([m.ccf for m in self.mutations]),
            "seed": self.seed,
            "warnings": self.warnings,
        }


# --------------------------------------------------------------- purity


def estimate_purity(vafs: np.ndarray, total_cns: np.ndarray) -> tuple[float, str]:
    """Estimate purity from the clonal peak of the VAF distribution.

    For a heterozygous mutation on diploid, fully clonal DNA, VAF = purity/2,
    so the highest well-populated VAF mode among diploid sites puts a floor on
    purity. We use a high percentile of diploid VAFs, which is robust to the
    long low-VAF subclonal tail.
    """
    diploid = vafs[(total_cns == 2) | (total_cns <= 0)]
    pool = diploid if diploid.size >= 20 else vafs
    if pool.size == 0:
        return DEFAULT_PURITY, "default (no VAFs available)"
    # The 90th percentile approximates the clonal heterozygous peak without
    # chasing single outlier reads.
    peak = float(np.percentile(pool, 90))
    purity = float(np.clip(2.0 * peak, 0.05, 1.0))
    return purity, f"estimated from VAF distribution (clonal peak {peak:.3f})"


# --------------------------------------------------------------- CCF


def vaf_to_ccf(
    vaf: float, total_cn: int, purity: float, multiplicity: int = 1
) -> float:
    """Copy-number-corrected cancer cell fraction.

    CCF = VAF * (purity*total_cn + 2*(1 - purity)) / (purity * multiplicity)
    """
    total_cn = total_cn if total_cn and total_cn > 0 else DEFAULT_TOTAL_CN
    denom = purity * max(multiplicity, 1)
    if denom <= 0:
        return 0.0
    ploidy_term = purity * total_cn + 2.0 * (1.0 - purity)
    return float(vaf * ploidy_term / denom)


def _infer_multiplicity(vaf: float, total_cn: int, purity: float) -> int:
    """Pick the mutation copy number whose implied CCF is closest to <=1.

    A mutation present on m copies has CCF = m-scaled; we take the smallest m
    that keeps the CCF at or below 1, which is the standard conservative call.
    """
    total_cn = total_cn if total_cn and total_cn > 0 else DEFAULT_TOTAL_CN
    best_m, best_err = 1, float("inf")
    for m in range(1, max(total_cn, 1) + 1):
        ccf = vaf_to_ccf(vaf, total_cn, purity, m)
        err = abs(min(ccf, 1.0) - ccf) + abs(ccf - min(ccf, 1.0))
        # Prefer the multiplicity giving a CCF nearest 1 from below, else nearest 1.
        penalty = (ccf - 1.0) if ccf > 1.0 else (1.0 - ccf) * 0.25
        if penalty < best_err:
            best_m, best_err = m, penalty
    return best_m


# --------------------------------------------------------------- clustering


def _cluster_ccfs(ccfs: np.ndarray, seed: int, max_clones: int) -> tuple[np.ndarray, int]:
    """1-D Gaussian mixture over CCF with a BIC search for the clone count."""
    from sklearn.mixture import GaussianMixture

    x = ccfs.reshape(-1, 1)
    n = x.shape[0]
    # A mixture cannot resolve more components than there are distinct CCF
    # values; asking for more makes sklearn warn and return a degenerate fit.
    n_distinct = int(np.unique(np.round(ccfs, 6)).size)
    upper = int(min(max_clones, max(1, n // MIN_CLUSTER_MUTATIONS), n_distinct))
    if upper <= 1 or n < 2 * MIN_CLUSTER_MUTATIONS or n_distinct < 2:
        return np.zeros(n, dtype=int), 1

    best_labels, best_bic, best_k = np.zeros(n, dtype=int), float("inf"), 1
    for k in range(1, upper + 1):
        try:
            gm = GaussianMixture(
                n_components=k,
                covariance_type="full",
                random_state=seed,
                n_init=5,
                reg_covar=1e-4,
                max_iter=500,
            ).fit(x)
        except ValueError:
            continue
        bic = gm.bic(x)
        if bic < best_bic - 1e-9:
            best_bic, best_k, best_labels = bic, k, gm.predict(x)

    # Merge away clusters too small to be a credible subclone.
    labels = best_labels.copy()
    for lab in np.unique(labels):
        if (labels == lab).sum() < MIN_CLUSTER_MUTATIONS:
            others = [l for l in np.unique(labels) if l != lab]
            if not others:
                continue
            centres = {l: ccfs[labels == l].mean() for l in others}
            mine = ccfs[labels == lab].mean()
            nearest = min(centres, key=lambda l: abs(centres[l] - mine))
            labels[labels == lab] = nearest

    # Relabel 0..k-1 by descending CCF so clone 0 is always the highest-CCF clone.
    order = sorted(np.unique(labels), key=lambda l: -ccfs[labels == l].mean())
    remap = {old: new for new, old in enumerate(order)}
    return np.array([remap[l] for l in labels]), len(order)


# --------------------------------------------------------------- tree


def _build_tree(clones: list[Clone]) -> list[tuple[int | None, int]]:
    """Order clones into a tree using the pigeonhole principle on CCF.

    A clone can only be the child of a clone with a strictly larger CCF whose
    remaining CCF budget can still accommodate it. Clones are processed from
    highest CCF down, and each is attached to the deepest ancestor with room.
    """
    edges: list[tuple[int | None, int]] = []
    ordered = sorted(clones, key=lambda c: -c.ccf)
    budget = {c.clone_id: c.ccf for c in clones}

    for i, child in enumerate(ordered):
        if i == 0:
            child.parent = None
            edges.append((None, child.clone_id))
            continue
        # Candidate parents: any already-placed clone with a larger CCF and
        # enough unallocated fraction left.
        candidates = [
            p for p in ordered[:i]
            if p.ccf > child.ccf + 1e-9 and budget[p.clone_id] >= child.ccf - 1e-9
        ]
        if candidates:
            parent = min(candidates, key=lambda p: p.ccf)  # deepest ancestor with room
            child.parent = parent.clone_id
            budget[parent.clone_id] -= child.ccf
        else:
            # No room anywhere: a sibling branch off the root.
            child.parent = ordered[0].clone_id if ordered[0].clone_id != child.clone_id else None
        edges.append((child.parent, child.clone_id))
    return edges


def _label_roles(clones: list[Clone]) -> None:
    if not clones:
        return
    top = max(clones, key=lambda c: c.ccf)
    for c in clones:
        if c.clone_id == top.clone_id and c.ccf >= TRUNK_CCF_FLOOR:
            c.role = "trunk"
            c.label = f"Trunk (founding clone, CCF {c.ccf:.2f})"
        elif c.clone_id == top.clone_id:
            c.role = "trunk"
            c.label = f"Trunk (dominant clone, CCF {c.ccf:.2f})"
        elif c.ccf <= BRANCH_CCF_CEILING:
            c.role = "branch"
            c.label = f"Branch subclone {c.clone_id} (low CCF {c.ccf:.2f})"
        else:
            c.role = "subclone"
            c.label = f"Subclone {c.clone_id} (CCF {c.ccf:.2f})"


# --------------------------------------------------------------- fishplot


def _fishplot(clones: list[Clone], edges: list[tuple[int | None, int]]) -> dict:
    """Fishplot-ready series.

    Two pseudo-timepoints are emitted: diagnosis (observed CCFs) and a
    projected post-treatment state in which clonal populations shrink under
    therapy while low-CCF branch clones expand. This is the input a Plotly or
    fishplot.js front end consumes directly.
    """
    by_id = {c.clone_id: c for c in clones}
    children: dict[int | None, list[int]] = {}
    for p, ch in edges:
        children.setdefault(p, []).append(ch)

    timepoints = ["diagnosis", "under_therapy_projected"]
    series = []
    for c in clones:
        at_dx = c.ccf
        # Under therapy a high-CCF clone is the treated target and contracts;
        # a low-CCF branch is the reservoir and expands toward fixation.
        if c.role == "trunk":
            projected = max(at_dx * 0.18, 0.02)
        elif c.ccf <= BRANCH_CCF_CEILING:
            projected = min(0.95, at_dx * 3.2 + 0.15)
        else:
            projected = max(at_dx * 0.5, 0.05)
        series.append({
            "clone_id": c.clone_id,
            "label": c.label,
            "role": c.role,
            "parent": c.parent,
            "n_mutations": c.n_mutations,
            "driver_genes": c.driver_genes,
            "fractions": [round(at_dx, 4), round(projected, 4)],
        })

    return {
        "timepoints": timepoints,
        "series": series,
        "children": {str(k): v for k, v in children.items()},
        "note": (
            "Fractions are cancer cell fractions, not VAFs. The projected "
            "timepoint is a model of therapy response, not an observation."
        ),
    }


# --------------------------------------------------------------- entry point


def reconstruct(
    vs: VariantSet,
    *,
    purity: float | None = None,
    seed: int = SEED,
    max_clones: int = MAX_CLONES,
    driver_genes: set[str] | None = None,
) -> ClonalReconstruction | None:
    """Reconstruct the clonal architecture. Returns None if there are no VAFs."""
    usable = [v for v in vs.with_vaf() if v.kind in ("SNV", "INS", "DEL")]
    warnings: list[str] = []

    if len(usable) < MIN_CLUSTER_MUTATIONS * 2:
        return None

    vafs = np.array([v.vaf for v in usable], dtype=float)
    cns = np.array([v.total_cn if v.total_cn else DEFAULT_TOTAL_CN for v in usable], dtype=int)

    if not any(v.total_cn for v in usable):
        warnings.append(
            "No copy-number column found; assuming diploid (CN=2) everywhere. "
            "CCF estimates in amplified or LOH regions will be biased."
        )

    if purity is None:
        purity, purity_source = estimate_purity(vafs, cns)
    else:
        purity_source = "supplied by caller"
    purity = float(np.clip(purity, 0.05, 1.0))

    muts: list[ClonalMutation] = []
    for v, vaf, cn in zip(usable, vafs, cns):
        mult = _infer_multiplicity(vaf, int(cn), purity)
        ccf = vaf_to_ccf(vaf, int(cn), purity, mult)
        muts.append(ClonalMutation(
            variant=v, vaf=float(vaf), total_cn=int(cn),
            multiplicity=mult, ccf=float(np.clip(ccf, 0.0, 1.5)),
        ))

    ccfs = np.array([m.ccf for m in muts])
    labels, k = _cluster_ccfs(ccfs, seed=seed, max_clones=max_clones)
    for m, lab in zip(muts, labels):
        m.cluster = int(lab)

    drivers = driver_genes or set()
    clones: list[Clone] = []
    for cid in sorted(set(labels)):
        members = [m for m in muts if m.cluster == cid]
        member_ccfs = np.array([m.ccf for m in members])
        genes = sorted({m.variant.gene for m in members if m.variant.gene})
        clones.append(Clone(
            clone_id=int(cid),
            ccf=float(np.clip(member_ccfs.mean(), 0.0, 1.0)),
            ccf_sd=float(member_ccfs.std()),
            n_mutations=len(members),
            role="subclone",
            parent=None,
            genes=genes,
            driver_genes=sorted(g for g in genes if g in drivers),
        ))

    _label_roles(clones)
    edges = _build_tree(clones)
    _label_roles(clones)  # refresh labels after parents are known

    if len(clones) == 1:
        warnings.append(
            "Only one CCF cluster was resolved. The tumour looks clonal, or read "
            "depth is too low to separate subclones."
        )

    return ClonalReconstruction(
        purity=purity,
        purity_source=purity_source,
        clones=clones,
        mutations=muts,
        fishplot=_fishplot(clones, edges),
        tree_edges=edges,
        seed=seed,
        warnings=warnings,
    )
