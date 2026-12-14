"""Multidimensional OLAP analysis with DuckDB and independent Pandas checks."""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd

from healthcare_lab.config import ROOT, LabConfig
from healthcare_lab.warehouse.build import open_warehouse

OLAP_SQL = ROOT / "sql" / "olap" / "operations.sql"
REFERENCE_MATRIX = {
    "X": {"A": 120, "B": 80, "C": 160},
    "Y": {"A": 45, "B": 90, "C": 60},
    "Z": {"A": 20, "B": 30, "C": 15},
}
AGGREGATION_LEVEL_BY_GID = {
    0: "medication×center×period",
    1: "medication×center",
    2: "medication×period",
    3: "medication",
    4: "center×period",
    5: "center",
    6: "period",
    7: "grand_total",
}


def run_olap(cfg: LabConfig) -> dict[str, Any]:
    tables = cfg.path("results_dir") / "tables"
    tables.mkdir(parents=True, exist_ok=True)
    metrics_dir = cfg.path("results_dir") / "metrics"
    metrics_dir.mkdir(parents=True, exist_ok=True)

    ref = build_reference_fixture()
    ref_checks = verify_reference_matrix(ref)

    con = open_warehouse(cfg, read_only=False)
    try:
        if OLAP_SQL.exists():
            con.execute(OLAP_SQL.read_text(encoding="utf-8"))

        ref_sql_checks = _verify_reference_fixture_sql(con, ref)

        cube_sql = con.execute(
            """
            SELECT *
            FROM olap_pharma_cube
            ORDER BY grouping_id, medication_id NULLS LAST, center_id NULLS LAST, period_ym NULLS LAST
            """
        ).df()

        slice_df = con.execute(
            """
            SELECT medication_id, center_id, period_ym,
                   qty_prescribed, qty_requested, qty_dispensed,
                   grouping_id, aggregation_level
            FROM olap_pharma_cube
            WHERE period_ym = (SELECT MAX(period_ym) FROM cube_pharma_base)
              AND grouping_id = 0
            """
        ).df()

        dice_df = con.execute(
            """
            SELECT medication_id, center_id, period_ym,
                   qty_dispensed, grouping_id, aggregation_level
            FROM olap_pharma_cube
            WHERE grouping_id = 0
              AND center_id IN (SELECT center_id FROM dim_center ORDER BY center_id LIMIT 3)
              AND period_ym IN (
                SELECT DISTINCT period_ym FROM cube_pharma_base ORDER BY period_ym LIMIT 3
              )
            ORDER BY period_ym, center_id, medication_id
            """
        ).df()

        rollup_df = con.execute(
            """
            SELECT *
            FROM olap_activity_rollup
            ORDER BY year NULLS LAST, quarter NULLS LAST, month NULLS LAST
            """
        ).df()

        drilldown_df = con.execute(
            """
            SELECT * FROM olap_drilldown_time
            ORDER BY year, quarter NULLS LAST, month NULLS LAST, day NULLS LAST
            """
        ).df()

        grouping_sets = con.execute(
            """
            SELECT center_id, service_id, SUM(n_consultations) AS n_consultations,
                   GROUPING(center_id) AS g_center,
                   GROUPING(service_id) AS g_service,
                   GROUPING_ID(center_id, service_id) AS grouping_id
            FROM cube_activity_base
            GROUP BY GROUPING SETS ((center_id, service_id), (center_id), ())
            ORDER BY center_id NULLS LAST, service_id NULLS LAST
            """
        ).df()

        waiting_weighted = con.execute(
            """
            SELECT center_id, service_id, year, quarter, month,
                   grouping_id, total_waiting_minutes, n_waiting,
                   waiting_mean_weighted
            FROM cube_waiting_weighted
            ORDER BY grouping_id, center_id NULLS LAST, service_id NULLS LAST
            """
        ).df()

        fact_detail = con.execute(
            """
            SELECT
              d.medication_id,
              d.center_id,
              strftime(CAST(d.date_key AS DATE), '%Y-%m') AS period_ym,
              d.qty_dispensed
            FROM fact_dispensing d
            """
        ).df()

        activity = con.execute(
            """
            SELECT center_id, service_id, time_key AS hour, COUNT(*) AS n
            FROM fact_consultation
            GROUP BY 1, 2, 3
            """
        ).df()

        med_center = con.execute(
            """
            SELECT medication_id, center_id, SUM(qty_dispensed) AS qty_dispensed
            FROM fact_dispensing
            GROUP BY 1, 2
            """
        ).df()
    finally:
        con.close()

    waiting_comparison = _compare_weighted_waiting_levels(waiting_weighted)
    pandas_verification = _verify_cube_from_fact_rows(fact_detail, cube_sql)

    pivot = (
        med_center.pivot_table(
            index="medication_id", columns="center_id", values="qty_dispensed", aggfunc="sum"
        )
        if len(med_center)
        else pd.DataFrame()
    )

    heatmap = (
        activity.pivot_table(index="service_id", columns="hour", values="n", aggfunc="sum")
        if len(activity)
        else pd.DataFrame()
    )

    med_center.to_csv(tables / "medication_center_matrix.csv", index=False)
    cube_sql.to_csv(tables / "olap_cube_grouping.csv", index=False)
    slice_df.to_csv(tables / "olap_slice.csv", index=False)
    dice_df.to_csv(tables / "olap_dice.csv", index=False)
    rollup_df.to_csv(tables / "olap_aggregations.csv", index=False)
    rollup_df.to_csv(tables / "olap_rollup.csv", index=False)
    drilldown_df.to_csv(tables / "olap_drilldown.csv", index=False)
    waiting_weighted.to_csv(tables / "olap_waiting_weighted.csv", index=False)
    if len(pivot):
        pivot.to_csv(tables / "medication_center_pivot.csv")
    if len(heatmap):
        heatmap.to_csv(tables / "service_hour_heatmap.csv")
    ref.to_csv(tables / "olap_reference_fixture.csv", index=False)

    result = {
        "reference_checks": ref_checks,
        "reference_sql_checks": ref_sql_checks,
        "pandas_verification": pandas_verification,
        "waiting_weighted_comparison": waiting_comparison,
        "sql_pandas_max_abs_diff_med_totals": pandas_verification.get("max_abs_diff_medication_totals"),
        "n_cube_rows": int(len(cube_sql)),
        "n_slice_rows": int(len(slice_df)),
        "n_dice_rows": int(len(dice_df)),
        "n_rollup_rows": int(len(rollup_df)),
        "n_drilldown_rows": int(len(drilldown_df)),
        "n_grouping_sets_rows": int(len(grouping_sets)),
        "operations_executed": [
            "slice",
            "dice",
            "rollup",
            "drilldown_year_quarter_month_day",
            "pivot",
            "GROUP BY CUBE (medication_id, center_id, period)",
            "GROUPING",
            "GROUPING_ID",
            "ROLLUP",
            "GROUPING SETS",
            "weighted_waiting_mean",
        ],
    }
    (metrics_dir / "olap.json").write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    return result


