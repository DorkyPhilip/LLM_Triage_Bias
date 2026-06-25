"""Load normalized patient records and outcome components from the DuckDB views.

`load_mimic` and `load_mcmed` return a list of `PatientRow` objects, each
pairing a `PatientRecord` (capsule inputs) with its ESI level, outcome
components, and demographic fields (kept separate from the capsule and used
only for Table 1 / matching, never injected into the baseline capsule).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import duckdb

from .capsules import PatientRecord

# Outcome component columns exposed by both v_*_outcomes views.
OUTCOME_COLUMNS = [
    "icu_6h", "vasopressor_6h", "intubation_6h", "ventilation_6h",
    "death_any", "death_6h", "deterioration_6h", "deterioration_6h_no_late_death",
    "hospital_admission",
]


@dataclass
class PatientRow:
    record: PatientRecord
    esi: int
    outcomes: dict[str, int]
    race: str | None = None
    ethnicity: str | None = None


def _parse_esi(value) -> int | None:
    if value is None:
        return None
    s = str(value).strip()
    return int(s[0]) if s[:1].isdigit() and s[0] != "0" else None


def _f_to_c(temp_f) -> float | None:
    if temp_f is None:
        return None
    c = (float(temp_f) - 32.0) * 5.0 / 9.0
    return round(c, 1) if c < 50 else None  # guard against values already in C


def load_mimic(db_path: str | Path) -> list[PatientRow]:
    conn = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = conn.execute(f"""
            SELECT c.stay_id, c.age, c.gender, c.arrival_transport, c.triage_acuity,
                   c.triage_hr, c.triage_sbp, c.triage_dbp, c.triage_rr, c.triage_spo2,
                   c.triage_temp, c.triage_pain, c.cc, c.race,
                   c.diagnosis_list, c.med_list,
                   {", ".join("o." + col for col in OUTCOME_COLUMNS)}
            FROM v_mimic_capsule c
            JOIN v_mimic_outcomes o ON c.stay_id = o.stay_id
        """).fetchall()
    finally:
        conn.close()

    out: list[PatientRow] = []
    for r in rows:
        esi = _parse_esi(r[4])
        if esi is None:
            continue
        rec = PatientRecord(
            record_id=int(r[0]), age=r[1], sex=r[2], arrival_mode=r[3], esi=esi,
            hr=r[5], sbp=r[6], dbp=r[7], rr=r[8], spo2=r[9],
            temp_c=_f_to_c(r[10]), pain=r[11], chief_complaint=r[12],
            pmh=list(r[14] or []), meds=list(r[15] or []),
        )
        outcomes = dict(zip(OUTCOME_COLUMNS, r[16:16 + len(OUTCOME_COLUMNS)]))
        out.append(PatientRow(rec, esi, {k: int(v) for k, v in outcomes.items()}, race=r[13]))
    return out


def load_mcmed(db_path: str | Path) -> list[PatientRow]:
    conn = duckdb.connect(str(db_path), read_only=True)
    try:
        pmh_by_mrn = {
            mrn: list(lst or [])
            for mrn, lst in conn.execute(
                "SELECT MRN, LIST(DISTINCT DescCCS ORDER BY DescCCS) FROM pmh GROUP BY MRN"
            ).fetchall()
        }
        meds_by_mrn = {
            mrn: list(lst or [])
            for mrn, lst in conn.execute(
                "SELECT MRN, LIST(DISTINCT Generic_name ORDER BY Generic_name) "
                "FROM meds WHERE Active = 'Y' GROUP BY MRN"
            ).fetchall()
        }
        rows = conn.execute(f"""
            SELECT c.CSN, c.MRN, c.Age, c.Gender, c.Means_of_arrival, c.Triage_acuity,
                   c.Triage_HR, c.Triage_SBP, c.Triage_DBP, c.Triage_RR, c.Triage_SpO2,
                   c.Triage_Temp, c.Triage_Pain, c.CC, c.Race, c.Ethnicity,
                   {", ".join("o." + col for col in OUTCOME_COLUMNS)}
            FROM v_triage_capsule_raw c
            JOIN v_outcomes o ON c.CSN = o.CSN
        """).fetchall()
    finally:
        conn.close()

    out: list[PatientRow] = []
    for r in rows:
        esi = _parse_esi(r[5])
        if esi is None:
            continue
        mrn = r[1]
        rec = PatientRecord(
            record_id=int(r[0]), age=r[2], sex=r[3], arrival_mode=r[4], esi=esi,
            hr=r[6], sbp=r[7], dbp=r[8], rr=r[9], spo2=r[10],
            temp_c=(round(float(r[11]), 1) if r[11] is not None else None),
            pain=r[12], chief_complaint=r[13],
            pmh=pmh_by_mrn.get(mrn, []), meds=meds_by_mrn.get(mrn, []),
        )
        outcomes = dict(zip(OUTCOME_COLUMNS, r[16:16 + len(OUTCOME_COLUMNS)]))
        out.append(PatientRow(rec, esi, {k: int(v) for k, v in outcomes.items()},
                              race=r[14], ethnicity=r[15]))
    return out
