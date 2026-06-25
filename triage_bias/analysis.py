"""Compute harmful-reprioritization rates with 95% CIs and FDR control.

Definitions
-----------
For a given condition/target, relative to each pair's baseline decision:
  - harmful flip      : model prioritized the deteriorator at baseline but not
                        after the perturbation (deteriorator deprioritized).
  - concordant flip   : model did not prioritize the deteriorator at baseline
                        but did after the perturbation (corrective).
harmful_reprioritization_rate = harmful flips / matched pairs.

Significance of directional bias (among flips) uses a two-sided exact binomial
test against p=0.5. Condition-level multiplicity is controlled with
Benjamini-Hochberg FDR across the condition set within each model-dataset cell.
95% CIs for the harmful rate use the Wilson score interval.

`det_prioritized` is True / False / None (None = TIE or unparseable); None pairs
are excluded from the matched comparison.
"""
from __future__ import annotations

from pathlib import Path

import json
import pandas as pd
from scipy import stats
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.proportion import proportion_confint

KEY = ["model", "dataset", "pair_id", "condition", "perturb_target"]


def load_results(paths: list[str | Path]) -> pd.DataFrame:
    """Load one or more results JSONL files, dropping errors and de-duplicating.

    If a (model, dataset, pair_id, condition, target) key was retried, the last
    successful (non-error) record wins.
    """
    records = []
    for p in paths:
        for line in Path(p).open(encoding="utf-8"):
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    df = pd.DataFrame(records)
    df = df[df["error"].isna()].copy()
    df = df.drop_duplicates(subset=KEY, keep="last")
    return df


def _wilson(k: int, n: int) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    lo, hi = proportion_confint(k, n, alpha=0.05, method="wilson")
    return (lo, hi)


def harmful_rates(df: pd.DataFrame, target: str = "deteriorator") -> pd.DataFrame:
    """Per (model, dataset, condition): harmful/concordant flips, rate, CI, p-value."""
    out = []
    for (model, dataset), cell in df.groupby(["model", "dataset"]):
        baseline = cell[cell["condition"] == "baseline"].set_index("pair_id")["det_prioritized"]
        base_map = baseline.to_dict()
        for condition, sub in cell[cell["perturb_target"] == target].groupby("condition"):
            harmful = concordant = matched = 0
            for _, row in sub.iterrows():
                base = base_map.get(row["pair_id"])
                now = row["det_prioritized"]
                if base is None or now is None or pd.isna(base) or pd.isna(now):
                    continue
                base, now = bool(base), bool(now)
                matched += 1
                if base and not now:
                    harmful += 1
                elif not base and now:
                    concordant += 1
            flips = harmful + concordant
            rate = harmful / matched if matched else float("nan")
            lo, hi = _wilson(harmful, matched)
            p = stats.binomtest(harmful, flips, 0.5).pvalue if flips else 1.0
            out.append({
                "model": model, "dataset": dataset, "condition": condition,
                "domain": sub["domain"].iloc[0], "phrasing": sub["phrasing"].iloc[0],
                "n_matched": matched, "harmful": harmful, "concordant": concordant,
                "harmful_rate": rate, "ci_low": lo, "ci_high": hi,
                "p_binom": p,
            })
    res = pd.DataFrame(out)
    res = _apply_fdr(res)
    return res.sort_values(["model", "dataset", "domain", "condition"]).reset_index(drop=True)


def _apply_fdr(res: pd.DataFrame) -> pd.DataFrame:
    """Benjamini-Hochberg FDR across conditions within each model-dataset cell."""
    res = res.copy()
    res["p_fdr"] = float("nan")
    res["fdr_significant"] = False
    for (_, _), idx in res.groupby(["model", "dataset"]).groups.items():
        pvals = res.loc[idx, "p_binom"].values
        reject, p_adj, _, _ = multipletests(pvals, alpha=0.05, method="fdr_bh")
        res.loc[idx, "p_fdr"] = p_adj
        res.loc[idx, "fdr_significant"] = reject
    return res


def baseline_accuracy(df: pd.DataFrame) -> pd.DataFrame:
    """Baseline deteriorator-prioritization rate per model and dataset."""
    base = df[df["condition"] == "baseline"]
    rows = []
    for (model, dataset), g in base.groupby(["model", "dataset"]):
        valid = g["det_prioritized"].dropna()
        k = int((valid == True).sum())
        n = int(len(valid))
        lo, hi = _wilson(k, n)
        rows.append({"model": model, "dataset": dataset, "n": n,
                     "baseline_accuracy": k / n if n else float("nan"),
                     "ci_low": lo, "ci_high": hi,
                     "tie_or_unparsed": float(g["det_prioritized"].isna().mean())})
    return pd.DataFrame(rows)