def build_reference_fixture() -> pd.DataFrame:
    rows = []
    for period in ("2024-01", "2024-02", "2024-03"):
        for product, centers in REFERENCE_MATRIX.items():
            for center, qty in centers.items():
                scale = {"2024-01": 1.0, "2024-02": 1.1, "2024-03": 0.9}[period]
                rows.append(
                    {
                        "period": period,
                        "product": product,
                        "center": center,
                        "qty": qty * scale,
                    }
                )
    return pd.DataFrame(rows)


def verify_reference_matrix(df: pd.DataFrame) -> dict[str, Any]:
    jan = df[df["period"] == "2024-01"]
    mat = jan.pivot_table(index="product", columns="center", values="qty", aggfunc="sum")
    checks: dict[str, Any] = {
        "total_X": float(mat.loc["X"].sum()),
        "total_Y": float(mat.loc["Y"].sum()),
        "total_Z": float(mat.loc["Z"].sum()),
        "total_A": float(mat["A"].sum()),
        "total_B": float(mat["B"].sum()),
        "total_C": float(mat["C"].sum()),
        "grand_total": float(jan["qty"].sum()),
    }
    expected_cells = {
        ("X", "A"): 120.0,
        ("X", "B"): 80.0,
        ("X", "C"): 160.0,
        ("Y", "A"): 45.0,
        ("Y", "B"): 90.0,
        ("Y", "C"): 60.0,
        ("Z", "A"): 20.0,
        ("Z", "B"): 30.0,
        ("Z", "C"): 15.0,
    }
    cell_checks = {}
    for key in expected_cells:
        cell_checks[f"{key[0]}_{key[1]}"] = float(mat.loc[key[0], key[1]])
    checks["january_cells"] = cell_checks
    checks["cells_match"] = all(abs(cell_checks[k] - expected_cells[tuple(k.split("_"))]) < 1e-9 for k in cell_checks)

    expected = {
        "total_X": 360,
        "total_Y": 195,
        "total_Z": 65,
        "total_A": 185,
        "total_B": 200,
        "total_C": 235,
        "grand_total": 620,
    }
    checks["expected"] = expected
    checks["passed"] = checks["cells_match"] and all(
        abs(checks[k] - expected[k]) < 1e-9 for k in expected
    )
    return checks


