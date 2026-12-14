"""Rule-based organisational recommendations (non-clinical)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pandas as pd

from healthcare_lab.config import LabConfig


def generate_recommendations(cfg: LabConfig) -> dict[str, Any]:
    thr = cfg.section("recommendations")
    results = cfg.path("results_dir")
    recs: list[dict[str, Any]] = []
    now = datetime.now(UTC).strftime("%Y-%m-%d")

    kpi_path = results / "tables" / "healthcare_kpis.csv"
    if kpi_path.exists():
        kpis = pd.read_csv(kpi_path).set_index("indicator")["value"]
        mean_wait = _to_float(kpis.get("waiting_mean_minutes"))
        p95 = _to_float(kpis.get("waiting_p95_minutes"))
        if mean_wait is not None and mean_wait > float(thr["waiting_mean_threshold_minutes"]):
            recs.append(
                _rec(
                    rule="waiting_mean_exceeded",
                    observed=mean_wait,
                    threshold=float(thr["waiting_mean_threshold_minutes"]),
                    scope="network",
                    justification="Mean waiting time exceeds configured organisational threshold.",
                    action="Review reception staffing and peak-hour appointment load.",
                    date=now,
                )
            )
        if p95 is not None and p95 > float(thr["waiting_p95_threshold_minutes"]):
            recs.append(
                _rec(
                    rule="waiting_p95_exceeded",
                    observed=p95,
                    threshold=float(thr["waiting_p95_threshold_minutes"]),
                    scope="network",
                    justification="P95 waiting time indicates a heavy tail of delays.",
                    action="Examine peak-hour capacity and triage of walk-in demand.",
                    date=now,
                )
            )

    disp_path = results / "warehouse" / "exports" / "fact_dispensing.csv"
    if disp_path.exists():
        disp = pd.read_csv(disp_path)
        if len(disp):
            rate = float(disp["is_stockout"].mean())
            if rate > 0.05:
                recs.append(
                    _rec(
                        rule="synthetic_stockout_risk",
                        observed=rate,
                        threshold=0.05,
                        scope="pharmacy",
                        justification="Share of dispensing lines with stockout flag exceeds 5%.",
                        action="Review reorder points for medications with recurrent partial fills.",
                        date=now,
                    )
                )

    appt_path = results / "warehouse" / "exports" / "fact_appointment.csv"
    if appt_path.exists():
        appt = pd.read_csv(appt_path)
        if len(appt):
            share = appt.groupby("time_key").size() / len(appt)
            max_share = float(share.max()) if len(share) else 0.0
            peak_hour = int(share.idxmax()) if len(share) else -1
            if max_share > float(thr["appointment_concentration_threshold"]):
                recs.append(
                    _rec(
                        rule="appointment_concentration",
                        observed=max_share,
                        threshold=float(thr["appointment_concentration_threshold"]),
                        scope=f"hour={peak_hour}",
                        justification="Appointment demand is highly concentrated on a single hour.",
                        action="Consider redistributing slots across adjacent hours.",
                        date=now,
                    )
                )

    dq_path = results / "tables" / "data_quality.csv"
    if dq_path.exists():
        dq = pd.read_csv(dq_path)
        failed = dq[dq["passed"] == False]  # noqa: E712
        if len(failed):
            recs.append(
                _rec(
                    rule="data_quality_anomaly",
                    observed=int(failed["n_anomalies"].sum()),
                    threshold=0,
                    scope="data_quality",
                    justification="One or more validation checks reported anomalies.",
                    action="Inspect failed checks before interpreting KPIs.",
                    date=now,
                )
            )

    out = pd.DataFrame(recs)
    out_path = results / "tables" / "recommendations.csv"
    if len(out):
        out.to_csv(out_path, index=False)
    else:
        pd.DataFrame(
            columns=[
                "rule",
                "observed_value",
                "threshold",
                "scope",
                "justification",
                "proposed_action",
                "date",
            ]
        ).to_csv(out_path, index=False)

    payload = {"n_recommendations": len(recs), "recommendations": recs}
    (results / "metrics" / "recommendations.json").write_text(
        json.dumps(payload, indent=2), encoding="utf-8"
    )
    return payload


def _to_float(v: Any) -> float | None:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _rec(
    rule: str,
    observed: float,
    threshold: float,
    scope: str,
    justification: str,
    action: str,
    date: str,
) -> dict[str, Any]:
    return {
        "rule": rule,
        "observed_value": observed,
        "threshold": threshold,
        "scope": scope,
        "justification": justification,
        "proposed_action": action,
        "date": date,
    }
