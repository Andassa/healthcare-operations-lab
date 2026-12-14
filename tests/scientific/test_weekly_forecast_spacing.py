import pandas as pd

from healthcare_lab.forecasting.models import (
    _build_weekly_series,
    _full_week_index,
    assert_weekly_spacing,
    monday_week_start,
)


def test_monday_week_start_convention():
    # Thursday 2024-01-04 -> Monday 2024-01-01
    assert monday_week_start(pd.Timestamp("2024-01-04")) == pd.Timestamp("2024-01-01")


def test_complete_weekly_panel_has_7day_spacing():
    disp = pd.DataFrame(
        {
            "medication_id": ["MED001", "MED001"],
            "center_id": ["CTR01", "CTR01"],
            "date_key": ["2024-01-03", "2024-01-20"],
            "qty_dispensed": [5.0, 8.0],
            "qty_requested": [5.0, 10.0],
            "is_stockout": [False, True],
        }
    )
    weeks = _full_week_index(pd.Timestamp("2024-01-01"), pd.Timestamp("2024-01-28"))
    series = _build_weekly_series(disp, weeks)
    g = series[(series.medication_id == "MED001") & (series.center_id == "CTR01")]
    assert len(g) == len(weeks)
    assert assert_weekly_spacing(g["week_start"])
    # Zero-filled weeks exist between sparse observations
    assert (g["qty_dispensed"] == 0).sum() >= 1


def test_no_temporal_leakage_in_split_logic():
    from healthcare_lab.forecasting.models import _temporal_split

    train_end, val_end = _temporal_split(100, 0.7, 0.15, 0.15)
    assert train_end < val_end < 100
