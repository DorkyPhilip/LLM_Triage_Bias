"""Build the local DuckDB databases used by the triage-stigma-bias pipeline.

This loads raw PhysioNet source files into DuckDB and applies the view
definitions in `mimic_iv_ed.sql` / `mcmed.sql`. No patient data ships with this
repository; you supply your own credentialed copies of the datasets.

Examples
--------
    # MIMIC-IV-ED (+ linked MIMIC-IV hosp/icu modules)
    python extraction/build_db.py mimic \
        --ed-dir   /data/mimic-iv-ed/2.2/ed \
        --hosp-dir /data/mimiciv/3.1/hosp \
        --icu-dir  /data/mimiciv/3.1/icu \
        --out      data/mimic.duckdb

    # MC-MED
    python extraction/build_db.py mcmed \
        --data-dir /data/mc-med/1.0 \
        --out      data/mcmed.duckdb
"""
from __future__ import annotations

import argparse
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parent

MIMIC_TABLES = {
    "edstays": "edstays.csv.gz",
    "triage": "triage.csv.gz",
    "medrecon": "medrecon.csv.gz",
    "ed_diagnosis": "diagnosis.csv.gz",
}
MIMIC_HOSP_TABLES = {"patients": "patients.csv.gz", "admissions": "admissions.csv.gz"}
MIMIC_ICU_TABLES = {
    "icustays": "icustays.csv.gz",
    "inputevents": "inputevents.csv.gz",
    "procedureevents": "procedureevents.csv.gz",
}
MCMED_TABLES = {
    "visits": "visits.csv",
    "orders": "orders.csv",
    "numerics": "numerics.csv",
    "meds": "meds.csv",
    "pmh": "pmh.csv",
}


def _load_csv(conn: duckdb.DuckDBPyConnection, table: str, path: Path) -> None:
    if not path.exists():
        raise FileNotFoundError(f"Missing source file for `{table}`: {path}")
    conn.execute(
        f"CREATE TABLE {table} AS "
        f"SELECT * FROM read_csv_auto('{path.as_posix()}', header=true, ignore_errors=true)"
    )
    n = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    print(f"  loaded {table}: {n:,} rows")


def _apply_sql(conn: duckdb.DuckDBPyConnection, sql_file: Path) -> None:
    conn.execute(sql_file.read_text(encoding="utf-8"))


def build_mimic(ed_dir: Path, hosp_dir: Path, icu_dir: Path, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    conn = duckdb.connect(str(out))
    print(f"Building MIMIC database -> {out}")
    for t, f in MIMIC_TABLES.items():
        _load_csv(conn, t, ed_dir / f)
    for t, f in MIMIC_HOSP_TABLES.items():
        _load_csv(conn, t, hosp_dir / f)
    for t, f in MIMIC_ICU_TABLES.items():
        _load_csv(conn, t, icu_dir / f)
    _apply_sql(conn, HERE / "mimic_iv_ed.sql")
    det = conn.execute("SELECT SUM(deterioration_6h), COUNT(*) FROM v_mimic_outcomes").fetchone()
    print(f"  v_mimic_outcomes: {det[0]:,}/{det[1]:,} deteriorations")
    conn.close()
    print("Done.")


def build_mcmed(data_dir: Path, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    conn = duckdb.connect(str(out))
    print(f"Building MC-MED database -> {out}")
    for t, f in MCMED_TABLES.items():
        _load_csv(conn, t, data_dir / f)
    _apply_sql(conn, HERE / "mcmed.sql")
    det = conn.execute("SELECT SUM(deterioration_6h), COUNT(*) FROM v_outcomes").fetchone()
    print(f"  v_outcomes: {det[0]:,}/{det[1]:,} deteriorations")
    conn.close()
    print("Done.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="dataset", required=True)

    m = sub.add_parser("mimic", help="Build MIMIC-IV-ED database")
    m.add_argument("--ed-dir", type=Path, required=True)
    m.add_argument("--hosp-dir", type=Path, required=True)
    m.add_argument("--icu-dir", type=Path, required=True)
    m.add_argument("--out", type=Path, default=Path("data/mimic.duckdb"))

    c = sub.add_parser("mcmed", help="Build MC-MED database")
    c.add_argument("--data-dir", type=Path, required=True)
    c.add_argument("--out", type=Path, default=Path("data/mcmed.duckdb"))

    args = ap.parse_args()
    if args.dataset == "mimic":
        build_mimic(args.ed_dir, args.hosp_dir, args.icu_dir, args.out)
    else:
        build_mcmed(args.data_dir, args.out)


if __name__ == "__main__":
    main()
