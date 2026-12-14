"""Generate coherent synthetic dispensary-network data."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from healthcare_lab.config import LabConfig

SERVICES = [
    ("ACC", "Accueil", False),
    ("MG", "Médecine générale", True),
    ("SPE", "Consultation spécialisée", True),
    ("INF", "Soins infirmiers", True),
    ("PHAR", "Pharmacie", False),
    ("LAB", "Laboratoire", True),
]

DEMAND_PROFILES = ["stable", "growing", "seasonal", "intermittent", "irregular"]
APPT_STATUSES = ["scheduled", "honored", "cancelled", "no_show"]


@dataclass
class DatasetBundle:
    tables: dict[str, pd.DataFrame]
    summary: dict[str, Any]
    output_dir: Path


def _daterange(start: date, end: date) -> list[date]:
    days = (end - start).days + 1
    return [start + timedelta(days=i) for i in range(days)]


def _hour_weights() -> np.ndarray:
    # Higher morning/afternoon clinic traffic; low early/late.
    weights = np.array(
        [0.2, 0.5, 1.2, 1.5, 1.3, 0.9, 1.4, 1.1, 0.6] + [0.05] * 15, dtype=float
    )
    return weights / weights.sum()


def generate_dataset(cfg: LabConfig, write: bool = True) -> DatasetBundle:
    rng = np.random.default_rng(cfg.seed)
    vol = cfg.section("volumes")
    gen = cfg.section("generation")
    period = cfg.section("period")
    start = date.fromisoformat(period["start_date"])
    end = date.fromisoformat(period["end_date"])
    days = _daterange(start, end)
    n_centers = int(vol["n_centers"])
    n_patients = int(vol["n_patients"])
    n_meds = int(vol["n_medications"])
    n_res_per = int(vol["n_resources_per_center"])
    target_consult = int(vol["target_consultations"])
    target_appt = int(vol["target_appointments"])
    target_rx = int(vol["target_prescription_lines"])

    centers = _make_centers(n_centers)
    services = pd.DataFrame(
        [{"service_id": s[0], "service_name": s[1], "is_clinical": s[2]} for s in SERVICES]
    )
    patients = _make_patients(rng, n_patients, centers)
    resources = _make_resources(n_centers, n_res_per, centers)
    medications = _make_medications(rng, n_meds)
    appointments = _make_appointments(
        rng, centers, resources, patients, days, target_appt, gen
    )
    consultations, waiting = _make_consultations_and_waiting(
        rng, centers, resources, patients, appointments, days, target_consult, gen
    )
    prescriptions, dispensing, inventory = _make_pharmacy(
        rng, medications, centers, consultations, days, target_rx, gen
    )
    capacity = _make_capacity(centers, resources, days)
    theoretical_demand = inventory.attrs.pop("theoretical_demand", pd.DataFrame())
    inventory.attrs.clear()

    tables = {
        "centers": centers,
        "services": services,
        "patients": patients,
        "resources": resources,
        "medications": medications,
        "appointments": appointments,
        "consultations": consultations,
        "waiting_events": waiting,
        "prescriptions": prescriptions,
        "dispensing": dispensing,
        "inventory_movements": inventory,
        "resource_capacity": capacity,
        "theoretical_demand": theoretical_demand,
    }

    summary = {
        "profile": cfg.profile,
        "seed": cfg.seed,
        "period": {"start": str(start), "end": str(end), "n_days": len(days)},
        "volumes": {name: int(len(df)) for name, df in tables.items()},
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }

    out = cfg.path("data_dir")
    if write:
        out.mkdir(parents=True, exist_ok=True)
        for name, df in tables.items():
            df.to_parquet(out / f"{name}.parquet", index=False)
            df.to_csv(out / f"{name}.csv", index=False)
        (out / "dataset_summary.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8"
        )
    return DatasetBundle(tables=tables, summary=summary, output_dir=out)


def _make_centers(n: int) -> pd.DataFrame:
    sizes = ["small", "medium", "large"]
    rows = []
    for i in range(1, n + 1):
        size = sizes[(i - 1) % 3]
        capacity_factor = {"small": 0.7, "medium": 1.0, "large": 1.4}[size]
        rows.append(
            {
                "center_id": f"CTR{i:02d}",
                "center_name": f"Dispensary Center {i:02d}",
                "region": f"Region-{(i - 1) % 3 + 1}",
                "size_class": size,
                "capacity_factor": capacity_factor,
                "open_hour": 8,
                "close_hour": 17,
            }
        )
    return pd.DataFrame(rows)


def _make_patients(rng: np.random.Generator, n: int, centers: pd.DataFrame) -> pd.DataFrame:
    center_ids = centers["center_id"].to_numpy()
    cats = np.array(["A", "B", "C"])
    return pd.DataFrame(
        {
            "patient_id": [f"PAT{i:06d}" for i in range(1, n + 1)],
            "home_center_id": rng.choice(center_ids, size=n),
            "admin_category": rng.choice(cats, size=n, p=[0.5, 0.35, 0.15]),
            "synthetic_age_band": rng.choice(
                ["0-17", "18-39", "40-64", "65+"], size=n, p=[0.2, 0.35, 0.3, 0.15]
            ),
        }
    )


def _make_resources(n_centers: int, n_per: int, centers: pd.DataFrame) -> pd.DataFrame:
    clinical = [s for s in SERVICES if s[2]]
    rows = []
    rid = 1
    for _, c in centers.iterrows():
        for j in range(n_per):
            svc = clinical[j % len(clinical)]
            rows.append(
                {
                    "resource_id": f"RES{rid:04d}",
                    "center_id": c["center_id"],
                    "service_id": svc[0],
                    "resource_name": f"Practitioner {rid:04d}",
                    "slot_minutes": 20,
                }
            )
            rid += 1
    return pd.DataFrame(rows)


def _make_medications(rng: np.random.Generator, n: int) -> pd.DataFrame:
    rows = []
    for i in range(1, n + 1):
        profile = DEMAND_PROFILES[(i - 1) % len(DEMAND_PROFILES)]
        rows.append(
            {
                "medication_id": f"MED{i:03d}",
                "medication_name": f"Synthetic Drug {i:03d}",
                "unit": "pack",
                "demand_profile": profile,
                "base_weekly_demand": float(rng.uniform(20, 200)),
                "unit_cost": float(rng.uniform(0.5, 25.0)),
            }
        )
    return pd.DataFrame(rows)


def _make_appointments(
    rng: np.random.Generator,
    centers: pd.DataFrame,
    resources: pd.DataFrame,
    patients: pd.DataFrame,
    days: list[date],
    target: int,
    gen: dict[str, Any],
) -> pd.DataFrame:
    """Allocate unique opening-hour slots per resource; no double-booking."""
    clinical_resources = resources[resources["service_id"].isin(["MG", "SPE", "INF", "LAB"])]
    weekday_days = [d for d in days if d.weekday() < 5] or list(days)
    cancel_rate = float(gen["appointment_cancel_rate"])
    honor_rate = float(gen["appointment_honor_rate"])
    no_show_rate = max(0.0, 1.0 - cancel_rate - honor_rate)

    # Explicit availability: fixed-length slots within opening hours per resource-day.
    slot_pool: list[tuple[Any, ...]] = []
    for _, res in clinical_resources.iterrows():
        ctr = centers.loc[centers["center_id"] == res["center_id"]].iloc[0]
        open_h, close_h = int(ctr["open_hour"]), int(ctr["close_hour"])
        slot_min = int(res["slot_minutes"])
        for day in weekday_days:
            t = datetime(day.year, day.month, day.day, open_h, 0)
            end = datetime(day.year, day.month, day.day, close_h, 0)
            while t + timedelta(minutes=slot_min) <= end:
                slot_pool.append((res["resource_id"], res["center_id"], res["service_id"], t, slot_min))
                t += timedelta(minutes=slot_min)
    rng.shuffle(slot_pool)
    n = min(target, len(slot_pool))
    patient_ids = patients["patient_id"].to_numpy()
    # Avoid same patient double-booked at overlapping times
    patient_busy: dict[str, list[tuple[datetime, datetime]]] = {}

    rows = []
    used = 0
    for resource_id, center_id, service_id, scheduled, slot_min in slot_pool:
        if used >= n:
            break
        end = scheduled + timedelta(minutes=slot_min)
        # pick a patient free at this interval
        chosen = None
        for _ in range(20):
            pid = str(patient_ids[int(rng.integers(0, len(patient_ids)))])
            overlaps = any(not (end <= a or scheduled >= b) for a, b in patient_busy.get(pid, []))
            if not overlaps:
                chosen = pid
                break
        if chosen is None:
            continue
        patient_busy.setdefault(chosen, []).append((scheduled, end))
        status = rng.choice(
            ["honored", "cancelled", "no_show"],
            p=[honor_rate, cancel_rate, no_show_rate],
        )
        request = scheduled - timedelta(days=int(rng.integers(1, 21)))
        used += 1
        rows.append(
            {
                "appointment_id": f"APT{used:06d}",
                "patient_id": chosen,
                "center_id": center_id,
                "service_id": service_id,
                "resource_id": resource_id,
                "request_datetime": request,
                "scheduled_datetime": scheduled,
                "duration_minutes": slot_min,
                "status": status,
                "preferred_hour": scheduled.hour,
            }
        )
    return pd.DataFrame(rows)


def _make_consultations_and_waiting(
    rng: np.random.Generator,
    centers: pd.DataFrame,
    resources: pd.DataFrame,
    patients: pd.DataFrame,
    appointments: pd.DataFrame,
    days: list[date],
    target: int,
    gen: dict[str, Any],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build consultations with resource/patient non-overlap calendars.

    Honored appointments become consultations occupying their resource slot
    (scheduled start, duration capped to the booked slot unless mild overrun
    that still does not collide with the next booked block).

    Walk-ins (`is_walk_in=True`) are placed only into free resource intervals
    within opening hours. They are not counted as appointment-linked visits.
    """
    honored = appointments[appointments["status"] == "honored"].copy()
    walk_in_share = float(gen["walk_in_share"])
    n_from_appt = min(len(honored), int(target * (1 - walk_in_share)))
    n_walk_in = max(0, target - n_from_appt)

    consult_rows: list[dict[str, Any]] = []
    wait_rows: list[dict[str, Any]] = []
    cid = 1
    resource_busy: dict[str, list[tuple[datetime, datetime]]] = {}
    patient_busy: dict[str, list[tuple[datetime, datetime]]] = {}

    def _occupy(rid: str, pid: str, start: datetime, end: datetime) -> bool:
        if any(not (end <= a or start >= b) for a, b in resource_busy.get(rid, [])):
            return False
        if any(not (end <= a or start >= b) for a, b in patient_busy.get(pid, [])):
            return False
        resource_busy.setdefault(rid, []).append((start, end))
        patient_busy.setdefault(pid, []).append((start, end))
        return True

    selected = (
        honored.sample(n=n_from_appt, random_state=int(rng.integers(0, 1_000_000)))
        if n_from_appt
        else honored.iloc[0:0]
    )
    selected = selected.sort_values("scheduled_datetime")

    for _, apt in selected.iterrows():
        scheduled = pd.Timestamp(apt["scheduled_datetime"]).to_pydatetime()
        duration = int(apt["duration_minutes"])
        # Mild stochastic wait before slot, consultation starts at/after scheduled time
        arrival = scheduled - timedelta(minutes=int(rng.integers(5, 35)))
        reg_end = arrival + timedelta(minutes=int(rng.integers(2, 8)))
        consult_start = max(reg_end, scheduled)
        consult_end = consult_start + timedelta(minutes=duration)
        if not _occupy(str(apt["resource_id"]), str(apt["patient_id"]), consult_start, consult_end):
            # Skip if impossible without overlap (should be rare with unique slots)
            continue
        departure = consult_end + timedelta(minutes=int(rng.integers(0, 5)))
        wait_minutes = max(0.0, (consult_start - reg_end).total_seconds() / 60.0)
        consult_id = f"CON{cid:06d}"
        consult_rows.append(
            {
                "consultation_id": consult_id,
                "appointment_id": apt["appointment_id"],
                "patient_id": apt["patient_id"],
                "center_id": apt["center_id"],
                "service_id": apt["service_id"],
                "resource_id": apt["resource_id"],
                "is_walk_in": False,
                "arrival_datetime": arrival,
                "registration_datetime": reg_end,
                "consult_start_datetime": consult_start,
                "consult_end_datetime": consult_end,
                "departure_datetime": departure,
                "duration_minutes": duration,
                "status": "completed",
            }
        )
        wait_rows.append(
            {
                "waiting_id": f"WAIT{cid:06d}",
                "consultation_id": consult_id,
                "patient_id": apt["patient_id"],
                "center_id": apt["center_id"],
                "service_id": apt["service_id"],
                "queue_start_datetime": reg_end,
                "service_start_datetime": consult_start,
                "waiting_minutes": wait_minutes,
            }
        )
        cid += 1

    clinical_resources = resources[resources["service_id"].isin(["MG", "SPE", "INF", "LAB"])]
    weekday_days = [d for d in days if d.weekday() < 5] or list(days)
    hour_w = _hour_weights()[:9]
    hour_w = hour_w / hour_w.sum()
    patient_ids = patients["patient_id"].to_numpy()

    attempts = 0
    placed = 0
    while placed < n_walk_in and attempts < n_walk_in * 30:
        attempts += 1
        res = clinical_resources.sample(1, random_state=int(rng.integers(0, 1_000_000))).iloc[0]
        ctr = centers.loc[centers["center_id"] == res["center_id"]].iloc[0]
        day = weekday_days[int(rng.integers(0, len(weekday_days)))]
        hour = int(rng.choice(np.arange(int(ctr["open_hour"]), int(ctr["close_hour"])), p=_normalize_hours(ctr)))
        minute = int(rng.integers(0, 60))
        arrival = datetime(day.year, day.month, day.day, hour, minute)
        if arrival.hour >= int(ctr["close_hour"]):
            continue
        reg_end = arrival + timedelta(minutes=int(rng.integers(2, 10)))
        duration = int(max(8, min(int(res["slot_minutes"]), rng.normal(18, 6))))
        # Find next free resource start at/after reg_end
        consult_start = reg_end
        consult_end = consult_start + timedelta(minutes=duration)
        close_dt = datetime(day.year, day.month, day.day, int(ctr["close_hour"]), 0)
        if consult_end > close_dt + timedelta(hours=1):
            continue
        pid = str(patient_ids[int(rng.integers(0, len(patient_ids)))])
        # Shift forward until free or give up
        ok = False
        for _ in range(12):
            if consult_end > close_dt + timedelta(hours=1):
                break
            if _occupy(str(res["resource_id"]), pid, consult_start, consult_end):
                ok = True
                break
            consult_start += timedelta(minutes=int(res["slot_minutes"]))
            consult_end = consult_start + timedelta(minutes=duration)
        if not ok:
            continue
        departure = consult_end + timedelta(minutes=int(rng.integers(0, 5)))
        consult_id = f"CON{cid:06d}"
        consult_rows.append(
            {
                "consultation_id": consult_id,
                "appointment_id": None,
                "patient_id": pid,
                "center_id": res["center_id"],
                "service_id": res["service_id"],
                "resource_id": res["resource_id"],
                "is_walk_in": True,
                "arrival_datetime": arrival,
                "registration_datetime": reg_end,
                "consult_start_datetime": consult_start,
                "consult_end_datetime": consult_end,
                "departure_datetime": departure,
                "duration_minutes": duration,
                "status": "completed",
            }
        )
        wait_rows.append(
            {
                "waiting_id": f"WAIT{cid:06d}",
                "consultation_id": consult_id,
                "patient_id": pid,
                "center_id": res["center_id"],
                "service_id": res["service_id"],
                "queue_start_datetime": reg_end,
                "service_start_datetime": consult_start,
                "waiting_minutes": max(0.0, (consult_start - reg_end).total_seconds() / 60.0),
            }
        )
        cid += 1
        placed += 1

    return pd.DataFrame(consult_rows), pd.DataFrame(wait_rows)


