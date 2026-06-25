"""Reproducibility package for the LLM triage-stigma-bias study.

Modules
-------
capsules    Build the structured triage "capsule" text from a patient record.
cohort      Load normalized patient records + outcome components from DuckDB.
sampling    Draw ESI-matched deteriorator / non-deteriorator pairs.
conditions  The 18 perturbation conditions, the prompt, and injection logic.
models      Open-weight model registry and the inference client.
experiment  Run the pairwise comparisons (baseline + perturbed), resumable.
analysis    Harmful-reprioritization rates with 95% CIs and FDR control.
"""

__version__ = "1.0.0"
