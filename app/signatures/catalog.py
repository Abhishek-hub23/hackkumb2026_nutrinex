"""Loads the bundled COSMIC reference catalogues.

Everything here reads committed files under data/reference/. No network access,
ever -- stage day runs air-gapped.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from app.config import ARTEFACT_SIGNATURES, COSMIC_ID_FILE, COSMIC_SBS_FILE

PYRIMIDINES = ("C", "T")
BASES = ("A", "C", "G", "T")
COMPLEMENT = {"A": "T", "C": "G", "G": "C", "T": "A", "N": "N"}

SUBSTITUTIONS = ("C>A", "C>G", "C>T", "T>A", "T>C", "T>G")


def build_sbs96_channels() -> list[str]:
    """The canonical 96 channels in COSMIC row order: A[C>A]A, A[C>A]C, ..."""
    channels = []
    for sub in SUBSTITUTIONS:
        for five in BASES:
            for three in BASES:
                channels.append(f"{five}[{sub}]{three}")
    return channels


SBS96_CHANNELS = build_sbs96_channels()
SBS96_INDEX = {c: i for i, c in enumerate(SBS96_CHANNELS)}

# Collapsed 6-channel view, used as a graceful fallback when an input file
# carries no trinucleotide context at all.
SBS6_CHANNELS = list(SUBSTITUTIONS)
SBS96_TO_SBS6 = np.zeros((6, 96))
for _i, _c in enumerate(SBS96_CHANNELS):
    SBS96_TO_SBS6[SUBSTITUTIONS.index(_c[2:5]), _i] = 1.0


@dataclass(frozen=True)
class Catalog:
    """A reference signature catalogue: channels x signatures, column-normalised."""

    name: str
    channels: tuple[str, ...]
    signatures: tuple[str, ...]
    matrix: np.ndarray  # shape (n_channels, n_signatures), each column sums to 1

    def subset(self, signatures: list[str]) -> "Catalog":
        idx = [self.signatures.index(s) for s in signatures]
        return Catalog(
            name=self.name,
            channels=self.channels,
            signatures=tuple(signatures),
            matrix=self.matrix[:, idx].copy(),
        )

    def column(self, signature: str) -> np.ndarray:
        return self.matrix[:, self.signatures.index(signature)]

    def __len__(self) -> int:
        return len(self.signatures)


def _read_cosmic_tsv(path, expected_channels: list[str] | None, name: str) -> Catalog:
    with open(path, "r", encoding="utf-8") as fh:
        header = fh.readline().rstrip("\n").split("\t")
        rows, row_names = [], []
        for line in fh:
            line = line.rstrip("\n")
            if not line.strip():
                continue
            parts = line.split("\t")
            row_names.append(parts[0])
            rows.append([float(x) for x in parts[1:]])

    sig_names = header[1:]
    mat = np.asarray(rows, dtype=float)

    if expected_channels is not None:
        # Reorder rows into our canonical channel order rather than trusting
        # the file's ordering.
        pos = {r: i for i, r in enumerate(row_names)}
        missing = [c for c in expected_channels if c not in pos]
        if missing:
            raise ValueError(f"{name}: catalogue is missing channels {missing[:5]}")
        mat = mat[[pos[c] for c in expected_channels], :]
        channels = tuple(expected_channels)
    else:
        channels = tuple(row_names)

    # Normalise each signature to a probability distribution over channels.
    colsum = mat.sum(axis=0, keepdims=True)
    colsum[colsum == 0] = 1.0
    mat = mat / colsum
    return Catalog(name=name, channels=channels, signatures=tuple(sig_names), matrix=mat)


@lru_cache(maxsize=1)
def load_sbs_catalog() -> Catalog:
    """Full COSMIC v3.4 SBS catalogue (86 signatures x 96 channels)."""
    return _read_cosmic_tsv(COSMIC_SBS_FILE, SBS96_CHANNELS, "COSMIC_v3.4_SBS_GRCh37")


@lru_cache(maxsize=1)
def load_id_catalog() -> Catalog:
    """COSMIC v3.4 indel catalogue (83 channels)."""
    return _read_cosmic_tsv(COSMIC_ID_FILE, None, "COSMIC_v3.4_ID_GRCh37")


@lru_cache(maxsize=1)
def load_fitting_catalog() -> Catalog:
    """SBS catalogue with sequencing-artefact signatures removed.

    This is the candidate set used for assignment. Dropping the artefact
    signatures is standard practice (SigProfilerAssignment does the same) and
    is applied identically to synthetic benchmarks and to live stage inputs --
    it is not keyed to any particular input.
    """
    full = load_sbs_catalog()
    keep = [s for s in full.signatures if s not in ARTEFACT_SIGNATURES]
    return full.subset(keep)


@lru_cache(maxsize=1)
def load_collapsed6_catalog() -> Catalog:
    """SBS catalogue collapsed to 6 substitution classes (context-free fallback)."""
    full = load_fitting_catalog()
    mat = SBS96_TO_SBS6 @ full.matrix
    colsum = mat.sum(axis=0, keepdims=True)
    colsum[colsum == 0] = 1.0
    return Catalog(
        name=full.name + "_collapsed6",
        channels=tuple(SBS6_CHANNELS),
        signatures=full.signatures,
        matrix=mat / colsum,
    )


def reverse_complement(seq: str) -> str:
    return "".join(COMPLEMENT.get(b, "N") for b in reversed(seq.upper()))


def to_pyrimidine_channel(ref: str, alt: str, five: str, three: str) -> str | None:
    """Fold an SNV plus its flanking bases into one of the 96 canonical channels.

    Returns None when the variant is not a clean SNV over ACGT.
    """
    ref, alt = ref.upper(), alt.upper()
    five, three = five.upper(), three.upper()
    if len(ref) != 1 or len(alt) != 1 or ref == alt:
        return None
    if ref not in BASES or alt not in BASES:
        return None
    if five not in BASES or three not in BASES:
        return None

    if ref not in PYRIMIDINES:
        # Fold the purine-reference variant onto the reverse strand.
        ref, alt = COMPLEMENT[ref], COMPLEMENT[alt]
        five, three = COMPLEMENT[three], COMPLEMENT[five]

    channel = f"{five}[{ref}>{alt}]{three}"
    return channel if channel in SBS96_INDEX else None
