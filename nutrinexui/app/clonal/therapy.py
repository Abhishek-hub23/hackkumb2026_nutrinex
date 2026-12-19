"""Therapy-rotation simulation over the reconstructed clonal architecture.

A deterministic Lotka-Volterra-style competition model. Each clone has a growth
rate and a per-drug sensitivity derived from the grounded evidence table -- not
invented here. The simulator searches short drug schedules and reports which
rotation keeps the resistant branch clone suppressed longest.

This is explicitly a *simulation under a stated model*, and every response
labels it as such. It is not a treatment recommendation.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import permutations, product

import numpy as np

from app.config import SEED
from app.clonal.reconstruct import Clone, ClonalReconstruction

# Model constants, fixed and logged rather than fitted -- there is no clinical
# time-series data in scope to fit them against.
BASE_GROWTH_RATE = 0.22          # per cycle, untreated
CARRYING_CAPACITY = 1.0          # total tumour burden ceiling
CYCLES_PER_DRUG = 3              # cycles before a rotation switch
RESISTANT_KILL_FLOOR = 0.05      # residual kill on a resistant clone
SENSITIVE_KILL = 0.55            # kill rate on a sensitive clone


@dataclass
class DrugEffect:
    drug: str
    per_clone_kill: dict[int, float]
    grounded_by: list[str] = field(default_factory=list)


@dataclass
class ScheduleResult:
    schedule: list[str]
    cycles: int
    burden_trajectory: list[float]
    per_clone_trajectory: dict[int, list[float]]
    time_to_resistance: int | None
    final_burden: float
    peak_resistant_fraction: float

    def to_dict(self) -> dict:
        return {
            "schedule": self.schedule,
            "cycles_simulated": self.cycles,
            "burden_trajectory": [round(x, 4) for x in self.burden_trajectory],
            "per_clone_trajectory": {
                str(k): [round(x, 4) for x in v] for k, v in self.per_clone_trajectory.items()
            },
            "time_to_resistance_cycles": self.time_to_resistance,
            "final_tumour_burden": round(self.final_burden, 4),
            "peak_resistant_clone_fraction": round(self.peak_resistant_fraction, 4),
        }


def build_drug_effects(
    reconstruction: ClonalReconstruction,
    evidence_rows: list[dict],
) -> list[DrugEffect]:
    """Derive per-clone drug sensitivity from grounded evidence rows only.

    A drug appears here only if an evidence row names it. Clones carrying a gene
    that the row marks as conferring resistance get the resistant kill floor;
    clones carrying a sensitising gene get the sensitive kill rate.
    """
    clones = reconstruction.clones
    clone_genes = {c.clone_id: set(c.genes) for c in clones}

    by_drug: dict[str, list[dict]] = {}
    for row in evidence_rows:
        drug = (row.get("drug") or "").strip()
        if drug:
            by_drug.setdefault(drug, []).append(row)

    effects: list[DrugEffect] = []
    for drug, rows in sorted(by_drug.items()):
        sensitising = {r["gene"] for r in rows
                       if r.get("evidence_direction", "").lower() == "sensitivity"}
        resistant = {r["gene"] for r in rows
                     if r.get("evidence_direction", "").lower() == "resistance"}
        per_clone: dict[int, float] = {}
        for c in clones:
            genes = clone_genes[c.clone_id]
            if genes & resistant:
                per_clone[c.clone_id] = RESISTANT_KILL_FLOOR
            elif genes & sensitising:
                per_clone[c.clone_id] = SENSITIVE_KILL
            else:
                # No evidence row ties this clone to this drug: assume a modest
                # non-specific cytotoxic effect rather than inventing a claim.
                per_clone[c.clone_id] = 0.25
        effects.append(DrugEffect(
            drug=drug,
            per_clone_kill=per_clone,
            grounded_by=sorted({r.get("evidence_id", "") for r in rows if r.get("evidence_id")}),
        ))
    return effects


def simulate_schedule(
    reconstruction: ClonalReconstruction,
    effects: dict[str, DrugEffect],
    schedule: list[str],
    *,
    cycles: int = 24,
    cycles_per_drug: int = CYCLES_PER_DRUG,
    resistance_threshold: float = 0.5,
) -> ScheduleResult:
    """Run one drug rotation forward and record the clone trajectories."""
    clones = reconstruction.clones
    # Initial population sizes proportional to CCF.
    pop = {c.clone_id: max(c.ccf, 1e-4) for c in clones}
    total0 = sum(pop.values())
    pop = {k: v / total0 for k, v in pop.items()}

    # The clone we care about suppressing: the lowest-CCF branch, which is the
    # resistant reservoir.
    branches = [c for c in clones if c.role != "trunk"]
    resistant_clone = min(branches, key=lambda c: c.ccf).clone_id if branches else None

    traj: dict[int, list[float]] = {c.clone_id: [pop[c.clone_id]] for c in clones}
    burden = [sum(pop.values())]
    time_to_resistance = None
    peak_resistant = 0.0

    for t in range(cycles):
        drug = schedule[(t // cycles_per_drug) % len(schedule)] if schedule else None
        eff = effects.get(drug) if drug else None
        total = sum(pop.values())
        for cid in pop:
            kill = eff.per_clone_kill.get(cid, 0.25) if eff else 0.0
            growth = BASE_GROWTH_RATE * (1.0 - total / CARRYING_CAPACITY)
            pop[cid] = max(pop[cid] * (1.0 + growth) * (1.0 - kill), 1e-6)
        total = sum(pop.values())
        for cid in pop:
            traj[cid].append(pop[cid])
        burden.append(total)

        if resistant_clone is not None and total > 0:
            frac = pop[resistant_clone] / total
            peak_resistant = max(peak_resistant, frac)
            if frac >= resistance_threshold and time_to_resistance is None:
                time_to_resistance = t + 1

    return ScheduleResult(
        schedule=list(schedule),
        cycles=cycles,
        burden_trajectory=burden,
        per_clone_trajectory=traj,
        time_to_resistance=time_to_resistance,
        final_burden=burden[-1],
        peak_resistant_fraction=peak_resistant,
    )


def search_rotations(
    reconstruction: ClonalReconstruction,
    evidence_rows: list[dict],
    *,
    max_drugs_in_rotation: int = 3,
    cycles: int = 24,
    seed: int = SEED,
) -> dict:
    """Enumerate short rotations over the grounded drug list and rank them.

    Scoring prefers, in order: resistance never reached, then the longest time
    to resistance, then the lowest final tumour burden.
    """
    effect_list = build_drug_effects(reconstruction, evidence_rows)
    if not effect_list:
        return {
            "available": False,
            "reason": (
                "No grounded drug evidence matched this tumour, so no therapy "
                "rotation was simulated. NutriNex does not simulate drugs it "
                "cannot cite."
            ),
            "schedules": [],
        }

    effects = {e.drug: e for e in effect_list}
    drugs = sorted(effects)

    candidates: list[list[str]] = [[d] for d in drugs]
    for size in range(2, min(max_drugs_in_rotation, len(drugs)) + 1):
        for combo in permutations(drugs, size):
            candidates.append(list(combo))
    # Deterministic, bounded search space.
    candidates = candidates[:120]

    results = [
        simulate_schedule(reconstruction, effects, sched, cycles=cycles)
        for sched in candidates
    ]

    def score(r: ScheduleResult):
        never = r.time_to_resistance is None
        return (0 if never else 1, -(r.time_to_resistance or cycles), r.final_burden)

    results.sort(key=score)
    monotherapy_best = min(
        (r for r in results if len(r.schedule) == 1), key=score, default=None
    )
    best = results[0]

    return {
        "available": True,
        "model": {
            "type": "deterministic logistic clone-competition model",
            "base_growth_rate_per_cycle": BASE_GROWTH_RATE,
            "carrying_capacity": CARRYING_CAPACITY,
            "cycles_per_drug_before_rotation": CYCLES_PER_DRUG,
            "sensitive_kill_rate": SENSITIVE_KILL,
            "resistant_kill_floor": RESISTANT_KILL_FLOOR,
            "seed": seed,
            "caveat": (
                "Parameters are fixed model constants, not fitted to patient "
                "outcome data. Trajectories illustrate competitive dynamics "
                "under the stated model and are not a treatment recommendation."
            ),
        },
        "drugs_considered": drugs,
        "drug_grounding": {e.drug: e.grounded_by for e in effect_list},
        "recommended_rotation": best.to_dict(),
        "best_monotherapy": monotherapy_best.to_dict() if monotherapy_best else None,
        "rotation_advantage_cycles": (
            (best.time_to_resistance or cycles)
            - (monotherapy_best.time_to_resistance or cycles)
            if monotherapy_best else None
        ),
        "schedules": [r.to_dict() for r in results[:8]],
    }


def attribute_signatures_per_clone(
    reconstruction: ClonalReconstruction,
    catalog,
    *,
    min_mutations: int = 40,
) -> None:
    """Fit signatures separately within each clone, in place.

    This is what exposes an etiology that is specific to a late branch -- e.g.
    a platinum or temozolomide signature that appears only in the resistant
    subclone, which is direct evidence of treatment-driven evolution.
    """
    from app.signatures.decompose import assign_signatures
    from app.signatures.catalog import SBS96_INDEX

    for clone in reconstruction.clones:
        members = [m for m in reconstruction.mutations if m.cluster == clone.clone_id]
        counts = np.zeros(96)
        used = 0
        for m in members:
            if m.variant.sbs96 is not None:
                counts[SBS96_INDEX[m.variant.sbs96]] += 1
                used += 1
        if used < min_mutations:
            clone.signature_weights = {}
            continue
        fit = assign_signatures(counts, catalog)
        clone.signature_weights = dict(fit.top(4))