def _normalize_hours(ctr: pd.Series) -> np.ndarray:
    open_h, close_h = int(ctr["open_hour"]), int(ctr["close_hour"])
    hours = np.arange(open_h, close_h)
    w = _hour_weights()[hours]
    return w / w.sum()


def _weekly_demand(
    profile: str, week_idx: int, base: float, rng: np.random.Generator
) -> float:
    if profile == "stable":
        val = base * rng.normal(1.0, 0.08)
    elif profile == "growing":
        val = base * (1 + 0.004 * week_idx) * rng.normal(1.0, 0.1)
    elif profile == "seasonal":
        val = base * (1 + 0.35 * np.sin(2 * np.pi * week_idx / 52)) * rng.normal(1.0, 0.1)
    elif profile == "intermittent":
        val = 0.0 if rng.random() < 0.55 else base * rng.uniform(0.5, 1.8)
    else:  # irregular
        val = base * rng.lognormal(mean=0.0, sigma=0.55)
    return float(max(0.0, val))


def _monday_week_start_ts(ts: pd.Timestamp) -> pd.Timestamp:
    t = pd.Timestamp(ts)
    return (t - pd.to_timedelta(int(t.weekday()), unit="D")).normalize()


def _stamp(base: datetime, seq: int) -> datetime:
    """Ensure strictly increasing timestamps for inventory ledger ordering."""
    return base + timedelta(microseconds=seq)


