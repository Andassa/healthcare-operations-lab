"""Business and referential integrity checks for synthetic datasets."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from healthcare_lab.config import LabConfig


@dataclass
class CheckResult:
    name: str
    passed: bool
    n_anomalies: int
    details: str


def validate_dataset(
    tables: dict[str, pd.DataFrame],
    cfg: LabConfig | None = None,
    write: bool = True,
) -> dict[str, Any]:
    results: list[CheckResult] = []
    results.extend(_id_uniqueness(tables))
    results.extend(_referential(tables))
    results.extend(_non_negative(tables))
    results.extend(_chronology(tables))
    results.extend(_appointment_consultation(tables))
    results.extend(_overlap_checks(tables))
    results.extend(_pharmacy_coherence(tables))
    results.extend(_stock_conservation(tables))
    results.extend(_stock_non_negative(tables))

    n_fail = sum(1 for r in results if not r.passed)
    n_anom = sum(r.n_anomalies for r in results)
    critical_failed = [
        asdict(r)
        for r in results
        if (not r.passed)
        and r.name
        in {
            "dispensed_le_requested",
            "stock_conservation",
            "stock_non_negative",
            "consultation_chronology",
            "resource_consultation_overlap",
            "patient_consultation_overlap",
            "appointment_resource_overlap",
            "no_consult_for_cancelled_or_noshow",
        }
    ]
    report = {
        "n_checks": len(results),
        "n_passed": len(results) - n_fail,
        "n_failed": n_fail,
        "n_anomalies": n_anom,
        "critical_failed": critical_failed,
        "critical_ok": len(critical_failed) == 0,
        "checks": [asdict(r) for r in results],
    }

    if write and cfg is not None:
        out_csv = cfg.path("results_dir") / "tables" / "data_quality.csv"
        out_json = cfg.path("results_dir") / "metrics" / "validation.json"
        pd.DataFrame(report["checks"]).to_csv(out_csv, index=False)
        out_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def validate_fixtures(fixtures_dir: Path) -> dict[str, Any]:
    """Validate intentionally invalid fixtures; expect anomalies."""
    tables = {}
    for path in fixtures_dir.glob("invalid_*.csv"):
        key = path.stem.replace("invalid_", "")
        tables[key] = pd.read_csv(path)
    if not tables:
        return {"n_checks": 0, "n_anomalies": 0, "note": "no invalid fixtures found"}
    return validate_dataset(tables, cfg=None, write=False)


def _id_uniqueness(tables: dict[str, pd.DataFrame]) -> list[CheckResult]:
    mapping = {
        "centers": "center_id",
        "patients": "patient_id",
        "resources": "resource_id",
        "medications": "medication_id",
        "appointments": "appointment_id",
        "consultations": "consultation_id",
        "waiting_events": "waiting_id",
        "prescriptions": "prescription_id",
        "dispensing": "dispensing_id",
        "inventory_movements": "movement_id",
    }
    out = []
    for table, col in mapping.items():
        if table not in tables or col not in tables[table].columns:
            continue
        dup = int(tables[table][col].duplicated().sum())
        out.append(
            CheckResult(
                name=f"unique_{table}.{col}",
                passed=dup == 0,
                n_anomalies=dup,
                details=f"{dup} duplicate identifiers",
            )
        )
    return out


def _referential(tables: dict[str, pd.DataFrame]) -> list[CheckResult]:
    out = []
    if "consultations" in tables and "centers" in tables:
        bad = ~tables["consultations"]["center_id"].isin(tables["centers"]["center_id"])
        n = int(bad.sum())
        out.append(
            CheckResult("fk_consultations_center", n == 0, n, "orphan consultation centers")
        )
    if "appointments" in tables and "resources" in tables:
        bad = ~tables["appointments"]["resource_id"].isin(tables["resources"]["resource_id"])
        n = int(bad.sum())
        out.append(
            CheckResult("fk_appointments_resource", n == 0, n, "orphan appointment resources")
        )
    if "dispensing" in tables and "prescriptions" in tables:
        bad = ~tables["dispensing"]["prescription_id"].isin(
            tables["prescriptions"]["prescription_id"]
        )
        n = int(bad.sum())
        out.append(
            CheckResult("fk_dispensing_prescription", n == 0, n, "orphan dispensing rows")
        )
    return out


def _non_negative(tables: dict[str, pd.DataFrame]) -> list[CheckResult]:
    out = []
    checks = [
        ("waiting_events", "waiting_minutes"),
        ("consultations", "duration_minutes"),
        ("prescriptions", "qty_prescribed"),
        ("dispensing", "qty_dispensed"),
        ("dispensing", "qty_requested"),
    ]
    for table, col in checks:
        if table not in tables or col not in tables[table].columns:
            continue
        n = int((tables[table][col] < 0).sum())
        out.append(CheckResult(f"nonneg_{table}.{col}", n == 0, n, "negative values"))
    return out


def _chronology(tables: dict[str, pd.DataFrame]) -> list[CheckResult]:
    out = []
    if "consultations" in tables:
        c = tables["consultations"].copy()
        for col in [
            "arrival_datetime",
            "registration_datetime",
            "consult_start_datetime",
            "consult_end_datetime",
            "departure_datetime",
        ]:
            if col in c.columns:
                c[col] = pd.to_datetime(c[col])
        bad = (
            (c["registration_datetime"] < c["arrival_datetime"])
            | (c["consult_start_datetime"] < c["registration_datetime"])
            | (c["consult_end_datetime"] < c["consult_start_datetime"])
            | (c["departure_datetime"] < c["consult_end_datetime"])
        )
        n = int(bad.sum())
        out.append(CheckResult("consultation_chronology", n == 0, n, "timeline violations"))
    if "waiting_events" in tables:
        w = tables["waiting_events"].copy()
        w["queue_start_datetime"] = pd.to_datetime(w["queue_start_datetime"])
        w["service_start_datetime"] = pd.to_datetime(w["service_start_datetime"])
        n = int((w["service_start_datetime"] < w["queue_start_datetime"]).sum())
        out.append(CheckResult("waiting_chronology", n == 0, n, "waiting timeline violations"))
    return out


def _appointment_consultation(tables: dict[str, pd.DataFrame]) -> list[CheckResult]:
    out = []
    if "appointments" not in tables or "consultations" not in tables:
        return out
    a = tables["appointments"]
    c = tables["consultations"]
    honored = set(a.loc[a["status"] == "honored", "appointment_id"].astype(str))
    linked = set(c["appointment_id"].dropna().astype(str))
    # cancelled/no_show must never appear as consultations.
    status_lookup: dict[str, set[str]] = {}
    for _, row in a.iterrows():
        aid = str(row["appointment_id"])
        status_lookup.setdefault(aid, set()).add(str(row["status"]))
    bad = 0
    for aid in c["appointment_id"].dropna().astype(str):
        statuses = status_lookup.get(aid, set())
        if statuses & {"cancelled", "no_show"}:
            bad += 1
    out.append(
        CheckResult(
            "no_consult_for_cancelled_or_noshow",
            bad == 0,
            bad,
            "cancelled/no-show appointments linked to consultations",
        )
    )
    out.append(
        CheckResult(
            "honored_appointments_exist",
            len(honored) > 0,
            0 if len(honored) else 1,
            f"{len(honored)} honored appointments; {len(linked & honored)} linked",
        )
    )
    return out


def _overlap_checks(tables: dict[str, pd.DataFrame]) -> list[CheckResult]:
    out: list[CheckResult] = []
    if "appointments" in tables and {"scheduled_datetime", "duration_minutes", "resource_id"}.issubset(
        tables["appointments"].columns
    ):
        a = tables["appointments"].copy()
        a["scheduled_datetime"] = pd.to_datetime(a["scheduled_datetime"])
        a["end"] = a["scheduled_datetime"] + pd.to_timedelta(a["duration_minutes"], unit="m")
        n = _count_interval_overlaps(a, "resource_id", "scheduled_datetime", "end")
        out.append(
            CheckResult(
                "appointment_resource_overlap",
                n == 0,
                n,
                "overlapping appointments on the same resource",
            )
        )
    if "consultations" in tables and {
        "consult_start_datetime",
        "consult_end_datetime",
        "resource_id",
        "patient_id",
    }.issubset(tables["consultations"].columns):
        c = tables["consultations"].copy()
        c["consult_start_datetime"] = pd.to_datetime(c["consult_start_datetime"])
        c["consult_end_datetime"] = pd.to_datetime(c["consult_end_datetime"])
        n_res = _count_interval_overlaps(
            c, "resource_id", "consult_start_datetime", "consult_end_datetime"
        )
        n_pat = _count_interval_overlaps(
            c, "patient_id", "consult_start_datetime", "consult_end_datetime"
        )
        out.append(
            CheckResult(
                "resource_consultation_overlap",
                n_res == 0,
                n_res,
                "overlapping consultations on the same resource",
            )
        )
        out.append(
            CheckResult(
                "patient_consultation_overlap",
                n_pat == 0,
                n_pat,
                "overlapping consultations for the same patient",
            )
        )
    return out


def _count_interval_overlaps(
    df: pd.DataFrame, group_col: str, start_col: str, end_col: str
) -> int:
    anomalies = 0
    for _, g in df.groupby(group_col):
        g = g.sort_values(start_col)
        prev_end = None
        for _, row in g.iterrows():
            start = row[start_col]
            end = row[end_col]
            if prev_end is not None and start < prev_end:
                anomalies += 1
            prev_end = end if prev_end is None else max(prev_end, end)
    return anomalies


def _pharmacy_coherence(tables: dict[str, pd.DataFrame]) -> list[CheckResult]:
    out = []
    if "dispensing" not in tables:
        return out
    d = tables["dispensing"]
    n = int((d["qty_dispensed"] > d["qty_requested"]).sum())
    out.append(
        CheckResult(
            "dispensed_le_requested",
            n == 0,
            n,
            "dispensed quantity exceeds requested quantity",
        )
    )
    if {"stock_before", "qty_dispensed", "stock_after"}.issubset(d.columns):
        bad = (
            (d["qty_dispensed"] > d["stock_before"] + 1e-9)
            | ((d["stock_before"] - d["qty_dispensed"] - d["stock_after"]).abs() > 1e-6)
        )
        n2 = int(bad.sum())
        out.append(
            CheckResult(
                "dispensing_stock_feasibility",
                n2 == 0,
                n2,
                "dispensing exceeds stock_before or stock_after inconsistent",
            )
        )
    return out


def _stock_non_negative(tables: dict[str, pd.DataFrame]) -> list[CheckResult]:
    if "inventory_movements" not in tables or tables["inventory_movements"].empty:
        return []
    inv = tables["inventory_movements"]
    n = int((inv["stock_after"] < -1e-9).sum())
    return [
        CheckResult(
            "stock_non_negative",
            n == 0,
            n,
            "negative stock_after values",
        )
    ]


def _stock_conservation(tables: dict[str, pd.DataFrame]) -> list[CheckResult]:
    """Approximate conservation per medication/center ordered by time."""
    out = []
    if "inventory_movements" not in tables:
        return out
    inv = tables["inventory_movements"].copy()
    if inv.empty:
        return [CheckResult("stock_conservation", True, 0, "empty inventory")]
    inv["movement_datetime"] = pd.to_datetime(inv["movement_datetime"])
    inv = inv.sort_values(["medication_id", "center_id", "movement_datetime", "movement_id"])
    anomalies = 0
    for (_, _), g in inv.groupby(["medication_id", "center_id"]):
        # Reconstruct from first stock_after by reversing is hard; check monotonic relation:
        # stock_after should equal previous stock_after +/- quantity depending on type.
        prev = None
        for _, row in g.iterrows():
            qty = float(row["quantity"])
            after = float(row["stock_after"])
            mtype = row["movement_type"]
            if prev is None:
                prev = after
                continue
            if mtype == "receipt":
                expected = prev + qty
            elif mtype in {"dispensing", "loss"}:
                expected = prev - qty
            else:
                expected = after
            if abs(expected - after) > 1e-6:
                anomalies += 1
            prev = after
    out.append(
        CheckResult(
            "stock_conservation",
            anomalies == 0,
            anomalies,
            "stock_after inconsistent with movement quantities",
        )
    )
    return out
