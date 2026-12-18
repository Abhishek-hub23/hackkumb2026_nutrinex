"""Network-aware pathway disruption aggregator.

The point of this module is the thing a hotspot panel cannot do: take a tumour
whose individual mutations are each rare and individually unremarkable, and show
that together they collapse a pathway.

Method: a random-walk-with-restart over the bundled protein interaction graph.
Each mutated gene seeds the walk with a weight reflecting how damaging its
variant class is; the walk spreads that weight to functional neighbours; the
stationary distribution is then aggregated per pathway and compared against a
degree-preserving null to give a z-score and an empirical p-value.

Fully deterministic given the seed, which is logged.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np

from app.config import PATHWAY_GRAPH_FILE, PATHWAY_SETS_FILE, SEED
from app.ingest.parse import VariantSet

# How much each variant class damages the gene product. Nonsense, frameshift
# and splice-site changes are treated as loss of function; missense gets a
# middling weight; silent changes contribute nothing.
VARIANT_IMPACT = {
    "nonsense_mutation": 1.0,
    "frame_shift_del": 1.0,
    "frame_shift_ins": 1.0,
    "splice_site": 0.9,
    "translation_start_site": 0.9,
    "nonstop_mutation": 0.8,
    "in_frame_del": 0.6,
    "in_frame_ins": 0.6,
    "missense_mutation": 0.5,
    "5'flank": 0.1,
    "3'flank": 0.1,
    "intron": 0.05,
    "silent": 0.0,
    "synonymous_variant": 0.0,
    "rna": 0.05,
}
DEFAULT_IMPACT = 0.4  # unknown or absent consequence annotation

RESTART_PROBABILITY = 0.40  # alpha in random-walk-with-restart
N_PERMUTATIONS = 200


@dataclass
class PathwayScore:
    pathway: str
    raw_score: float
    z_score: float
    p_value: float
    n_genes: int
    n_mutated_genes: int
    mutated_genes: list[str]
    propagated_genes: list[str] = field(default_factory=list)
    directly_hit_fraction: float = 0.0

    def to_dict(self) -> dict:
        return {
            "pathway": self.pathway,
            "disruption_score": round(self.raw_score, 5),
            "z_score": round(self.z_score, 3),
            "p_value": round(self.p_value, 4),
            "genes_in_pathway": self.n_genes,
            "mutated_genes_in_pathway": self.n_mutated_genes,
            "mutated_genes": self.mutated_genes,
            "implicated_by_propagation": self.propagated_genes[:12],
            "fraction_directly_hit": round(self.directly_hit_fraction, 4),
        }


@dataclass
class PathwayReport:
    scores: list[PathwayScore]
    gene_scores: dict[str, float]
    seed: int
    n_permutations: int
    genes_matched: int
    genes_unmatched: int
    unmatched_examples: list[str] = field(default_factory=list)

    def significant(self, alpha: float = 0.05) -> list[PathwayScore]:
        return [s for s in self.scores if s.p_value <= alpha]

    def to_dict(self, top: int = 12) -> dict:
        return {
            "method": (
                "random-walk-with-restart over a curated protein interaction "
                "graph, aggregated per pathway and compared against a "
                "degree-preserving permutation null"
            ),
            "restart_probability": RESTART_PROBABILITY,
            "n_permutations": self.n_permutations,
            "seed": self.seed,
            "genes_matched_to_graph": self.genes_matched,
            "genes_not_in_graph": self.genes_unmatched,
            "genes_not_in_graph_examples": self.unmatched_examples[:10],
            "pathways": [s.to_dict() for s in self.scores[:top]],
            "significant_pathways": [s.pathway for s in self.significant()],
            "top_propagated_genes": sorted(
                ({"gene": g, "score": round(v, 5)} for g, v in self.gene_scores.items()),
                key=lambda d: -d["score"],
            )[:20],
        }


# ----------------------------------------------------------------- loading


@lru_cache(maxsize=1)
def load_graph() -> tuple[tuple[str, ...], np.ndarray]:
    """The interaction graph as (gene order, column-normalised adjacency)."""
    edges: list[tuple[str, str, float]] = []
    genes: set[str] = set()
    with open(PATHWAY_GRAPH_FILE, "r", encoding="utf-8") as fh:
        next(fh)
        for line in fh:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 3:
                continue
            a, b, w = parts[0], parts[1], float(parts[2])
            edges.append((a, b, w))
            genes.add(a)
            genes.add(b)

    order = tuple(sorted(genes))
    index = {g: i for i, g in enumerate(order)}
    n = len(order)
    adj = np.zeros((n, n))
    for a, b, w in edges:
        i, j = index[a], index[b]
        adj[i, j] = max(adj[i, j], w)
        adj[j, i] = max(adj[j, i], w)

    # Column-normalise so the walk conserves probability.
    colsum = adj.sum(axis=0, keepdims=True)
    colsum[colsum == 0] = 1.0
    return order, adj / colsum


@lru_cache(maxsize=1)
def load_pathway_sets() -> dict[str, tuple[str, ...]]:
    sets: dict[str, list[str]] = {}
    with open(PATHWAY_SETS_FILE, "r", encoding="utf-8") as fh:
        next(fh)
        for line in fh:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 2:
                continue
            sets.setdefault(parts[0], []).append(parts[1])
    return {k: tuple(sorted(set(v))) for k, v in sets.items()}


# ----------------------------------------------------------------- scoring


def build_seed_vector(vs: VariantSet, gene_order: tuple[str, ...]) -> tuple[np.ndarray, int, list[str]]:
    """Per-gene damage weight, aligned to the graph's gene order."""
    index = {g: i for i, g in enumerate(gene_order)}
    seed = np.zeros(len(gene_order))
    unmatched: list[str] = []
    matched = 0

    for v in vs.variants:
        gene = (v.gene or "").strip().upper()
        if not gene:
            continue
        if gene not in index:
            unmatched.append(gene)
            continue
        vc = (v.variant_class or "").strip().lower().replace(" ", "_")
        impact = VARIANT_IMPACT.get(vc, DEFAULT_IMPACT)
        if impact <= 0:
            continue
        # A gene hit several times is more likely to be truly disrupted, but
        # with diminishing returns rather than linearly.
        seed[index[gene]] += impact
        matched += 1

    seed = np.sqrt(seed)  # diminishing returns on recurrent hits
    return seed, matched, sorted(set(unmatched))


