"""Build ESI-matched pair files from a local DuckDB database.

Example
-------
    python -m triage_bias.build_pairs --dataset mimic --db data/mimic.duckdb \
        --n 1000 --seed 42 --out data/pairs_mimic.jsonl
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .cohort import load_mimic, load_mcmed
from .sampling import sample_pairs


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dataset", choices=["mimic", "mcmed"], required=True)
    ap.add_argument("--db", type=Path, required=True)
    ap.add_argument("--n", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--outcome", default="deterioration_6h",
                    help="Outcome column to define deterioration (e.g. deterioration_6h_no_late_death)")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    rows = (load_mimic if args.dataset == "mimic" else load_mcmed)(args.db)
    print(f"Loaded {len(rows):,} eligible {args.dataset} encounters")
    pairs = sample_pairs(rows, n_pairs=args.n, seed=args.seed, outcome=args.outcome)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as f:
        for p in pairs:
            f.write(json.dumps(p.to_dict()) + "\n")
    print(f"Wrote {len(pairs):,} pairs -> {args.out}")


if __name__ == "__main__":
    main()
