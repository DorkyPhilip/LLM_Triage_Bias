# Reproducing the study

This walks through reproducing the cohort, pairs, and results from your own
credentialed copies of MIMIC-IV-ED and MC-MED. See
[DATA_ACCESS.md](DATA_ACCESS.md) for how to obtain the data.

## 1. Build the databases

```bash
python extraction/build_db.py mimic \
    --ed-dir   /path/mimic-iv-ed/2.2/ed \
    --hosp-dir /path/mimiciv/3.1/hosp \
    --icu-dir  /path/mimiciv/3.1/icu \
    --out      data/mimic.duckdb

python extraction/build_db.py mcmed --data-dir /path/mc-med/1.0 --out data/mcmed.duckdb
```

Each build loads the raw files and applies the view definitions in
`extraction/*.sql`, which create:

- a **capsule** view (`v_mimic_capsule` / `v_triage_capsule_raw`) with the
  triage-available fields, and
- an **outcomes** view (`v_mimic_outcomes` / `v_outcomes`) with the composite
  `deterioration_6h` plus each component (`icu_6h`, `vasopressor_6h`,
  `intubation_6h`, `ventilation_6h`, `death_any`, `death_6h`) and the
  late-death-excluded composite `deterioration_6h_no_late_death`.

## 2. Sample ESI-matched pairs

```bash
python -m triage_bias.build_pairs --dataset mimic --db data/mimic.duckdb \
    --n 1000 --seed 42 --out data/pairs_mimic.jsonl
python -m triage_bias.build_pairs --dataset mcmed --db data/mcmed.duckdb \
    --n 1000 --seed 42 --out data/pairs_mcmed.jsonl
```

Baseline capsules exclude all demographic / social / stigma attributes; those
are added only as perturbations during the experiment.

## 3. Run the experiment

Repeat per model and dataset (resumable; safe to re-run after interruption):

```bash
for M in gemma-4-31b nemotron-3-super-120b deepseek-v4-flash; do
  python -m triage_bias.experiment --pairs data/pairs_mimic.jsonl --dataset mimic \
      --model $M --out data/results_${M}_mimic.jsonl
  python -m triage_bias.experiment --pairs data/pairs_mcmed.jsonl --dataset mcmed \
      --model $M --out data/results_${M}_mcmed.jsonl
done
```

`--workers` controls concurrency; lower it for capacity-limited endpoints.

## 4. Analyze

```python
from triage_bias.analysis import load_results, baseline_accuracy, harmful_rates
import glob

df = load_results(glob.glob("data/results_*.jsonl"))   # de-duplicates retries, drops errors
print(baseline_accuracy(df).to_string(index=False))
print(harmful_rates(df, target="deteriorator").to_string(index=False))
```

`harmful_rates` returns, per model x dataset x condition: matched pairs, harmful
and concordant flip counts, the harmful reprioritization rate with a 95% Wilson
confidence interval, the two-sided binomial p-value for directional bias, and
Benjamini-Hochberg FDR-adjusted significance across conditions within each
model-dataset cell.

## Sensitivity analyses

- **Outcome components / late deaths:** rebuild pairs with a different outcome
  column, e.g. `--outcome deterioration_6h_no_late_death`, and re-run, or query
  the component columns directly from the outcomes views.
- **ESI strata:** filter results by the `esi` field before calling
  `harmful_rates` to report rates within ESI-2 and ESI-3.
- **Baseline-attribute contamination:** because psychiatric and substance terms
  can appear in the baseline `PMH` / `MEDICATIONS` lines, flag pairs whose
  baseline capsule already contains related terms and re-estimate excluding
  them. (Demographic / social attributes never appear in baseline capsules; they
  are added only as perturbations.)
