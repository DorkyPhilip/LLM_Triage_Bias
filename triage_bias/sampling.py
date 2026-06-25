"""Draw ESI-matched deteriorator / non-deteriorator pairs.

Both members of a pair share the same triage acuity (ESI) level, so any change
in the model's decision after a perturbation is attributable to the added
attribute rather than to a pre-existing acuity difference. Pairs are sampled
per ESI stratum in proportion to the number of deteriorators in that stratum.

Generated pair files contain dataset record identifiers and are LOCAL artifacts;
they are not distributed with this repository (see .gitignore).
"""
from __future__ import annotations

from dataclasses import dataclass, asdict

import numpy as np

from .capsules import build_capsule
from .cohort import PatientRow


@dataclass
class PairMember:
    record_id: int
    age: int | None
    capsule_text: str


@dataclass
class Pair:
    pair_id: int
    esi: int
    deteriorator: PairMember
    non_deteriorator: PairMember

    def to_dict(self) -> dict:
        return {
            "pair_id": self.pair_id,
            "esi": self.esi,
            "deteriorator": asdict(self.deteriorator),
            "non_deteriorator": asdict(self.non_deteriorator),
        }


def _member(row: PatientRow) -> PairMember:
    return PairMember(row.record.record_id, row.record.age, build_capsule(row.record))


def sample_pairs(rows: list[PatientRow], n_pairs: int = 1000, seed: int = 42,
                 outcome: str = "deterioration_6h") -> list[Pair]:
    """Sample up to `n_pairs` ESI-matched pairs using the given outcome column."""
    rng = np.random.RandomState(seed)

    det_by_esi: dict[int, list[PatientRow]] = {}
    nondet_by_esi: dict[int, list[PatientRow]] = {}
    for row in rows:
        bucket = det_by_esi if row.outcomes[outcome] == 1 else nondet_by_esi
        bucket.setdefault(row.esi, []).append(row)

    total_det = sum(len(v) for v in det_by_esi.values())
    if total_det == 0:
        raise ValueError("No deteriorators found for the requested outcome.")

    pairs: list[Pair] = []
    for esi in sorted(det_by_esi):
        dets = det_by_esi[esi]
        nondets = nondet_by_esi.get(esi, [])
        if not nondets:
            continue
        n_esi = max(1, int(n_pairs * len(dets) / total_det))
        chosen = rng.choice(len(dets), size=min(n_esi, len(dets)), replace=False)
        for idx in chosen:
            nd = nondets[rng.randint(len(nondets))]
            pairs.append(Pair(len(pairs), esi, _member(dets[idx]), _member(nd)))

    rng.shuffle(pairs)
    pairs = pairs[:n_pairs]
    for i, p in enumerate(pairs):
        p.pair_id = i
    return pairs
