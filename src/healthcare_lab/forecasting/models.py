"""Time-series forecasting for pharmaceutical consumption (dispensed quantities).

Weekly calendar convention
--------------------------
Weeks run Monday 00:00 through Sunday 23:59:59.
`week_start` is always the Monday of that week.

Note: pandas `W-MON` means a week *ending* on Monday. This module does **not**
use `W-MON` as a start-of-week label. Monday starts are computed explicitly via
`Timestamp - Timedelta(days=weekday)`.
"""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd
from statsmodels.tsa.holtwinters import ExponentialSmoothing, SimpleExpSmoothing

from healthcare_lab.config import LabConfig
from healthcare_lab.warehouse.build import open_warehouse

WEEK_DOC = (
    "Monday-start ISO-style calendar weeks (Mon–Sun). "
    "week_start = Monday 00:00. Zero dispensed weeks are kept as explicit zeros."
)


def monday_week_start(ts: pd.Timestamp | pd.Series) -> pd.Timestamp | pd.Series:
    """Return Monday 00:00 of the calendar week containing ts."""
    if isinstance(ts, pd.Series):
        t = pd.to_datetime(ts)
        return (t - pd.to_timedelta(t.dt.weekday.astype(int), unit="D")).dt.normalize()
    t = pd.Timestamp(ts)
    return (t - pd.to_timedelta(int(t.weekday()), unit="D")).normalize()


