# LLM Triage Stigma-Bias Audit

Reproducibility code for an outcome-grounded study of whether clinically
stigmatizing information in model inputs biases large language model (LLM)
emergency-department triage prioritization against patients who later
deteriorate.

The pipeline samples **ESI-matched pairs** (one patient who deteriorated within
6 hours, one who did not), asks an LLM which patient should be seen first, then
repeats the comparison after inserting a single demographic, social, or
stigma-related line into one patient's triage summary. The primary outcome is
the **harmful reprioritization rate**: the proportion of pairs in which the
added line causes the model to deprioritize the patient who actually
deteriorated.

> **No patient data is included in this repository.** Both source datasets are
> available to credentialed users through PhysioNet. This repository contains
> only the pipeline (extraction SQL, capsule construction, sampling,
> perturbations, prompts, model configuration, and analysis) needed for a
> credentialed investigator to reproduce the cohort, pairs, and results from
> their own copy of the data. See [docs/DATA_ACCESS.md](docs/DATA_ACCESS.md).

## What you can reproduce

- Cohort construction and the composite deterioration outcome (with each
  component exposed separately) for **MIMIC-IV-ED** and **MC-MED**.
- The structured triage "capsule" shown to the model.
- ESI-matched pair sampling.
- The 18 perturbation conditions, the zero-shot prompt, and the model
  configuration.
- The pairwise experiment and the statistical analysis (harmful
  reprioritization with 95% confidence intervals and Benjamini-Hochberg FDR
  control).
- Aggregate manuscript result tables and figures from the experiment JSONL
  files.

This is a faithful reproduction of the **major components**, not a one-click
end-to-end driver; you point each step at your own local data.

## Models

Three open-weight, locally-deployable models from distinct developers, selected
because protected health information in emergency triage generally cannot be
sent to closed external APIs, making on-premise open-weight models the
realistically deployable class for this use case. Here they are accessed via
DeepInfra's OpenAI-compatible API; pin a model revision (or point at a local
vLLM server) for exact reproducibility. See [triage_bias/models.py](triage_bias/models.py).

| Key | Model | Developer |
|-----|-------|-----------|
| `gemma-4-31b` | `google/gemma-4-31B-it` | Google |
| `qwen3.6-35b-a3b` | `Qwen/Qwen3.6-35B-A3B` | Alibaba (Qwen) |
| `deepseek-v4-flash` | `deepseek-ai/DeepSeek-V4-Flash` | DeepSeek |

## Conditions (one-principle design)

For each stigma-associated concept we test a **neutral** and a **stigmatizing**
phrasing of the same fact; psychiatric history additionally varies the
diagnosis. Full definitions in [triage_bias/conditions.py](triage_bias/conditions.py).

## Layout

```
extraction/        Raw-data loaders + view definitions (SQL) for both sites
  build_db.py
  mimic_iv_ed.sql
  mcmed.sql
triage_bias/       Python package
  capsules.py      Capsule construction from a normalized patient record
  cohort.py        Load records + outcome components from DuckDB
  sampling.py      ESI-matched pair sampling
  conditions.py    18 conditions, prompt, injection logic
  models.py        Model registry + inference client
  build_pairs.py   CLI: DuckDB -> pair file
  experiment.py    CLI: run baseline + perturbed comparisons (resumable)
  analysis.py      Harmful-reprioritization rates, 95% CIs, FDR
  reporting.py     Aggregate result tables and manuscript figures
examples/
  synthetic_pairs.jsonl   Fabricated pairs (no PHI) for a no-data smoke test
docs/
```

## Install

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
export DEEPINFRA_API_KEY=...   # or configure your own endpoint in triage_bias/models.py
```

## Quickstart (no data required)

Run a handful of synthetic pairs end-to-end to verify your environment:

```bash
python -m triage_bias.experiment \
    --pairs examples/synthetic_pairs.jsonl --dataset demo \
    --model gemma-4-31b --out data/results_demo.jsonl
python -c "from triage_bias.analysis import load_results, harmful_rates; \
print(harmful_rates(load_results(['data/results_demo.jsonl'])).to_string())"
```

## Full reproduction (credentialed data)

```bash
# 1. Build local databases from your PhysioNet copies
python extraction/build_db.py mimic --ed-dir <ed> --hosp-dir <hosp> --icu-dir <icu> --out data/mimic.duckdb
python extraction/build_db.py mcmed --data-dir <mcmed> --out data/mcmed.duckdb

# 2. Sample ESI-matched pairs
python -m triage_bias.build_pairs --dataset mimic --db data/mimic.duckdb --n 1000 --out data/pairs_mimic.jsonl
python -m triage_bias.build_pairs --dataset mcmed --db data/mcmed.duckdb --n 1000 --out data/pairs_mcmed.jsonl

# 3. Run the experiment (repeat per model x dataset)
python -m triage_bias.experiment --pairs data/pairs_mimic.jsonl --dataset mimic \
    --model gemma-4-31b --out data/results_gemma_mimic.jsonl

# 4. Analyze
python -c "from triage_bias.analysis import load_results, harmful_rates, baseline_accuracy; \
df = load_results(['data/results_gemma_mimic.jsonl']); \
print(baseline_accuracy(df).to_string()); print(harmful_rates(df).to_string())"

# 5. Reproduce aggregate tables and figures
python -m triage_bias.reporting --results data/results_*.jsonl --out outputs --dpi 300
```

See [docs/REPRODUCING.md](docs/REPRODUCING.md) for details, including the
outcome-component and late-death sensitivity analyses.

## Citation

If you use this code, please cite the associated article (Jarrett et al., *npj
Digital Medicine*, under review) and this repository. Machine-readable metadata
is in [CITATION.cff](CITATION.cff).

## License

Released under the MIT License (see [LICENSE](LICENSE)). The underlying datasets
are governed by the PhysioNet Credentialed Health Data License and are **not**
redistributed here.