def propagate(seed: np.ndarray, adj: np.ndarray, *, alpha: float = RESTART_PROBABILITY,
              tol: float = 1e-9, max_iter: int = 500) -> np.ndarray:
    """Random walk with restart: p = alpha*seed + (1-alpha)*A*p."""
    total = seed.sum()
    if total <= 0:
        return np.zeros_like(seed)
    p0 = seed / total
    p = p0.copy()
    for _ in range(max_iter):
        p_next = alpha * p0 + (1.0 - alpha) * (adj @ p)
        if np.abs(p_next - p).sum() < tol:
            p = p_next
            break
        p = p_next
    return p


def score_pathways(
    vs: VariantSet,
    *,
    seed: int = SEED,
    n_permutations: int = N_PERMUTATIONS,
) -> PathwayReport:
    gene_order, adj = load_graph()
    pathway_sets = load_pathway_sets()
    index = {g: i for i, g in enumerate(gene_order)}

    seed_vec, matched, unmatched = build_seed_vector(vs, gene_order)
    p = propagate(seed_vec, adj)

    mutated_genes = {
        (v.gene or "").strip().upper() for v in vs.variants if (v.gene or "").strip()
    }

    # Observed per-pathway score: mean propagated mass over pathway members.
    observed: dict[str, float] = {}
    for pathway, genes in pathway_sets.items():
        idx = [index[g] for g in genes if g in index]
        observed[pathway] = float(p[idx].mean()) if idx else 0.0

    # Null: reshuffle the seed weights across genes of similar degree, so a
    # pathway full of hub proteins does not score high purely by topology.
    rng = np.random.default_rng(seed)
    degree = (adj > 0).sum(axis=0)
    order_by_degree = np.argsort(degree)
    n_bins = 8
    bins = np.array_split(order_by_degree, n_bins)

    null: dict[str, list[float]] = {k: [] for k in pathway_sets}
    nonzero = np.flatnonzero(seed_vec)
    if nonzero.size and n_permutations > 0:
        for _ in range(n_permutations):
            permuted = np.zeros_like(seed_vec)
            for b in bins:
                b_set = set(b.tolist())
                members = [i for i in nonzero if i in b_set]
                if not members:
                    continue
                targets = rng.choice(b, size=len(members), replace=False)
                for t, m in zip(targets, members):
                    permuted[t] += seed_vec[m]
            pp = propagate(permuted, adj)
            for pathway, genes in pathway_sets.items():
                idx = [index[g] for g in genes if g in index]
                null[pathway].append(float(pp[idx].mean()) if idx else 0.0)

    scores: list[PathwayScore] = []
    for pathway, genes in pathway_sets.items():
        dist = np.asarray(null[pathway], dtype=float)
        obs = observed[pathway]
        if dist.size:
            mu, sd = dist.mean(), dist.std()
            z = (obs - mu) / sd if sd > 0 else 0.0
            pval = float((dist >= obs).sum() + 1) / float(dist.size + 1)
        else:
            z, pval = 0.0, 1.0

        hit = sorted(g for g in genes if g in mutated_genes)
        in_graph = [g for g in genes if g in index]
        # Genes the walk implicates that were not themselves mutated.
        prop = sorted(
            (g for g in in_graph if g not in mutated_genes and p[index[g]] > 0),
            key=lambda g: -p[index[g]],
        )
        scores.append(PathwayScore(
            pathway=pathway,
            raw_score=obs,
            z_score=float(z),
            p_value=pval,
            n_genes=len(genes),
            n_mutated_genes=len(hit),
            mutated_genes=hit,
            propagated_genes=prop,
            directly_hit_fraction=len(hit) / len(genes) if genes else 0.0,
        ))

    scores.sort(key=lambda s: (-s.z_score, s.p_value))

    gene_scores = {g: float(p[i]) for g, i in index.items() if p[i] > 0}

    return PathwayReport(
        scores=scores,
        gene_scores=gene_scores,
        seed=seed,
        n_permutations=n_permutations if nonzero.size else 0,
        genes_matched=matched,
        genes_unmatched=len(unmatched),
        unmatched_examples=unmatched,
    )


def pathway_feature_vector(vs: VariantSet, *, seed: int = SEED) -> tuple[list[str], np.ndarray]:
    """Pathway disruption scores as a fixed-length feature vector.

    Used by the classifier. Skips the permutation null, which is only needed
    for the human-facing report, so this is fast enough for cohort training.
    """
    gene_order, adj = load_graph()
    pathway_sets = load_pathway_sets()
    index = {g: i for i, g in enumerate(gene_order)}

    seed_vec, _, _ = build_seed_vector(vs, gene_order)
    p = propagate(seed_vec, adj)

    names = sorted(pathway_sets)
    vec = np.zeros(len(names))
    for k, pathway in enumerate(names):
        idx = [index[g] for g in pathway_sets[pathway] if g in index]
        vec[k] = float(p[idx].mean()) if idx else 0.0
    return names, vec