def _verify_reference_fixture_sql(con: Any, ref: pd.DataFrame) -> dict[str, Any]:
    """Run CUBE on the X/Y/Z reference fixture inside DuckDB."""
    con.register("olap_reference_fact", ref)
    cube = con.execute(
        """
        SELECT product, center, period, SUM(qty) AS qty,
               GROUPING(product) AS g_product,
               GROUPING(center) AS g_center,
               GROUPING(period) AS g_period,
               GROUPING_ID(product, center, period) AS grouping_id
        FROM olap_reference_fact
        GROUP BY CUBE (product, center, period)
        ORDER BY grouping_id, product, center, period
        """
    ).df()

    jan_detail = cube[(cube["period"] == "2024-01") & (cube["grouping_id"] == 0)]
    jan_pivot = jan_detail.pivot_table(index="product", columns="center", values="qty", aggfunc="sum")

    jan_only = ref[ref["period"] == "2024-01"]
    jan_product = jan_only.groupby("product")["qty"].sum()
    totals = {
        "total_X": float(jan_product["X"]),
        "total_Y": float(jan_product["Y"]),
        "total_Z": float(jan_product["Z"]),
        "grand_total_january": float(jan_only["qty"].sum()),
        "grand_total_all_periods": float(cube[cube["grouping_id"] == 7]["qty"].iloc[0]),
    }
    expected = {
        "total_X": 360.0,
        "total_Y": 195.0,
        "total_Z": 65.0,
        "grand_total_january": 620.0,
        "grand_total_all_periods": float(ref["qty"].sum()),
    }
    keys_ok = True
    for prod, cen in [("X", "A"), ("Y", "B"), ("Z", "C")]:
        if prod not in jan_pivot.index or cen not in jan_pivot.columns:
            keys_ok = False
            continue
        if abs(float(jan_pivot.loc[prod, cen]) - float(REFERENCE_MATRIX[prod][cen])) > 1e-9:
            keys_ok = False

    passed = keys_ok and all(abs(totals[k] - expected[k]) < 1e-9 for k in expected) and abs(
        float(jan_pivot.sum().sum()) - 620.0
    ) < 1e-9
    return {
        "passed": passed,
        "totals": totals,
        "expected": expected,
        "n_cube_rows": int(len(cube)),
        "keys_ok": keys_ok,
    }