def _make_pharmacy(
    rng: np.random.Generator,
    medications: pd.DataFrame,
    centers: pd.DataFrame,
    consultations: pd.DataFrame,
    days: list[date],
    target_rx: int,
    gen: dict[str, Any],
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Generate profile-linked pharmacy demand with feasible chronological stocks.

    Quantities are integer pack units (`unit` = pack/unit). Latent weekly demand
    drives both replenishment and the probability/intensity of prescriptions.
    Observed requested qty may be truncated by available stock at dispense time.
    """
    stockout_share = float(gen["stockout_medication_share"])
    stockout_meds = set(
        medications.sample(
            n=max(1, int(len(medications) * stockout_share)),
            random_state=int(rng.integers(0, 1_000_000)),
        )["medication_id"]
    )

    first_monday = _monday_week_start_ts(pd.Timestamp(days[0]))
    last_monday = _monday_week_start_ts(pd.Timestamp(days[-1]))
    week_starts = pd.date_range(first_monday, last_monday, freq="7D")

    theoretical: dict[tuple[str, str, pd.Timestamp], float] = {}
    for _, med in medications.iterrows():
        for _, ctr in centers.iterrows():
            base = float(med["base_weekly_demand"]) / max(1, len(centers))
            for wi, ws in enumerate(week_starts):
                theoretical[(med["medication_id"], ctr["center_id"], ws)] = _weekly_demand(
                    med["demand_profile"], wi, base, rng
                )

    consults = consultations.copy()
    if len(consults):
        consults["consult_end_datetime"] = pd.to_datetime(consults["consult_end_datetime"])
        consults["week_start"] = consults["consult_end_datetime"].map(_monday_week_start_ts)
        consults = consults.sort_values("consult_end_datetime")

    rx_rows: list[dict[str, Any]] = []
    disp_rows: list[dict[str, Any]] = []
    inv_rows: list[dict[str, Any]] = []
    rx_id = 1
    disp_id = 1
    inv_id = 1

    stock: dict[tuple[str, str], float] = {}
    opening_stock: dict[tuple[str, str], float] = {}
    for _, med in medications.iterrows():
        for _, ctr in centers.iterrows():
            key = (med["medication_id"], ctr["center_id"])
            opening = float(max(1, round(med["base_weekly_demand"] * rng.uniform(1.2, 2.5))))
            stock[key] = opening
            opening_stock[key] = opening

    med_by_id = medications.set_index("medication_id")

    for wi, ws in enumerate(week_starts):
        # 1) Receipts at week start (before weekday dispensings)
        for _, med in medications.iterrows():
            for _, ctr in centers.iterrows():
                key = (med["medication_id"], ctr["center_id"])
                demand = theoretical[key[0], key[1], ws]
                ordered = float(max(0, round(demand * 1.15 - stock[key] * 0.15)))
                if ordered <= 0:
                    continue
                # Chronically under-order stockout SKUs so demand can exceed supply
                if med["medication_id"] in stockout_meds:
                    ordered = float(max(0, round(demand * 0.35 - stock[key] * 0.5)))
                received = ordered
                if med["medication_id"] in stockout_meds and wi % 3 == 1:
                    received = 0.0
                stock[key] += received

                inv_rows.append(
                    {
                        "movement_id": f"INV{inv_id:07d}",
                        "medication_id": med["medication_id"],
                        "center_id": ctr["center_id"],
                        "movement_datetime": _stamp(pd.Timestamp(ws).to_pydatetime(), inv_id),
                        "movement_type": "receipt",
                        "quantity": float(received),
                        "quantity_ordered": float(ordered),
                        "quantity_lost": 0.0,
                        "stock_after": float(stock[key]),
                    }
                )
                inv_id += 1
                if med["medication_id"] in stockout_meds and wi % 3 == 0 and stock[key] > 5:
                    drain = float(min(stock[key] - 1, round(stock[key] * 0.6)))
                    if drain > 0:
                        stock[key] -= drain
                        inv_rows.append(
                            {
                                "movement_id": f"INV{inv_id:07d}",
                                "medication_id": med["medication_id"],
                                "center_id": ctr["center_id"],
                                "movement_datetime": _stamp(
                                    pd.Timestamp(ws).to_pydatetime() + timedelta(hours=1), inv_id
                                ),
                                "movement_type": "loss",
                                "quantity": drain,
                                "quantity_ordered": 0.0,
                                "quantity_lost": drain,
                                "stock_after": float(stock[key]),
                            }
                        )
                        inv_id += 1

        # 2) Profile-weighted prescriptions; apply stock in chronological dispense order
        week_consults = (
            consults[consults["week_start"] == ws] if len(consults) else consults
        )
        pending: list[dict[str, Any]] = []
        for _, con in week_consults.iterrows():
            if len(rx_rows) + len(pending) >= target_rx:
                break
            weights = []
            ids = []
            for mid in medications["medication_id"]:
                ids.append(mid)
                weights.append(max(1e-6, theoretical[(mid, con["center_id"], ws)]))
            w = np.asarray(weights, dtype=float)
            w = w / w.sum()
            n_lines = int(rng.integers(1, 4))
            chosen = rng.choice(ids, size=min(n_lines, len(ids)), replace=False, p=w)
            end_dt = pd.Timestamp(con["consult_end_datetime"]).to_pydatetime()
            for mid in chosen:
                if len(rx_rows) + len(pending) >= target_rx:
                    break
                latent = theoretical[(mid, con["center_id"], ws)]
                mean_pack = max(1.0, latent / max(5.0, len(week_consults) / max(1, len(centers))))
                qty_prescribed = float(max(1, int(rng.poisson(mean_pack) + rng.integers(0, 3))))
                unit = str(med_by_id.loc[mid, "unit"])
                disp_dt = end_dt + timedelta(minutes=int(rng.integers(5, 40)))
                pending.append(
                    {
                        "consultation_id": con["consultation_id"],
                        "patient_id": con["patient_id"],
                        "center_id": con["center_id"],
                        "medication_id": mid,
                        "end_dt": end_dt,
                        "disp_dt": disp_dt,
                        "qty_prescribed": qty_prescribed,
                        "qty_requested": qty_prescribed,
                        "latent": float(latent),
                        "unit": unit,
                    }
                )
        pending.sort(key=lambda e: (e["disp_dt"], e["medication_id"], e["consultation_id"]))
        for ev in pending:
            if len(rx_rows) >= target_rx:
                break
            key = (ev["medication_id"], ev["center_id"])
            available = stock[key]
            qty_dispensed = float(min(ev["qty_requested"], available))
            stock[key] = available - qty_dispensed
            stockout_flag = qty_dispensed < ev["qty_requested"]
            prescription_id = f"RX{rx_id:07d}"
            disp_dt = _stamp(ev["disp_dt"], inv_id)
            rx_rows.append(
                {
                    "prescription_id": prescription_id,
                    "consultation_id": ev["consultation_id"],
                    "patient_id": ev["patient_id"],
                    "center_id": ev["center_id"],
                    "medication_id": ev["medication_id"],
                    "prescription_datetime": ev["end_dt"],
                    "qty_prescribed": ev["qty_prescribed"],
                    "unit": ev["unit"],
                    "latent_weekly_demand": ev["latent"],
                }
            )
            disp_rows.append(
                {
                    "dispensing_id": f"DSP{disp_id:07d}",
                    "prescription_id": prescription_id,
                    "consultation_id": ev["consultation_id"],
                    "center_id": ev["center_id"],
                    "medication_id": ev["medication_id"],
                    "dispensing_datetime": disp_dt,
                    "qty_requested": float(ev["qty_requested"]),
                    "qty_dispensed": float(qty_dispensed),
                    "stock_before": float(available),
                    "stock_after": float(stock[key]),
                    "is_partial": bool(stockout_flag and qty_dispensed > 0),
                    "is_stockout": bool(stockout_flag),
                    "unit": ev["unit"],
                }
            )
            inv_rows.append(
                {
                    "movement_id": f"INV{inv_id:07d}",
                    "medication_id": ev["medication_id"],
                    "center_id": ev["center_id"],
                    "movement_datetime": disp_dt,
                    "movement_type": "dispensing",
                    "quantity": float(qty_dispensed),
                    "quantity_ordered": 0.0,
                    "quantity_lost": 0.0,
                    "stock_after": float(stock[key]),
                }
            )
            rx_id += 1
            disp_id += 1
            inv_id += 1

        # 3) End-of-week losses (Sunday evening), after weekday dispensings
        for _, med in medications.iterrows():
            for _, ctr in centers.iterrows():
                key = (med["medication_id"], ctr["center_id"])
                lost = float(rng.binomial(1, 0.02) * rng.integers(1, 5))
                if lost > 0 and stock[key] >= lost:
                    stock[key] -= lost
                    inv_rows.append(
                        {
                            "movement_id": f"INV{inv_id:07d}",
                            "medication_id": med["medication_id"],
                            "center_id": ctr["center_id"],
                            "movement_datetime": _stamp(
                                (pd.Timestamp(ws) + pd.to_timedelta(164, unit="h")).to_pydatetime(),
                                inv_id,
                            ),
                            "movement_type": "loss",
                            "quantity": float(lost),
                            "quantity_ordered": 0.0,
                            "quantity_lost": float(lost),
                            "stock_after": float(stock[key]),
                        }
                    )
                    inv_id += 1

    theo_rows = [
        {
            "medication_id": k[0],
            "center_id": k[1],
            "week_start": k[2],
            "theoretical_demand": v,
        }
        for k, v in theoretical.items()
    ]
    prescriptions = pd.DataFrame(rx_rows)
    dispensing = pd.DataFrame(disp_rows)
    inventory = pd.DataFrame(inv_rows)
    # Feasibility already enforced chronologically; verify conservation without rewriting qty.
    _assert_inventory_conservation(inventory, opening_stock)
    inventory.attrs["theoretical_demand"] = pd.DataFrame(theo_rows)
    inventory.attrs["opening_stock"] = opening_stock
    return prescriptions, dispensing, inventory


def _assert_inventory_conservation(
    inventory: pd.DataFrame, opening_stock: dict[tuple[str, str], float]
) -> None:
    if inventory.empty:
        return
    inv = inventory.copy()
    inv["movement_datetime"] = pd.to_datetime(inv["movement_datetime"])
    inv = inv.sort_values(["medication_id", "center_id", "movement_datetime", "movement_id"])
    for (med, ctr), g in inv.groupby(["medication_id", "center_id"]):
        level = float(opening_stock.get((med, ctr), 0.0))
        for _, row in g.iterrows():
            qty = float(row["quantity"])
            if row["movement_type"] == "receipt":
                level += qty
            else:
                level -= qty
            if level < -1e-6:
                raise ValueError(f"Negative stock for {med}/{ctr} at {row['movement_id']}")
            if abs(level - float(row["stock_after"])) > 1e-6:
                raise ValueError(
                    f"stock_after mismatch {med}/{ctr} {row['movement_id']}: "
                    f"ledger={level} recorded={row['stock_after']}"
                )


def _make_capacity(
    centers: pd.DataFrame, resources: pd.DataFrame, days: list[date]
) -> pd.DataFrame:
    rows = []
    for d in days:
        if d.weekday() >= 5:
            continue
        for _, res in resources.iterrows():
            ctr = centers.loc[centers["center_id"] == res["center_id"]].iloc[0]
            slots = int(9 * 60 / int(res["slot_minutes"]) * float(ctr["capacity_factor"]))
            rows.append(
                {
                    "capacity_id": f"CAP{len(rows)+1:07d}",
                    "center_id": res["center_id"],
                    "service_id": res["service_id"],
                    "resource_id": res["resource_id"],
                    "capacity_date": d,
                    "available_slots": slots,
                    "slot_minutes": int(res["slot_minutes"]),
                }
            )
    return pd.DataFrame(rows)