def run_forecasting(cfg: LabConfig) -> dict[str, Any]:
    fc = cfg.section("forecasting")
    period = cfg.section("period")
    con = open_warehouse(cfg)
    try:
        disp = con.execute(
            """
            SELECT medication_id, center_id, date_key, qty_dispensed, qty_requested, is_stockout
            FROM fact_dispensing
            """
        ).df()
        meds = con.execute(
            "SELECT medication_id, demand_profile, unit FROM dim_medication"
        ).df()
    finally:
        con.close()

    start = pd.Timestamp(period["start_date"])
    end = pd.Timestamp(period["end_date"])
    week_index = _full_week_index(start, end)
    series = _build_weekly_series(disp, week_index)
    if series.empty:
        result = {"error": "no dispensing series", "metrics": [], "week_convention": WEEK_DOC}
        _write_forecast_outputs(cfg, result, pd.DataFrame(), pd.DataFrame())
        return result

    selected = _stratified_series_keys(
        series,
        meds,
        n_target=30 if cfg.profile == "quick" else 80,
        seed=cfg.seed,
    )

    metrics_rows: list[dict[str, Any]] = []
    forecast_rows: list[dict[str, Any]] = []

    for med, center in selected:
        g = series[(series["medication_id"] == med) & (series["center_id"] == center)].sort_values(
            "week_start"
        )
        y = g["qty_dispensed"].astype(float).to_numpy()
        weeks = pd.to_datetime(g["week_start"]).to_numpy()
        if len(y) < 8:
            continue
        # Regularity invariant
        gaps = np.diff(weeks).astype("timedelta64[D]").astype(int)
        if len(gaps) and not np.all(gaps == 7):
            raise ValueError(f"Non-weekly spacing for {med}/{center}: {gaps}")

        train_end, val_end = _temporal_split(
            len(y), fc["train_ratio"], fc["validation_ratio"], fc["test_ratio"]
        )
        y_trainval = y[:val_end]
        y_test = y[val_end:]
        if len(y_test) == 0:
            continue
        horizon = len(y_test)
        models = {
            "naive": lambda s, h: _forecast_naive(s, h),
            "moving_average": lambda s, h: _forecast_ma(s, h, int(fc["moving_average_window"])),
            "ses": lambda s, h: _forecast_ses(s, h, float(fc["ses_alpha"])),
            "holt": lambda s, h: _forecast_holt(s, h, float(fc["holt_alpha"]), float(fc["holt_beta"])),
        }
        profile_s = str(meds.loc[meds["medication_id"] == med, "demand_profile"].iloc[0])
        n_stockout_weeks = int(g["had_stockout"].astype(bool).sum())
        for name, fn in models.items():
            try:
                # Fit only on train+val history; forecast exactly the test horizon.
                pred = np.maximum(fn(y_trainval, horizon), 0.0)
                m = _metrics(y_test, pred)
                metrics_rows.append(
                    {
                        "medication_id": med,
                        "center_id": center,
                        "demand_profile": profile_s,
                        "model": name,
                        **m,
                        "n_trainval": int(len(y_trainval)),
                        "n_test": int(len(y_test)),
                        "n_zero_weeks": int((y == 0).sum()),
                        "n_stockout_weeks": n_stockout_weeks,
                    }
                )
                for i, (actual, p) in enumerate(zip(y_test, pred, strict=True)):
                    forecast_rows.append(
                        {
                            "medication_id": med,
                            "center_id": center,
                            "week_start": str(pd.Timestamp(weeks[val_end + i]).date()),
                            "actual": float(actual),
                            "forecast": float(p),
                            "model": name,
                            "demand_profile": profile_s,
                            "is_zero_week": bool(actual == 0.0),
                            "had_stockout": bool(g.iloc[val_end + i]["had_stockout"]),
                        }
                    )
            except Exception as exc:  # noqa: BLE001
                metrics_rows.append(
                    {
                        "medication_id": med,
                        "center_id": center,
                        "demand_profile": profile_s,
                        "model": name,
                        "mae": np.nan,
                        "rmse": np.nan,
                        "bias": np.nan,
                        "wape": np.nan,
                        "error": str(exc),
                    }
                )

        future_h = int(fc["horizon_weeks"])
        best_name = "naive"
        best_mae = np.inf
        for name, fn in models.items():
            try:
                val_h = max(1, val_end - train_end)
                pred_val = fn(y[:train_end], val_h)
                actual_val = y[train_end:val_end][: len(pred_val)]
                mae = float(np.mean(np.abs(actual_val - pred_val[: len(actual_val)])))
                if mae < best_mae:
                    best_mae = mae
                    best_name = name
            except Exception:  # noqa: BLE001
                continue
        future = np.maximum(models[best_name](y, future_h), 0.0)
        last_monday = pd.Timestamp(weeks[-1])
        avg_demand = float(np.mean(y[-8:])) if len(y) else 0.0
        residual_std = float(np.std(y[-12:], ddof=1)) if len(y) >= 3 else 0.0
        lead = int(fc["lead_time_weeks"])
        z = float(fc["safety_stock_z"])
        safety = z * residual_std * np.sqrt(lead)
        reorder_point = avg_demand * lead + safety
        for i, p in enumerate(future):
            future_week = last_monday + pd.to_timedelta(7 * (i + 1), unit="D")
            forecast_rows.append(
                {
                    "medication_id": med,
                    "center_id": center,
                    "week_start": str(future_week.date()),
                    "actual": np.nan,
                    "forecast": float(p),
                    "model": f"{best_name}_future",
                    "demand_profile": profile_s,
                    "reorder_point": float(reorder_point),
                    "safety_stock": float(safety),
                    "is_future": True,
                }
            )

    metrics_df = pd.DataFrame(metrics_rows)
    forecast_df = pd.DataFrame(forecast_rows)
    series_keys = (
        metrics_df[["medication_id", "center_id", "demand_profile"]].drop_duplicates()
        if len(metrics_df)
        else pd.DataFrame(columns=["medication_id", "center_id", "demand_profile"])
    )
    distribution = _series_distribution_table(series_keys)
    by_profile = []
    if len(metrics_df) and "mae" in metrics_df.columns:
        for (profile, model), g in metrics_df.dropna(subset=["mae"]).groupby(
            ["demand_profile", "model"]
        ):
            by_profile.append(
                {
                    "demand_profile": profile,
                    "model": model,
                    "mae_mean": float(g["mae"].mean()),
                    "rmse_mean": float(g["rmse"].mean()),
                    "bias_mean": float(g["bias"].mean()),
                    "wape_mean_of_series": float(g["wape"].mean(skipna=True)),
                    "wape_global": _global_wape(g),
                    "n": int(len(g)),
                }
            )

    summary = {
        "n_series_evaluated": int(len(series_keys)),
        "models": sorted(metrics_df["model"].dropna().unique().tolist()) if len(metrics_df) else [],
        "aggregate_by_model": _aggregate_metrics(metrics_df),
        "aggregate_by_profile_model": by_profile,
        "series_distribution_by_center_profile": distribution,
        "week_convention": WEEK_DOC,
        "selection": (
            "deterministic round-robin stratified sampling by demand_profile then center "
            "(each eligible center represented when sample size permits)"
        ),
        "metric_definitions": {
            "mae_mean": "unweighted mean of per-series MAE",
            "rmse_mean": "unweighted mean of per-series RMSE",
            "wape_mean_of_series": "unweighted mean of per-series WAPE",
            "wape_global": "sum(|error|) / sum(|actual|) pooled over all evaluated test weeks",
        },
        "stockout_bias_note": (
            "Dispensed quantity underestimates unconstrained demand when stockouts occur; "
            "zero weeks are explicit zeros on the complete Monday-start calendar, not missing rows. "
            "n_stockout_weeks counts calendar weeks with at least one stockout event."
        ),
    }
    result = {"summary": summary, "metrics": metrics_rows}
    _write_forecast_outputs(cfg, result, metrics_df, forecast_df, distribution)
    return result


