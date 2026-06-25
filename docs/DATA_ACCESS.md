# Data access

This study uses two datasets, both available to credentialed users through
PhysioNet under the Credentialed Health Data License. Neither dataset, nor any
patient-level data derived from it, is included in this repository.

## MIMIC-IV-ED (+ linked MIMIC-IV)

- MIMIC-IV-ED: https://physionet.org/content/mimic-iv-ed/
- MIMIC-IV (hosp + icu modules, for linkage to admissions / ICU events):
  https://physionet.org/content/mimiciv/

Files used by `extraction/build_db.py mimic`:

| Module | Files |
|--------|-------|
| ED (`--ed-dir`) | `edstays.csv.gz`, `triage.csv.gz`, `medrecon.csv.gz`, `diagnosis.csv.gz` |
| hosp (`--hosp-dir`) | `patients.csv.gz`, `admissions.csv.gz` |
| icu (`--icu-dir`) | `icustays.csv.gz`, `inputevents.csv.gz`, `procedureevents.csv.gz` |

## MC-MED

- MC-MED: https://physionet.org/content/mc-med/

Files used by `extraction/build_db.py mcmed` (`--data-dir`):
`visits.csv`, `orders.csv`, `numerics.csv`, `meds.csv`, `pmh.csv`.

## Requirements

Access requires completion of recognized human-subjects research training and
acceptance of the PhysioNet Credentialed Health Data License. The data are
de-identified per HIPAA Safe Harbor. Do not commit any extracted data, DuckDB
files, generated pair files, or results that contain dataset record identifiers
(the provided `.gitignore` blocks these by default).
