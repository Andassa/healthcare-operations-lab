"""Healthcare organisational KPI calculations."""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd

from healthcare_lab.config import LabConfig
from healthcare_lab.warehouse.build import open_warehouse


def compute_kpis(cfg: LabConfig) -> dict[str, Any]:
    con = open_warehouse(cfg)
    try:
        consultations = con.execute("SELECT * FROM fact_consultation").df()
        appointments = con.execute("SELECT * FROM fact_appointment").df()
        waiting = con.execute("SELECT * FROM fact_waiting_time").df()
        dispensing = con.execute("SELECT * FROM fact_dispensing").df()
        capacity = con.execute("SELECT * FROM fact_resource_capacity").df()
        prescriptions = con.execute("SELECT * FROM fact_prescription").df()
    finally:
        con.close()

    kpis = []
    n_consult = int(len(consultations[consultations["status"] == "completed"]))
    kpis.append(_kpi("n_consultations", n_consult, "count", "Completed consultations"))

    n_waiting = int(len(waiting))
    kpis.append(_kpi("n_waiting_passages", n_waiting, "count", "Waiting passages"))

    n_appt = int(len(appointments))
    n_cancel = int((appointments["status"] == "cancelled").sum())
    n_noshow = int((appointments["status"] == "no_show").sum())
    cancel_rate = n_cancel / n_appt if n_appt else np.nan
    noshow_rate = n_noshow / n_appt if n_appt else np.nan
    kpis.append(_kpi("n_appointments", n_appt, "count", "Appointments"))
    kpis.append(
        _kpi(
            "cancellation_rate",
            cancel_rate,
            "ratio",
            "cancelled / appointments",
            numerator=n_cancel,
            denominator=n_appt,
        )
    )
    kpis.append(
        _kpi(
            "no_show_rate",
            noshow_rate,
            "ratio",
            "no_show / appointments",
            numerator=n_noshow,
            denominator=n_appt,
        )
    )

    wait = waiting["waiting_minutes"].astype(float)
    kpis.append(_kpi("waiting_mean_minutes", float(wait.mean()) if len(wait) else np.nan, "minutes", "Mean wait"))
    kpis.append(
        _kpi("waiting_median_minutes", float(wait.median()) if len(wait) else np.nan, "minutes", "Median wait")
    )
    kpis.append(
        _kpi(
            "waiting_p95_minutes",
            float(np.percentile(wait, 95)) if len(wait) else np.nan,
            "minutes",
            "P95 wait",
        )
    )
    dur = consultations["duration_minutes"].astype(float)
    kpis.append(
        _kpi("consultation_mean_duration", float(dur.mean()) if len(dur) else np.nan, "minutes", "Mean duration")
    )

    # Hourly attendance
    hourly = (
        consultations.groupby("time_key", as_index=False)
        .size()
        .rename(columns={"size": "n_consultations", "time_key": "hour"})
    )
    daily = consultations.groupby("date_key", as_index=False).size().rename(columns={"size": "n"})
    consultations = consultations.copy()
    consultations["month"] = pd.to_datetime(consultations["date_key"]).dt.to_period("M").astype(str)
    monthly = consultations.groupby("month", as_index=False).size().rename(columns={"size": "n"})

    # Slot utilisation: honored+scheduled appointments / available slots (same center/date/resource approx)
    used = appointments[appointments["status"].isin(["honored", "scheduled", "no_show"])]
    used_count = len(used)
    available_slots = int(capacity["available_slots"].sum()) if len(capacity) else 0
    slot_util = used_count / available_slots if available_slots else np.nan
    kpis.append(
        _kpi(
            "slot_utilisation_rate",
            slot_util,
            "ratio",
            "appointments occupying slots / available slots",
            numerator=used_count,
            denominator=available_slots,
        )
    )

    # Resource utilisation: consultation minutes / available capacity minutes
    consult_minutes = float(consultations["duration_minutes"].sum())
    capacity_minutes = float((capacity["available_slots"] * capacity["slot_minutes"]).sum())
    resource_util = consult_minutes / capacity_minutes if capacity_minutes else np.nan
    kpis.append(
        _kpi(
            "resource_utilisation_rate",
            resource_util,
            "ratio",
            "consultation minutes / capacity minutes",
            numerator=consult_minutes,
            denominator=capacity_minutes,
        )
    )

    qty_prescribed = float(prescriptions["qty_prescribed"].sum()) if len(prescriptions) else 0.0
    qty_dispensed = float(dispensing["qty_dispensed"].sum()) if len(dispensing) else 0.0
    qty_requested = float(dispensing["qty_requested"].sum()) if len(dispensing) else 0.0
    sat = qty_dispensed / qty_requested if qty_requested else np.nan
    n_stockout = int(dispensing["is_stockout"].sum()) if len(dispensing) else 0
    stockout_freq = n_stockout / len(dispensing) if len(dispensing) else np.nan
    kpis.append(_kpi("qty_prescribed_total", qty_prescribed, "units", "Total prescribed"))
    kpis.append(_kpi("qty_dispensed_total", qty_dispensed, "units", "Total dispensed"))
    kpis.append(
        _kpi(
            "pharmacy_demand_satisfaction_rate",
            sat,
            "ratio",
            "dispensed / requested",
            numerator=qty_dispensed,
            denominator=qty_requested,
        )
    )
    kpis.append(
        _kpi(
            "stockout_frequency",
            stockout_freq,
            "ratio",
            "stockout dispensing lines / dispensing lines",
            numerator=n_stockout,
            denominator=len(dispensing),
        )
    )

    # Weighted waiting by center
    if len(waiting):
        w_center = waiting.groupby("center_id").agg(
            n=("waiting_minutes", "size"), mean=("waiting_minutes", "mean")
        )
        weighted = float(np.average(w_center["mean"], weights=w_center["n"]))
    else:
        weighted = np.nan
    kpis.append(
        _kpi(
            "waiting_mean_weighted_by_center",
            weighted,
            "minutes",
            "Center-weighted mean waiting time",
        )
    )

    out = {
        "kpis": kpis,
        "hourly_attendance": hourly.to_dict(orient="records"),
        "daily_attendance": daily.to_dict(orient="records"),
        "monthly_attendance": monthly.to_dict(orient="records"),
    }

    tables_dir = cfg.path("results_dir") / "tables"
    metrics_dir = cfg.path("results_dir") / "metrics"
    pd.DataFrame(kpis).to_csv(tables_dir / "healthcare_kpis.csv", index=False)
    hourly.to_csv(tables_dir / "hourly_attendance.csv", index=False)
    (metrics_dir / "kpis.json").write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
    return out


def _kpi(
    name: str,
    value: Any,
    unit: str,
    definition: str,
    numerator: Any = None,
    denominator: Any = None,
) -> dict[str, Any]:
    return {
        "indicator": name,
        "value": value,
        "unit": unit,
        "definition": definition,
        "numerator": numerator,
        "denominator": denominator,
    }


def mean_waiting_python(waiting_minutes: pd.Series) -> float:
    """Independent Python implementation used in scientific tests."""
    s = pd.to_numeric(waiting_minutes, errors="coerce").dropna()
    return float(s.mean()) if len(s) else float("nan")