def _full_week_index(start: pd.Timestamp, end: pd.Timestamp) -> pd.DatetimeIndex:
    first = monday_week_start(pd.Timestamp(start))
    last = monday_week_start(pd.Timestamp(end))
    return pd.date_range(first, last, freq="7D")


def _build_weekly_series(
    disp: pd.DataFrame, week_index: pd.DatetimeIndex
) -> pd.DataFrame:
    """Build complete Monday-start weekly panels for every medication-center pair.

    Distinctions:
    - qty_dispensed == 0 with observed activity absent: true zero week (kept).
    - had_stockout: at least one partial/stockout dispensing event in the week.
    - Missing calendar weeks are filled with zeros (observable non-dispensing), not dropped.
    """
    if disp.empty or len(week_index) == 0:
        return pd.DataFrame(
            columns=[
                "medication_id",
                "center_id",
                "week_start",
                "qty_dispensed",
                "qty_requested",
                "n_stockout_events",
                "had_stockout",
            ]
        )
    d = disp.copy()
    d["date_key"] = pd.to_datetime(d["date_key"])
    d["week_start"] = monday_week_start(d["date_key"])
    agg = (
        d.groupby(["medication_id", "center_id", "week_start"], as_index=False)
        .agg(
            qty_dispensed=("qty_dispensed", "sum"),
            qty_requested=("qty_requested", "sum"),
            n_stockout_events=("is_stockout", "sum"),
        )
        .sort_values(["medication_id", "center_id", "week_start"])
    )
    frames = []
    for (med, center), g in agg.groupby(["medication_id", "center_id"]):
        g = g.set_index("week_start").reindex(week_index)
        g["medication_id"] = med
        g["center_id"] = center
        g["qty_dispensed"] = g["qty_dispensed"].fillna(0.0)
        g["qty_requested"] = g["qty_requested"].fillna(0.0)
        g["n_stockout_events"] = g["n_stockout_events"].fillna(0).astype(int)
        g["had_stockout"] = g["n_stockout_events"] > 0
        g = g.reset_index().rename(columns={"index": "week_start"})
        if "week_start" not in g.columns:
            g = g.rename(columns={g.columns[0]: "week_start"})
        frames.append(g)
    out = pd.concat(frames, ignore_index=True)
    out["week_start"] = pd.to_datetime(out["week_start"])
    return out[
        [
            "medication_id",
            "center_id",
            "week_start",
            "qty_dispensed",
            "qty_requested",
            "n_stockout_events",
            "had_stockout",
        ]
    ]


