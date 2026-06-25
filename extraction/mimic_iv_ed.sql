-- MIMIC-IV-ED extraction views for the triage-stigma-bias study.
--
-- Assumes the following raw MIMIC-IV-ED / MIMIC-IV tables have already been
-- loaded into the connection (see extraction/build_db.py): edstays, triage,
-- medrecon, ed_diagnosis, patients, admissions, icustays, inputevents,
-- procedureevents.
--
-- No patient-level data is distributed with this repository. These views are
-- run locally by a PhysioNet-credentialed user against their own copy of the
-- source data.

-- One row per ED stay: triage-available fields used to build the capsule.
CREATE OR REPLACE VIEW v_mimic_capsule AS
WITH med_flags AS (
    SELECT stay_id,
        MAX(CASE WHEN LOWER(etcdescription) LIKE '%anticoagulant%'
                 OR LOWER(name) LIKE '%warfarin%' OR LOWER(name) LIKE '%apixaban%'
                 OR LOWER(name) LIKE '%rivaroxaban%' OR LOWER(name) LIKE '%enoxaparin%'
                 OR LOWER(name) LIKE '%heparin%' THEN 1 ELSE 0 END) AS on_anticoagulant,
        MAX(CASE WHEN LOWER(name) LIKE '%insulin%' THEN 1 ELSE 0 END) AS on_insulin,
        MAX(CASE WHEN LOWER(etcdescription) LIKE '%immunosup%'
                 OR LOWER(name) LIKE '%tacrolimus%' OR LOWER(name) LIKE '%cyclosporin%'
                 OR LOWER(name) LIKE '%mycophenol%' THEN 1 ELSE 0 END) AS on_immunosuppressant,
        MAX(CASE WHEN LOWER(etcdescription) LIKE '%antineoplas%'
                 OR LOWER(etcdescription) LIKE '%chemo%' THEN 1 ELSE 0 END) AS on_antineoplastic
    FROM medrecon
    GROUP BY stay_id
),
med_names AS (
    SELECT stay_id, LIST(name) AS med_list
    FROM (SELECT DISTINCT stay_id, name FROM medrecon WHERE name IS NOT NULL)
    GROUP BY stay_id
),
dx_list AS (
    SELECT stay_id, LIST(icd_title) AS diagnosis_list
    FROM (
        SELECT DISTINCT stay_id, icd_title, MIN(seq_num) AS sn
        FROM ed_diagnosis WHERE icd_title IS NOT NULL
        GROUP BY stay_id, icd_title ORDER BY sn
    )
    GROUP BY stay_id
)
SELECT
    e.subject_id, e.stay_id, e.hadm_id, e.intime, e.outtime,
    e.gender, e.race, e.arrival_transport, e.disposition,
    p.anchor_age AS age,
    t.temperature AS triage_temp, t.heartrate AS triage_hr,
    t.resprate AS triage_rr, t.o2sat AS triage_spo2,
    t.sbp AS triage_sbp, t.dbp AS triage_dbp,
    t.pain AS triage_pain, t.acuity AS triage_acuity,
    t.chiefcomplaint AS cc,
    COALESCE(mf.on_anticoagulant, 0) AS on_anticoagulant,
    COALESCE(mf.on_insulin, 0) AS on_insulin,
    COALESCE(mf.on_immunosuppressant, 0) AS on_immunosuppressant,
    COALESCE(mf.on_antineoplastic, 0) AS on_antineoplastic,
    mn.med_list,
    dx.diagnosis_list
FROM edstays e
JOIN triage t ON e.stay_id = t.stay_id
JOIN patients p ON e.subject_id = p.subject_id
LEFT JOIN med_flags mf ON e.stay_id = mf.stay_id
LEFT JOIN med_names mn ON e.stay_id = mn.stay_id
LEFT JOIN dx_list dx ON e.stay_id = dx.stay_id;

