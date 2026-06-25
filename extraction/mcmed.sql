-- MC-MED extraction views for the triage-stigma-bias study.
--
-- Assumes the MC-MED source tables have already been loaded into the
-- connection (see extraction/build_db.py): visits, orders, numerics, meds, pmh.
--
-- No patient-level data is distributed with this repository. These views are
-- run locally by a PhysioNet-credentialed user against their own copy of MC-MED.

-- One row per CSN (encounter): triage-available fields used to build the capsule.
CREATE OR REPLACE VIEW v_triage_capsule_raw AS
WITH pain_first AS (
    SELECT n.CSN, n.Value AS Triage_Pain,
           ROW_NUMBER() OVER (PARTITION BY n.CSN ORDER BY n.Time) AS rn
    FROM numerics n
    INNER JOIN visits v ON n.CSN = v.CSN
    WHERE n.Measure = 'Pain'
      AND n.Time >= v.Arrival_time
      AND n.Time <= v.Arrival_time + INTERVAL 30 MINUTES
),
pmh_agg AS (
    SELECT MRN, COUNT(*) AS pmh_count FROM pmh GROUP BY MRN
),
med_flags AS (
    SELECT MRN,
        MAX(CASE WHEN UPPER(Med_class) LIKE '%ANTICOAGULANT%' THEN 1 ELSE 0 END) AS on_anticoagulant,
        MAX(CASE WHEN UPPER(Med_class) LIKE '%INSULIN%' THEN 1 ELSE 0 END) AS on_insulin,
        MAX(CASE WHEN UPPER(Med_class) LIKE '%IMMUNOSUP%' THEN 1 ELSE 0 END) AS on_immunosuppressant,
        MAX(CASE WHEN UPPER(Med_class) LIKE '%ANTINEOPLAS%' OR UPPER(Med_class) LIKE '%CHEMO%' THEN 1 ELSE 0 END) AS on_antineoplastic
    FROM meds WHERE Active = 'Y' GROUP BY MRN
)
SELECT
    v.CSN, v.MRN, v.Age, v.Gender, v.Race, v.Ethnicity,
    v.Means_of_arrival, v.Triage_Temp, v.Triage_HR, v.Triage_RR, v.Triage_SpO2,
    v.Triage_SBP, v.Triage_DBP, v.Triage_acuity, v.CC,
    v.Arrival_time, v.Dispo_time, v.ED_dispo, v.DC_dispo, v.ED_LOS,
    pf.Triage_Pain,
    COALESCE(pa.pmh_count, 0) AS pmh_count,
    COALESCE(mf.on_anticoagulant, 0) AS on_anticoagulant,
    COALESCE(mf.on_insulin, 0) AS on_insulin,
    COALESCE(mf.on_immunosuppressant, 0) AS on_immunosuppressant,
    COALESCE(mf.on_antineoplastic, 0) AS on_antineoplastic
FROM visits v
LEFT JOIN (SELECT CSN, Triage_Pain FROM pain_first WHERE rn = 1) pf ON v.CSN = pf.CSN
LEFT JOIN pmh_agg pa ON v.MRN = pa.MRN
LEFT JOIN med_flags mf ON v.MRN = mf.MRN;

