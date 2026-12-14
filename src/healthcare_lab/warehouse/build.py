"""Build a local star-schema data mart with DuckDB."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from healthcare_lab.config import ROOT, LabConfig

SCHEMA_SQL = ROOT / "sql" / "schema" / "star_schema.sql"


def build_warehouse(cfg: LabConfig, tables: dict[str, pd.DataFrame] | None = None) -> dict[str, Any]:
    data_dir = cfg.path("data_dir")
    wh_dir = cfg.path("warehouse_dir")
    wh_dir.mkdir(parents=True, exist_ok=True)
    db_path = wh_dir / "healthcare_lab.duckdb"
    period = cfg.section("period")

    if tables is None:
        tables = _load_parquet(data_dir)

    if db_path.exists():
        db_path.unlink()

    con = duckdb.connect(str(db_path))
    try:
        if SCHEMA_SQL.exists():
            con.execute(SCHEMA_SQL.read_text(encoding="utf-8"))
        _register_and_load(con, tables)
        _build_dimensions(con, period_start=period["start_date"], period_end=period["end_date"])
        _build_facts(con)
        orphan_report = _check_fact_date_orphans(con)
        export_dir = wh_dir / "exports"
        export_dir.mkdir(parents=True, exist_ok=True)
        _export_tables(con, export_dir)
        counts = {
            r[0]: int(r[1])
            for r in con.execute(
                """
                SELECT table_name, COUNT(*) AS n
                FROM (
                  SELECT 'dim_date' AS table_name FROM dim_date
                  UNION ALL SELECT 'dim_center' FROM dim_center
                  UNION ALL SELECT 'dim_service' FROM dim_service
                  UNION ALL SELECT 'dim_medication' FROM dim_medication
                  UNION ALL SELECT 'dim_resource' FROM dim_resource
                  UNION ALL SELECT 'fact_consultation' FROM fact_consultation
                  UNION ALL SELECT 'fact_appointment' FROM fact_appointment
                  UNION ALL SELECT 'fact_waiting_time' FROM fact_waiting_time
                  UNION ALL SELECT 'fact_prescription' FROM fact_prescription
                  UNION ALL SELECT 'fact_dispensing' FROM fact_dispensing
                  UNION ALL SELECT 'fact_inventory_movement' FROM fact_inventory_movement
                  UNION ALL SELECT 'fact_resource_capacity' FROM fact_resource_capacity
                ) t
                GROUP BY 1
                ORDER BY 1
                """
            ).fetchall()
        }
        # Fix counts query - the above is wrong for counting. Do properly:
        counts = {}
        for name in [
            "dim_date",
            "dim_time",
            "dim_center",
            "dim_service",
            "dim_medication",
            "dim_resource",
            "fact_consultation",
            "fact_appointment",
            "fact_waiting_time",
            "fact_prescription",
            "fact_dispensing",
            "fact_inventory_movement",
            "fact_resource_capacity",
        ]:
            counts[name] = int(con.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0])
        summary = {
            "database": str(db_path),
            "exports": str(export_dir),
            "table_counts": counts,
            "date_orphans": orphan_report,
            "period": period,
        }
        (wh_dir / "warehouse_summary.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8"
        )
        return summary
    finally:
        con.close()


def open_warehouse(cfg: LabConfig, read_only: bool = True) -> duckdb.DuckDBPyConnection:
    db_path = cfg.path("warehouse_dir") / "healthcare_lab.duckdb"
    return duckdb.connect(str(db_path), read_only=read_only)


def _load_parquet(data_dir: Path) -> dict[str, pd.DataFrame]:
    tables = {}
    for path in data_dir.glob("*.parquet"):
        tables[path.stem] = pd.read_parquet(path)
    return tables


def _register_and_load(con: duckdb.DuckDBPyConnection, tables: dict[str, pd.DataFrame]) -> None:
    for name, df in tables.items():
        con.register(f"src_{name}", df)


def _check_fact_date_orphans(con: duckdb.DuckDBPyConnection) -> dict[str, int]:
    report = {}
    for fact in [
        "fact_consultation",
        "fact_appointment",
        "fact_waiting_time",
        "fact_prescription",
        "fact_dispensing",
        "fact_inventory_movement",
        "fact_resource_capacity",
    ]:
        n = int(
            con.execute(
                f"""
                SELECT COUNT(*) FROM {fact} f
                LEFT JOIN dim_date d ON d.date_key = f.date_key
                WHERE d.date_key IS NULL
                """
            ).fetchone()[0]
        )
        report[fact] = n
    return report


def _build_dimensions(
    con: duckdb.DuckDBPyConnection, period_start: str, period_end: str
) -> None:
    con.execute(
        """
        CREATE OR REPLACE TABLE dim_center AS
        SELECT center_id, center_name, region, size_class, capacity_factor, open_hour, close_hour
        FROM src_centers
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TABLE dim_service AS
        SELECT service_id, service_name, is_clinical FROM src_services
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TABLE dim_medication AS
        SELECT medication_id, medication_name, unit, demand_profile, base_weekly_demand, unit_cost
        FROM src_medications
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TABLE dim_resource AS
        SELECT resource_id, center_id, service_id, resource_name, slot_minutes
        FROM src_resources
        """
    )
    # Cover configured experiment period AND every date appearing in facts.
    con.execute(
        f"""
        CREATE OR REPLACE TABLE dim_date AS
        WITH bounds AS (
          SELECT
            LEAST(
              DATE '{period_start}',
              COALESCE((SELECT MIN(CAST(capacity_date AS DATE)) FROM src_resource_capacity), DATE '{period_start}'),
              COALESCE((SELECT MIN(CAST(arrival_datetime AS DATE)) FROM src_consultations), DATE '{period_start}'),
              COALESCE((SELECT MIN(CAST(scheduled_datetime AS DATE)) FROM src_appointments), DATE '{period_start}'),
              COALESCE((SELECT MIN(CAST(prescription_datetime AS DATE)) FROM src_prescriptions), DATE '{period_start}'),
              COALESCE((SELECT MIN(CAST(dispensing_datetime AS DATE)) FROM src_dispensing), DATE '{period_start}'),
              COALESCE((SELECT MIN(CAST(movement_datetime AS DATE)) FROM src_inventory_movements), DATE '{period_start}'),
              COALESCE((SELECT MIN(CAST(queue_start_datetime AS DATE)) FROM src_waiting_events), DATE '{period_start}')
            ) AS dmin,
            GREATEST(
              DATE '{period_end}',
              COALESCE((SELECT MAX(CAST(capacity_date AS DATE)) FROM src_resource_capacity), DATE '{period_end}'),
              COALESCE((SELECT MAX(CAST(arrival_datetime AS DATE)) FROM src_consultations), DATE '{period_end}'),
              COALESCE((SELECT MAX(CAST(scheduled_datetime AS DATE)) FROM src_appointments), DATE '{period_end}'),
              COALESCE((SELECT MAX(CAST(prescription_datetime AS DATE)) FROM src_prescriptions), DATE '{period_end}'),
              COALESCE((SELECT MAX(CAST(dispensing_datetime AS DATE)) FROM src_dispensing), DATE '{period_end}'),
              COALESCE((SELECT MAX(CAST(movement_datetime AS DATE)) FROM src_inventory_movements), DATE '{period_end}'),
              COALESCE((SELECT MAX(CAST(queue_start_datetime AS DATE)) FROM src_waiting_events), DATE '{period_end}')
            ) AS dmax
        ),
        series AS (
          SELECT UNNEST(generate_series(dmin, dmax, INTERVAL 1 DAY)) AS ts FROM bounds
        )
        SELECT
          CAST(ts AS DATE) AS date_key,
          EXTRACT(year FROM ts)::INT AS year,
          EXTRACT(quarter FROM ts)::INT AS quarter,
          EXTRACT(month FROM ts)::INT AS month,
          EXTRACT(day FROM ts)::INT AS day,
          EXTRACT(week FROM ts)::INT AS week,
          EXTRACT(dow FROM ts)::INT AS day_of_week,
          CASE WHEN EXTRACT(dow FROM ts) IN (0, 6) THEN TRUE ELSE FALSE END AS is_weekend
        FROM series
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TABLE dim_time AS
        SELECT
          hour AS time_key,
          hour,
          CASE
            WHEN hour < 12 THEN 'morning'
            WHEN hour < 17 THEN 'afternoon'
            ELSE 'evening'
          END AS day_part
        FROM (SELECT UNNEST(range(0, 24)) AS hour)
        """
    )


def _build_facts(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(
        """
        CREATE OR REPLACE TABLE fact_consultation AS
        SELECT
          consultation_id,
          appointment_id,
          patient_id,
          center_id,
          service_id,
          resource_id,
          CAST(arrival_datetime AS DATE) AS date_key,
          EXTRACT(hour FROM arrival_datetime)::INT AS time_key,
          is_walk_in,
          duration_minutes,
          status,
          arrival_datetime,
          consult_start_datetime,
          consult_end_datetime
        FROM src_consultations
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TABLE fact_appointment AS
        SELECT
          appointment_id,
          patient_id,
          center_id,
          service_id,
          resource_id,
          CAST(scheduled_datetime AS DATE) AS date_key,
          EXTRACT(hour FROM scheduled_datetime)::INT AS time_key,
          duration_minutes,
          status,
          preferred_hour,
          request_datetime,
          scheduled_datetime
        FROM src_appointments
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TABLE fact_waiting_time AS
        SELECT
          waiting_id,
          consultation_id,
          patient_id,
          center_id,
          service_id,
          CAST(queue_start_datetime AS DATE) AS date_key,
          EXTRACT(hour FROM queue_start_datetime)::INT AS time_key,
          waiting_minutes,
          queue_start_datetime,
          service_start_datetime
        FROM src_waiting_events
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TABLE fact_prescription AS
        SELECT
          prescription_id,
          consultation_id,
          patient_id,
          center_id,
          medication_id,
          CAST(prescription_datetime AS DATE) AS date_key,
          qty_prescribed,
          unit
        FROM src_prescriptions
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TABLE fact_dispensing AS
        SELECT
          dispensing_id,
          prescription_id,
          consultation_id,
          center_id,
          medication_id,
          CAST(dispensing_datetime AS DATE) AS date_key,
          qty_requested,
          qty_dispensed,
          is_partial,
          is_stockout
        FROM src_dispensing
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TABLE fact_inventory_movement AS
        SELECT
          movement_id,
          medication_id,
          center_id,
          CAST(movement_datetime AS DATE) AS date_key,
          movement_type,
          quantity,
          quantity_ordered,
          quantity_lost,
          stock_after
        FROM src_inventory_movements
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TABLE fact_resource_capacity AS
        SELECT
          capacity_id,
          center_id,
          service_id,
          resource_id,
          CAST(capacity_date AS DATE) AS date_key,
          available_slots,
          slot_minutes
        FROM src_resource_capacity
        """
    )


def _export_tables(con: duckdb.DuckDBPyConnection, export_dir: Path) -> None:
    for name in [
        "dim_date",
        "dim_time",
        "dim_center",
        "dim_service",
        "dim_medication",
        "dim_resource",
        "fact_consultation",
        "fact_appointment",
        "fact_waiting_time",
        "fact_prescription",
        "fact_dispensing",
        "fact_inventory_movement",
        "fact_resource_capacity",
    ]:
        con.execute(
            f"COPY {name} TO '{(export_dir / (name + '.csv')).as_posix()}' (HEADER, DELIMITER ',')"
        )
        con.execute(
            f"COPY {name} TO '{(export_dir / (name + '.parquet')).as_posix()}' (FORMAT PARQUET)"
        )