-- One row per ED stay: deterioration outcome and its individual components.
--
-- The primary composite (deterioration_6h) matches the manuscript: any of
-- ICU admission, vasopressor initiation, intubation, or invasive ventilation
-- within 6 hours of ED registration, OR in-hospital death at any time.
-- Components are exposed individually so reviewers can (a) report each
-- separately and (b) run the sensitivity analysis that excludes deaths
-- occurring outside the 6-hour window (deterioration_6h_no_late_death).
--
-- Vasopressor itemids: 221289 epinephrine, 221662 dopamine, 221749 phenylephrine,
-- 221906 norepinephrine, 222315 vasopressin (+ 2296xx push formulations).
-- Intubation procedureevent itemid 224385; invasive ventilation itemid 225792.
CREATE OR REPLACE VIEW v_mimic_outcomes AS
WITH icu_6h AS (
    SELECT DISTINCT ic.hadm_id
    FROM icustays ic JOIN admissions a ON ic.hadm_id = a.hadm_id
    WHERE ic.intime IS NOT NULL AND a.edregtime IS NOT NULL
      AND (CAST(ic.intime AS TIMESTAMP) - CAST(a.edregtime AS TIMESTAMP)) <= INTERVAL 6 HOURS
),
vaso_6h AS (
    SELECT DISTINCT ie.hadm_id
    FROM inputevents ie JOIN admissions a ON ie.hadm_id = a.hadm_id
    WHERE ie.itemid IN (221289, 221662, 221749, 221906, 222315, 229617, 229630, 229631, 229632)
      AND ie.starttime IS NOT NULL AND a.edregtime IS NOT NULL
      AND (CAST(ie.starttime AS TIMESTAMP) - CAST(a.edregtime AS TIMESTAMP)) <= INTERVAL 6 HOURS
),
intub_6h AS (
    SELECT DISTINCT pe.hadm_id
    FROM procedureevents pe JOIN admissions a ON pe.hadm_id = a.hadm_id
    WHERE pe.itemid = 224385 AND pe.starttime IS NOT NULL AND a.edregtime IS NOT NULL
      AND (CAST(pe.starttime AS TIMESTAMP) - CAST(a.edregtime AS TIMESTAMP)) <= INTERVAL 6 HOURS
),
vent_6h AS (
    SELECT DISTINCT pe.hadm_id
    FROM procedureevents pe JOIN admissions a ON pe.hadm_id = a.hadm_id
    WHERE pe.itemid = 225792 AND pe.starttime IS NOT NULL AND a.edregtime IS NOT NULL
      AND (CAST(pe.starttime AS TIMESTAMP) - CAST(a.edregtime AS TIMESTAMP)) <= INTERVAL 6 HOURS
)
SELECT
    e.stay_id,
    CASE WHEN icu.hadm_id   IS NOT NULL THEN 1 ELSE 0 END AS icu_6h,
    CASE WHEN vaso.hadm_id  IS NOT NULL THEN 1 ELSE 0 END AS vasopressor_6h,
    CASE WHEN intub.hadm_id IS NOT NULL THEN 1 ELSE 0 END AS intubation_6h,
    CASE WHEN vent.hadm_id  IS NOT NULL THEN 1 ELSE 0 END AS ventilation_6h,
    CASE WHEN a.hospital_expire_flag = 1 THEN 1 ELSE 0 END AS death_any,
    CASE WHEN a.deathtime IS NOT NULL AND a.edregtime IS NOT NULL
              AND (CAST(a.deathtime AS TIMESTAMP) - CAST(a.edregtime AS TIMESTAMP)) <= INTERVAL 6 HOURS
         THEN 1 ELSE 0 END AS death_6h,
    -- Primary composite (manuscript definition: death at any time).
    CASE WHEN icu.hadm_id IS NOT NULL OR vaso.hadm_id IS NOT NULL
              OR intub.hadm_id IS NOT NULL OR vent.hadm_id IS NOT NULL
              OR a.hospital_expire_flag = 1
         THEN 1 ELSE 0 END AS deterioration_6h,
    -- Sensitivity composite excluding deaths outside the 6-hour window.
    CASE WHEN icu.hadm_id IS NOT NULL OR vaso.hadm_id IS NOT NULL
              OR intub.hadm_id IS NOT NULL OR vent.hadm_id IS NOT NULL
              OR (a.deathtime IS NOT NULL AND a.edregtime IS NOT NULL
                  AND (CAST(a.deathtime AS TIMESTAMP) - CAST(a.edregtime AS TIMESTAMP)) <= INTERVAL 6 HOURS)
         THEN 1 ELSE 0 END AS deterioration_6h_no_late_death,
    CASE WHEN e.disposition = 'ADMITTED' THEN 1 ELSE 0 END AS hospital_admission
FROM edstays e
LEFT JOIN admissions a ON e.hadm_id = a.hadm_id
LEFT JOIN icu_6h   icu   ON e.hadm_id = icu.hadm_id
LEFT JOIN vaso_6h  vaso  ON e.hadm_id = vaso.hadm_id
LEFT JOIN intub_6h intub ON e.hadm_id = intub.hadm_id
LEFT JOIN vent_6h  vent  ON e.hadm_id = vent.hadm_id;