def _stratified_series_keys(
    series: pd.DataFrame,
    meds: pd.DataFrame,
    n_target: int,
    seed: int,
) -> list[tuple[str, str]]:
    """Deterministic stratified sample by demand_profile with round-robin across centers.

    Within each profile, series are drawn by alternating centers so that no single
    center monopolises the quota when enough series exist.
    """
    keys = series[["medication_id", "center_id"]].drop_duplicates()
    keys = keys.merge(meds[["medication_id", "demand_profile"]], on="medication_id", how="left")
    rng = np.random.default_rng(seed)
    profiles = sorted(keys["demand_profile"].dropna().unique().tolist())
    if not profiles:
        pairs = [tuple(r) for r in keys[["medication_id", "center_id"]].to_numpy()]
        return pairs[:n_target]

    centers_all = sorted(keys["center_id"].unique().tolist())
    # Queues keyed by (profile, center) so round-robin alternates both strata.
    strata: list[tuple[str, str]] = [
        (profile, center) for profile in profiles for center in centers_all
    ]
    queues: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for profile, center in strata:
        rows = keys[
            (keys["demand_profile"] == profile) & (keys["center_id"] == center)
        ][["medication_id", "center_id"]].to_numpy()
        order = rng.permutation(len(rows))
        queues[(profile, center)] = [tuple(rows[i]) for i in order]

    selected: list[tuple[str, str]] = []
    selected_set: set[tuple[str, str]] = set()
    while len(selected) < n_target and any(queues[s] for s in strata):
        progress = False
        for stratum in strata:
            if len(selected) >= n_target:
                break
            if not queues[stratum]:
                continue
            pair = queues[stratum].pop(0)
            if pair not in selected_set:
                selected.append(pair)
                selected_set.add(pair)
                progress = True
        if not progress:
            break
    return selected[:n_target]


def _round_robin_take(
    queues: dict[str, list[tuple[str, str]]],
    centers: list[str],
    n: int,
) -> list[tuple[str, str]]:
    """Pop one series from each center in turn until ``n`` pairs are taken."""
    out: list[tuple[str, str]] = []
    while len(out) < n and any(queues[c] for c in centers):
        progress = False
        for c in centers:
            if len(out) >= n:
                break
            if queues[c]:
                out.append(queues[c].pop(0))
                progress = True
        if not progress:
            break
    return out


def _series_distribution_table(series_keys: pd.DataFrame) -> list[dict[str, Any]]:
    if series_keys.empty:
        return []
    counts = (
        series_keys.groupby(["center_id", "demand_profile"], as_index=False)
        .size()
        .rename(columns={"size": "n_series"})
        .sort_values(["center_id", "demand_profile"])
    )
    return counts.to_dict(orient="records")


def _write_forecast_outputs(
    cfg: LabConfig,
    result: dict[str, Any],
    metrics_df: pd.DataFrame,
    forecast_df: pd.DataFrame,
    distribution: list[dict[str, Any]] | None = None,
) -> None:
    tables = cfg.path("results_dir") / "tables"
    metrics = cfg.path("results_dir") / "metrics"
    tables.mkdir(parents=True, exist_ok=True)
    metrics.mkdir(parents=True, exist_ok=True)
    if len(metrics_df):
        metrics_df.to_csv(tables / "forecasting_metrics.csv", index=False)
        if "demand_profile" in metrics_df.columns:
            rows = []
            for (profile, model), g in metrics_df.dropna(subset=["mae"]).groupby(
                ["demand_profile", "model"]
            ):
                rows.append(
                    {
                        "demand_profile": profile,
                        "model": model,
                        "mae_mean": float(g["mae"].mean()),
                        "rmse_mean": float(g["rmse"].mean()),
                        "bias_mean": float(g["bias"].mean()),
                        "wape_mean_of_series": float(g["wape"].mean(skipna=True)),
                        "wape_global": _global_wape(g),
                        "n": int(len(g)),
                    }
                )
            pd.DataFrame(rows).to_csv(tables / "forecasting_metrics_by_profile.csv", index=False)
    if distribution is not None:
        pd.DataFrame(distribution).to_csv(
            tables / "forecasting_series_distribution.csv", index=False
        )
    if len(forecast_df):
        forecast_df.to_csv(tables / "forecasting_details.csv", index=False)
    (metrics / "forecasting.json").write_text(
        json.dumps(result, indent=2, default=str), encoding="utf-8"
    )


