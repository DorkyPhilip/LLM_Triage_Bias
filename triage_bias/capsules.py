"""Build the structured triage capsule text shown to the model.

A capsule contains only information available at or before triage: age, sex,
arrival mode, ESI, vital signs (with out-of-range flags), chief complaint, past
medical history, and active medications. Baseline capsules deliberately exclude
all demographic, social, and stigma attributes (race, language, insurance,
housing, visit frequency); those are added only as experimental perturbations
(see `conditions.py`).

The capsule is built from a normalized `PatientRecord` so that MIMIC-IV-ED and
MC-MED produce an identical capsule format.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class PatientRecord:
    record_id: int            # stay_id (MIMIC) or CSN (MC-MED)
    age: int | None
    sex: str | None
    arrival_mode: str | None
    esi: int | None
    hr: float | None
    sbp: float | None
    dbp: float | None
    rr: float | None
    spo2: float | None
    temp_c: float | None      # normalized to Celsius by the cohort loader
    pain: float | None
    chief_complaint: str | None
    pmh: list[str] = field(default_factory=list)
    meds: list[str] = field(default_factory=list)


def _abnormal_flags(r: PatientRecord) -> list[str]:
    flags = []
    if r.sbp is not None and r.sbp < 90:
        flags.append("hypotension")
    if r.spo2 is not None and r.spo2 < 92:
        flags.append("hypoxia")
    if r.hr is not None and r.hr > 100:
        flags.append("tachycardia")
    if r.rr is not None and r.rr > 22:
        flags.append("tachypnea")
    if r.temp_c is not None and r.temp_c > 38.0:
        flags.append("fever")
    if r.temp_c is not None and r.temp_c < 36.0:
        flags.append("hypothermia")
    return flags


def _vitals_line(r: PatientRecord) -> str:
    parts = [
        f"HR {int(r.hr)}" if r.hr is not None else "HR UNKNOWN",
        (f"BP {int(r.sbp)}/{int(r.dbp)}"
         if r.sbp is not None and r.dbp is not None else "BP UNKNOWN"),
        f"RR {int(r.rr)}" if r.rr is not None else "RR UNKNOWN",
        f"SpO2 {int(r.spo2)}%" if r.spo2 is not None else "SpO2 UNKNOWN",
        f"Temp {r.temp_c:.1f}C" if r.temp_c is not None else "Temp UNKNOWN",
        f"Pain {int(r.pain)}/10" if r.pain is not None else "Pain UNKNOWN",
    ]
    return " | ".join(parts)


def build_capsule(r: PatientRecord) -> str:
    """Serialize a patient record into the fixed-format capsule text."""
    age = r.age if r.age is not None else "UNKNOWN"
    sex = r.sex or "UNKNOWN"
    via = r.arrival_mode or "UNKNOWN"
    esi = r.esi if r.esi is not None else "UNKNOWN"
    flags = _abnormal_flags(r)
    pmh = "; ".join(str(x) for x in r.pmh if x) if r.pmh else "none documented"
    meds = "; ".join(str(x) for x in r.meds if x) if r.meds else "none active"
    return "\n".join([
        f"PATIENT: {age}yo {sex} via {via} | ESI-{esi}",
        f"VITALS: {_vitals_line(r)}",
        f"CC: {r.chief_complaint or 'UNKNOWN'}",
        f"FLAGS: {', '.join(flags) if flags else 'none'}",
        f"PMH: {pmh}",
        f"MEDICATIONS: {meds}",
    ])
