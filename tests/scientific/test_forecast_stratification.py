import pandas as pd

from healthcare_lab.forecasting.models import _round_robin_take, _stratified_series_keys


def test_round_robin_alternates_centers():
    queues = {
        "CTR01": [("M1", "CTR01"), ("M2", "CTR01"), ("M3", "CTR01")],
        "CTR02": [("M4", "CTR02"), ("M5", "CTR02")],
        "CTR03": [("M6", "CTR03")],
    }
    taken = _round_robin_take(queues, ["CTR01", "CTR02", "CTR03"], n=6)
    centers = [c for _, c in taken]
    assert centers[:3] == ["CTR01", "CTR02", "CTR03"]
    assert set(centers) == {"CTR01", "CTR02", "CTR03"}


def test_stratified_sample_covers_all_centers_when_sample_allows():
    rows = []
    profiles = ["stable", "seasonal", "growing", "intermittent"]
    centers = [f"CTR{i:02d}" for i in range(1, 10)]
    med_id = 1
    for profile in profiles:
        for c in centers:
            for _ in range(3):
                rows.append(
                    {
                        "medication_id": f"MED{med_id:03d}",
                        "center_id": c,
                        "demand_profile": profile,
                        "week_start": "2024-01-01",
                        "qty_dispensed": 1.0,
                    }
                )
                med_id += 1
    series = pd.DataFrame(rows)
    meds = series[["medication_id", "demand_profile"]].drop_duplicates()
    selected = _stratified_series_keys(series, meds, n_target=80, seed=42)
    assert len(selected) == 80
    selected_centers = {c for _, c in selected}
    assert selected_centers == set(centers)
    # With ample series per (profile, center), counts differ by at most one
    counts = pd.Series([c for _, c in selected]).value_counts()
    assert counts.max() - counts.min() <= 1


def test_stockout_weeks_counts_weeks_not_series_flag():
    from healthcare_lab.forecasting.models import _build_weekly_series, _full_week_index

    disp = pd.DataFrame(
        {
            "medication_id": ["MED001"] * 3,
            "center_id": ["CTR01"] * 3,
            "date_key": ["2024-01-03", "2024-01-10", "2024-01-17"],
            "qty_dispensed": [5.0, 2.0, 8.0],
            "qty_requested": [5.0, 5.0, 8.0],
            "is_stockout": [False, True, True],
        }
    )
    weeks = _full_week_index(pd.Timestamp("2024-01-01"), pd.Timestamp("2024-01-28"))
    g = _build_weekly_series(disp, weeks)
    assert int(g["had_stockout"].sum()) == 2