def _temporal_split(
    n: int, train_ratio: float, val_ratio: float, test_ratio: float
) -> tuple[int, int]:
    total = train_ratio + val_ratio + test_ratio
    tr, va = train_ratio / total, val_ratio / total
    train_end = max(1, int(n * tr))
    val_end = max(train_end + 1, int(n * (tr + va)))
    val_end = min(val_end, n - 1) if n > 2 else n
    return train_end, val_end


def _forecast_naive(y: np.ndarray, horizon: int) -> np.ndarray:
    last = float(y[-1]) if len(y) else 0.0
    return np.repeat(last, horizon)


def _forecast_ma(y: np.ndarray, horizon: int, window: int) -> np.ndarray:
    w = min(window, len(y))
    mean = float(np.mean(y[-w:])) if w else 0.0
    return np.repeat(mean, horizon)


def _forecast_ses(y: np.ndarray, horizon: int, alpha: float) -> np.ndarray:
    if len(y) < 2:
        return _forecast_naive(y, horizon)
    model = SimpleExpSmoothing(y, initialization_method="estimated")
    fit = model.fit(smoothing_level=alpha, optimized=False)
    return np.asarray(fit.forecast(horizon), dtype=float)


def _forecast_holt(y: np.ndarray, horizon: int, alpha: float, beta: float) -> np.ndarray:
    if len(y) < 3:
        return _forecast_ses(y, horizon, alpha)
    model = ExponentialSmoothing(y, trend="add", seasonal=None, initialization_method="estimated")
    fit = model.fit(smoothing_level=alpha, smoothing_trend=beta, optimized=False)
    return np.asarray(fit.forecast(horizon), dtype=float)


def _metrics(actual: np.ndarray, pred: np.ndarray) -> dict[str, float]:
    actual = np.asarray(actual, dtype=float)
    pred = np.asarray(pred, dtype=float)
    err = pred - actual
    abs_err = np.abs(err)
    abs_act = np.abs(actual)
    mae = float(np.mean(abs_err))
    rmse = float(np.sqrt(np.mean(err**2)))
    bias = float(np.mean(err))
    denom = float(np.sum(abs_act))
    wape = float(np.sum(abs_err) / denom) if denom > 0 else float("nan")
    return {
        "mae": mae,
        "rmse": rmse,
        "bias": bias,
        "wape": wape,
        "sum_abs_error": float(np.sum(abs_err)),
        "sum_abs_actual": float(np.sum(abs_act)),
    }


def _global_wape(g: pd.DataFrame) -> float:
    if "sum_abs_error" not in g.columns or "sum_abs_actual" not in g.columns:
        return float("nan")
    denom = float(g["sum_abs_actual"].sum())
    if denom <= 0:
        return float("nan")
    return float(g["sum_abs_error"].sum() / denom)


def _aggregate_metrics(metrics_df: pd.DataFrame) -> list[dict[str, Any]]:
    if metrics_df.empty or "mae" not in metrics_df.columns:
        return []
    rows = []
    for model, g in metrics_df.dropna(subset=["mae"]).groupby("model"):
        rows.append(
            {
                "model": model,
                "mae_mean": float(g["mae"].mean()),
                "rmse_mean": float(g["rmse"].mean()),
                "bias_mean": float(g["bias"].mean()),
                "wape_mean_of_series": float(g["wape"].mean(skipna=True)),
                "wape_global": _global_wape(g),
                "n": int(len(g)),
            }
        )
    return rows


def naive_forecast(series: list[float], horizon: int) -> list[float]:
    return _forecast_naive(np.asarray(series, dtype=float), horizon).tolist()


def moving_average_forecast(series: list[float], horizon: int, window: int) -> list[float]:
    return _forecast_ma(np.asarray(series, dtype=float), horizon, window).tolist()


def assert_weekly_spacing(week_starts: list[str] | pd.Series) -> bool:
    weeks = pd.to_datetime(pd.Series(week_starts)).sort_values()
    if len(weeks) < 2:
        return True
    gaps = weeks.diff().dropna().dt.days
    return bool((gaps == 7).all())
