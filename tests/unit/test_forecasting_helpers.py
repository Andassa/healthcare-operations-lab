
from healthcare_lab.forecasting.models import moving_average_forecast, naive_forecast


def test_naive_forecast_known_series():
    assert naive_forecast([1, 2, 3, 10], 3) == [10, 10, 10]


def test_moving_average_manual():
    series = [2, 4, 6, 8]
    # window 2 => mean(6,8)=7
    assert moving_average_forecast(series, 2, window=2) == [7.0, 7.0]


def test_constant_series_metrics_stable():
    pred = naive_forecast([5, 5, 5], 2)
    assert pred == [5, 5]
    assert all(p >= 0 for p in pred)
