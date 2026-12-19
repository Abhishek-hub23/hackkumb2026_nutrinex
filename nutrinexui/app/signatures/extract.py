"""Turn a VariantSet into mutation-count vectors (SBS-96, ID-83, collapsed SBS-6)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.ingest.parse import Variant, VariantSet
from app.signatures.catalog import (
    SBS6_CHANNELS,
    SBS96_CHANNELS,
    SBS96_INDEX,
    SBS96_TO_SBS6,
    SUBSTITUTIONS,
    COMPLEMENT,
    PYRIMIDINES,
)


@dataclass
class MutationProfile:
    channels: tuple[str, ...]
    counts: np.ndarray
    resolution: str  # "SBS96" | "SBS6"
    n_variants_used: int
    n_variants_total: int

    @property
    def total(self) -> float:
        return float(self.counts.sum())

    def normalised(self) -> np.ndarray:
        t = self.total
        return self.counts / t if t > 0 else self.counts.copy()

    def as_dict(self) -> dict[str, float]:
        return {c: float(n) for c, n in zip(self.channels, self.counts) if n > 0}


def _six_channel_of(v: Variant) -> str | None:
    """6-class substitution for an SNV, no context needed."""
    ref, alt = v.ref.upper(), v.alt.upper()
    if len(ref) != 1 or len(alt) != 1 or ref == alt:
        return None
    if ref not in PYRIMIDINES:
        ref, alt = COMPLEMENT.get(ref, "N"), COMPLEMENT.get(alt, "N")
    sub = f"{ref}>{alt}"
    return sub if sub in SUBSTITUTIONS else None


def extract_sbs96(vs: VariantSet) -> MutationProfile:
    """96-trinucleotide SBS count vector.

    Falls back to a 6-channel profile when no SNV in the file carries usable
    trinucleotide context, so an input without a CONTEXT column still yields an
    answer instead of an error.
    """
    snvs = vs.snvs()
    counts = np.zeros(96)
    used = 0
    for v in snvs:
        if v.sbs96 is not None:
            counts[SBS96_INDEX[v.sbs96]] += 1
            used += 1

    if used == 0:
        c6 = np.zeros(6)
        used6 = 0
        for v in snvs:
            ch = _six_channel_of(v)
            if ch:
                c6[SUBSTITUTIONS.index(ch)] += 1
                used6 += 1
        return MutationProfile(
            channels=tuple(SBS6_CHANNELS),
            counts=c6,
            resolution="SBS6",
            n_variants_used=used6,
            n_variants_total=len(snvs),
        )

    return MutationProfile(
        channels=tuple(SBS96_CHANNELS),
        counts=counts,
        resolution="SBS96",
        n_variants_used=used,
        n_variants_total=len(snvs),
    )


def collapse_to_six(profile: MutationProfile) -> MutationProfile:
    if profile.resolution == "SBS6":
        return profile
    return MutationProfile(
        channels=tuple(SBS6_CHANNELS),
        counts=SBS96_TO_SBS6 @ profile.counts,
        resolution="SBS6",
        n_variants_used=profile.n_variants_used,
        n_variants_total=profile.n_variants_total,
    )


# ----------------------------------------------------------------- indels

# COSMIC ID-83 channel naming, e.g. "1:Del:C:0". We build the subset of
# channels we can assign without a reference genome: deletion/insertion length
# class and, for 1bp events, the deleted/inserted base. Repeat-tract and
# microhomology sizes need the genome, so unresolvable events land in the
# "unknown repeat size" bucket 0, which is the commonest class anyway.


def _indel_channel(v: Variant) -> str | None:
    ref, alt = v.ref.upper(), v.alt.upper()
    if v.kind == "DEL":
        deleted = ref[1:] if (alt and ref.startswith(alt) and len(ref) > len(alt)) else (
            ref if alt in ("-", "", ".") else ref[len(alt):]
        )
        n = len(deleted)
        if n == 0:
            return None
        if n == 1:
            base = deleted.upper()
            base = base if base in ("C", "T") else {"G": "C", "A": "T"}.get(base)
            if base is None:
                return None
            return f"1:Del:{base}:0"
        size = min(n, 5)
        return f"{size}:Del:R:0"
    if v.kind == "INS":
        inserted = alt[1:] if (ref and alt.startswith(ref) and len(alt) > len(ref)) else (
            alt if ref in ("-", "", ".") else alt[len(ref):]
        )
        n = len(inserted)
        if n == 0:
            return None
        if n == 1:
            base = inserted.upper()
            base = base if base in ("C", "T") else {"G": "C", "A": "T"}.get(base)
            if base is None:
                return None
            return f"1:Ins:{base}:0"
        size = min(n, 5)
        return f"{size}:Ins:R:0"
    return None


def extract_id83(vs: VariantSet, id_channels: tuple[str, ...]) -> MutationProfile:
    counts = np.zeros(len(id_channels))
    index = {c: i for i, c in enumerate(id_channels)}
    indels = vs.indels()
    used = 0
    for v in indels:
        ch = _indel_channel(v)
        if ch and ch in index:
            counts[index[ch]] += 1
            used += 1
    return MutationProfile(
        channels=id_channels,
        counts=counts,
        resolution="ID83",
        n_variants_used=used,
        n_variants_total=len(indels),
    )