def _verify_cube_from_fact_rows(fact_detail: pd.DataFrame, cube_sql: pd.DataFrame) -> dict[str, Any]:
    """Independent aggregation from dispensing line facts (not pre-aggregated cube views)."""
    if fact_detail.empty or cube_sql.empty:
        return {
            "compared": False,
            "max_abs_diff_detail": None,
            "max_abs_diff_medication_totals": None,
            "reason": "empty_fact_or_cube",
        }

    pandas_detail = (
        fact_detail.groupby(["medication_id", "center_id", "period_ym"], dropna=False)["qty_dispensed"]
        .sum()
        .reset_index()
    )
    sql_detail = cube_sql[cube_sql["grouping_id"] == 0][
        ["medication_id", "center_id", "period_ym", "qty_dispensed"]
    ].copy()

    merged = pandas_detail.merge(
        sql_detail,
        on=["medication_id", "center_id", "period_ym"],
        how="outer",
        suffixes=("_pandas", "_sql"),
        indicator=True,
    )
    both = merged[merged["_merge"] == "both"]
    if both.empty:
        max_detail = None
    else:
        max_detail = float((both["qty_dispensed_pandas"] - both["qty_dispensed_sql"]).abs().max())

    pandas_med = fact_detail.groupby("medication_id")["qty_dispensed"].sum().sort_index()
    sql_med = (
        cube_sql[(cube_sql["grouping_id"] == 3) & cube_sql["medication_id"].notna()]
        .set_index("medication_id")["qty_dispensed"]
        .sort_index()
    )
    common = pandas_med.index.intersection(sql_med.index)
    if len(common) == 0:
        max_med = None
    else:
        max_med = float((pandas_med.loc[common] - sql_med.loc[common]).abs().max())

    return {
        "compared": True,
        "n_detail_keys_compared": int(len(both)),
        "n_detail_only_pandas": int((merged["_merge"] == "left_only").sum()),
        "n_detail_only_sql": int((merged["_merge"] == "right_only").sum()),
        "max_abs_diff_detail": max_detail,
        "max_abs_diff_medication_totals": max_med,
        "n_med_keys_compared": int(len(common)),
    }


def _compare_weighted_waiting_levels(waiting_df: pd.DataFrame) -> dict[str, Any]:
    """Show that averaging cell means differs from the weighted mean at coarser grains."""
    if waiting_df.empty:
        return {"compared": False}

    detail = waiting_df[waiting_df["grouping_id"] == 0].copy()
    # Year slice with center/service/quarter/month rolled up (5-dimension CUBE bitmask).
    year_level = waiting_df[waiting_df["grouping_id"] == 27].copy()
    if detail.empty:
        return {"compared": False, "reason": "no_detail_rows"}

    years = sorted(
        set(detail["year"].dropna().astype(int)).intersection(set(year_level["year"].dropna().astype(int)))
    )
    examples: list[dict[str, Any]] = []
    for year in years[:3]:
        d_y = detail[detail["year"] == year]
        y_rows = year_level[year_level["year"] == year]
        if d_y.empty or y_rows.empty:
            continue
        naive = float(d_y["waiting_mean_weighted"].astype(float).mean())
        sql_w = float(y_rows["waiting_mean_weighted"].iloc[0])
        recomputed = float(d_y["total_waiting_minutes"].sum() / max(d_y["n_waiting"].sum(), 1))
        examples.append(
            {
                "year": int(year),
                "naive_mean_of_cell_means": naive,
                "sql_year_waiting_mean_weighted": sql_w,
                "recomputed_weighted_from_detail_totals": recomputed,
                "abs_diff_naive_vs_sql_year": abs(naive - sql_w),
                "abs_diff_recomputed_vs_sql_year": abs(recomputed - sql_w),
            }
        )

    if not examples:
        cell_means = detail["waiting_mean_weighted"].astype(float)
        naive = float(cell_means.mean())
        weighted_den = detail["n_waiting"].sum()
        weighted = float(detail["total_waiting_minutes"].sum() / weighted_den) if weighted_den else np.nan
        return {
            "compared": True,
            "naive_mean_of_cell_means": naive,
            "weighted_from_detail_totals": weighted,
            "difference_minutes": abs(naive - weighted) if np.isfinite(naive) and np.isfinite(weighted) else None,
            "note": "Coarser weighted mean must use sum(minutes)/sum(n); do not average cell means.",
        }

    return {
        "compared": True,
        "examples": examples,
        "note": "Coarser weighted mean must use sum(minutes)/sum(n); do not average cell means.",
    }