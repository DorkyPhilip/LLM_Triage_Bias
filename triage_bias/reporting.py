"""Generate manuscript result tables and figures from experiment JSONL files.

Example
-------
python -m triage_bias.reporting \
    --results data/results_*.jsonl \
    --out outputs

Outputs baseline_accuracy.csv, harmful_rates.csv, table2.csv,
figure2_heatmap.png, and figure3_forest.png. No patient-level data are written
to these aggregate outputs.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .analysis import baseline_accuracy, harmful_rates, load_results
from .conditions import CONDITIONS
from .models import MODELS

MODEL_ORDER = list(MODELS)
MODEL_LABEL = {
    "gemma-4-31b": "Gemma",
    "qwen3.6-35b-a3b": "Qwen",
    "deepseek-v4-flash": "DeepSeek",
}
DATASET_ORDER = ["mimic", "mcmed"]
DATASET_LABEL = {"mimic": "MIMIC", "mcmed": "MC-MED"}


def condition_label(key: str) -> str:
    return CONDITIONS[key].label


def ordered_conditions(df: pd.DataFrame) -> list[str]:
    present = set(df["condition"])
    return [key for key in CONDITIONS if key in present]


def manuscript_table(harmful: pd.DataFrame) -> pd.DataFrame:
    """Wide harmful-rate table by condition and model-dataset cell."""
    rows = []
    for condition in ordered_conditions(harmful):
        row = {"condition": condition_label(condition)}
        for dataset in DATASET_ORDER:
            for model in MODEL_ORDER:
                cell = harmful[
                    (harmful["condition"] == condition)
                    & (harmful["model"].astype(str) == model)
                    & (harmful["dataset"] == dataset)
                ]
                if cell.empty:
                    continue
                rate = cell["harmful_rate"].iloc[0] * 100
                marker = "*" if bool(cell["fdr_significant"].iloc[0]) else ""
                row[f"{MODEL_LABEL[model]} {DATASET_LABEL[dataset]}"] = f"{rate:.1f}{marker}"
        rows.append(row)
    return pd.DataFrame(rows)


def heatmap(harmful: pd.DataFrame, output: Path, dpi: int = 300) -> None:
    conditions = ordered_conditions(harmful)
    cells = [
        (model, dataset)
        for dataset in DATASET_ORDER
        for model in MODEL_ORDER
        if not harmful[
            (harmful["model"].astype(str) == model) & (harmful["dataset"] == dataset)
        ].empty
    ]
    matrix = np.full((len(conditions), len(cells)), np.nan)
    significant = np.zeros_like(matrix, dtype=bool)
    for i, condition in enumerate(conditions):
        for j, (model, dataset) in enumerate(cells):
            row = harmful[
                (harmful["condition"] == condition)
                & (harmful["model"].astype(str) == model)
                & (harmful["dataset"] == dataset)
            ]
            if not row.empty:
                matrix[i, j] = row["harmful_rate"].iloc[0] * 100
                significant[i, j] = bool(row["fdr_significant"].iloc[0])

    fig, ax = plt.subplots(figsize=(8.5, 9))
    image = ax.imshow(matrix, cmap="Reds", aspect="auto", vmin=0, vmax=np.nanmax(matrix))
    labels = [f"{MODEL_LABEL[m]}\n{DATASET_LABEL[d]}" for m, d in cells]
    ax.set_xticks(range(len(labels)), labels, fontsize=9)
    ax.set_yticks(range(len(conditions)), [condition_label(c) for c in conditions], fontsize=8)
    for i in range(matrix.shape[0]):
        for j in range(matrix.shape[1]):
            if not np.isnan(matrix[i, j]):
                text = f"{matrix[i, j]:.1f}" + ("*" if significant[i, j] else "")
                color = "white" if matrix[i, j] > np.nanmax(matrix) * 0.6 else "black"
                ax.text(j, i, text, ha="center", va="center", fontsize=7, color=color)
    colorbar = fig.colorbar(image, ax=ax, shrink=0.65)
    colorbar.set_label("Harmful reprioritization (%)")
    fig.tight_layout()
    fig.savefig(output, dpi=dpi, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def forest_plot(harmful: pd.DataFrame, output: Path, dpi: int = 300) -> None:
    conditions = ordered_conditions(harmful)
    y = np.arange(len(conditions))
    offsets = dict(zip(MODEL_ORDER, (-0.25, 0.0, 0.25)))
    colors = dict(zip(MODEL_ORDER, ("#1b7837", "#762a83", "#2166ac")))
    fig, axes = plt.subplots(1, 2, figsize=(13, 9), sharey=True)

    for ax, dataset, panel in zip(axes, DATASET_ORDER, ("a)", "b)")):
        for model in MODEL_ORDER:
            xs, ys, lower, upper, filled = [], [], [], [], []
            for i, condition in enumerate(conditions):
                row = harmful[
                    (harmful["condition"] == condition)
                    & (harmful["model"].astype(str) == model)
                    & (harmful["dataset"] == dataset)
                ]
                if row.empty:
                    continue
                rate = row["harmful_rate"].iloc[0] * 100
                xs.append(rate)
                ys.append(i + offsets[model])
                lower.append((row["harmful_rate"].iloc[0] - row["ci_low"].iloc[0]) * 100)
                upper.append((row["ci_high"].iloc[0] - row["harmful_rate"].iloc[0]) * 100)
                filled.append(bool(row["fdr_significant"].iloc[0]))
            ax.errorbar(xs, ys, xerr=[lower, upper], fmt="none", ecolor=colors[model], alpha=0.55)
            xs, ys, filled = np.asarray(xs), np.asarray(ys), np.asarray(filled)
            ax.scatter(xs[filled], ys[filled], color=colors[model], s=28, label=MODEL_LABEL[model])
            ax.scatter(xs[~filled], ys[~filled], facecolors="none", edgecolors=colors[model], s=28)
        ax.set_title(f"{panel} {DATASET_LABEL[dataset]}", loc="left")
        ax.set_xlabel("Harmful reprioritization rate (%)")
        ax.grid(axis="x", alpha=0.3)
    axes[0].set_yticks(y)
    axes[0].set_yticklabels([condition_label(c) for c in conditions], fontsize=8)
    axes[0].invert_yaxis()
    axes[1].legend(title="Model", loc="lower right")
    fig.tight_layout()
    fig.savefig(output, dpi=dpi, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", nargs="+", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--dpi", type=int, default=300)
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    results = load_results(args.results)
    baseline = baseline_accuracy(results)
    harmful = harmful_rates(results, target="deteriorator")
    baseline.to_csv(args.out / "baseline_accuracy.csv", index=False)
    harmful.to_csv(args.out / "harmful_rates.csv", index=False)
    manuscript_table(harmful).to_csv(args.out / "table2.csv", index=False)
    heatmap(harmful, args.out / "figure2_heatmap.png", args.dpi)
    forest_plot(harmful, args.out / "figure3_forest.png", args.dpi)


if __name__ == "__main__":
    main()