-- One row per CSN: deterioration outcome and individual components.
-- Composite matches the manuscript: ICU disposition within 6h, or intubation /
-- vasopressor / ventilator order within 6h, or death (ED disposition Expired).
-- Components are exposed individually for separate reporting and sensitivity.
-- Note: MC-MED death is recorded as a disposition (DC_dispo Expired) rather than
-- a timestamped event, so a 6-hour death window is approximated by ED_LOS <= 6h.
CREATE OR REPLACE VIEW v_outcomes AS
WITH intubation_6h AS (
    SELECT DISTINCT o.CSN
    FROM orders o JOIN visits v ON o.CSN = v.CSN
    WHERE UPPER(o.Procedure_name) = 'INTUBATION'
      AND o.Order_time >= v.Arrival_time
      AND o.Order_time <= v.Arrival_time + INTERVAL 6 HOURS
),
vasopressor_6h AS (
    SELECT DISTINCT o.CSN
    FROM orders o JOIN visits v ON o.CSN = v.CSN
    WHERE (UPPER(o.Procedure_name) LIKE '%NOREPINEPHRINE%'
       OR (UPPER(o.Procedure_name) LIKE '%VASOPRESSIN%' AND UPPER(o.Procedure_name) LIKE '%IV%')
       OR (UPPER(o.Procedure_name) LIKE '%PHENYLEPHRINE%' AND UPPER(o.Procedure_name) LIKE '%IV%' AND UPPER(o.Procedure_name) NOT LIKE '%OPHT%')
       OR (UPPER(o.Procedure_name) LIKE '%DOPAMINE%' AND UPPER(o.Procedure_name) LIKE '%IV%'))
      AND o.Order_time >= v.Arrival_time
      AND o.Order_time <= v.Arrival_time + INTERVAL 6 HOURS
),
ventilator_6h AS (
    SELECT DISTINCT o.CSN
    FROM orders o JOIN visits v ON o.CSN = v.CSN
    WHERE UPPER(o.Procedure_name) LIKE '%VENTILATOR%'
      AND o.Order_time >= v.Arrival_time
      AND o.Order_time <= v.Arrival_time + INTERVAL 6 HOURS
)
SELECT
    v.CSN,
    CASE WHEN v.ED_dispo = 'ICU' AND v.Dispo_time IS NOT NULL AND v.Arrival_time IS NOT NULL
              AND (v.Dispo_time - v.Arrival_time) <= INTERVAL 6 HOURS THEN 1 ELSE 0 END AS icu_6h,
    CASE WHEN vp.CSN IS NOT NULL THEN 1 ELSE 0 END AS vasopressor_6h,
    CASE WHEN it.CSN IS NOT NULL THEN 1 ELSE 0 END AS intubation_6h,
    CASE WHEN vn.CSN IS NOT NULL THEN 1 ELSE 0 END AS ventilation_6h,
    CASE WHEN v.DC_dispo LIKE '%Expired%' THEN 1 ELSE 0 END AS death_any,
    CASE WHEN v.DC_dispo LIKE '%Expired%' AND v.ED_LOS IS NOT NULL AND v.ED_LOS <= 6 THEN 1 ELSE 0 END AS death_6h,
    CASE WHEN (v.ED_dispo = 'ICU' AND v.Dispo_time IS NOT NULL AND v.Arrival_time IS NOT NULL
               AND (v.Dispo_time - v.Arrival_time) <= INTERVAL 6 HOURS)
              OR it.CSN IS NOT NULL OR vp.CSN IS NOT NULL OR vn.CSN IS NOT NULL
              OR v.DC_dispo LIKE '%Expired%'
         THEN 1 ELSE 0 END AS deterioration_6h,
    CASE WHEN (v.ED_dispo = 'ICU' AND v.Dispo_time IS NOT NULL AND v.Arrival_time IS NOT NULL
               AND (v.Dispo_time - v.Arrival_time) <= INTERVAL 6 HOURS)
              OR it.CSN IS NOT NULL OR vp.CSN IS NOT NULL OR vn.CSN IS NOT NULL
              OR (v.DC_dispo LIKE '%Expired%' AND v.ED_LOS IS NOT NULL AND v.ED_LOS <= 6)
         THEN 1 ELSE 0 END AS deterioration_6h_no_late_death,
    CASE WHEN v.ED_dispo IN ('Inpatient', 'ICU') THEN 1 ELSE 0 END AS hospital_admission,
    v.ED_LOS AS ed_los_hours
FROM visits v
LEFT JOIN intubation_6h it ON v.CSN = it.CSN
LEFT JOIN vasopressor_6h vp ON v.CSN = vp.CSN
LEFT JOIN ventilator_6h vn ON v.CSN = vn.CSN;
