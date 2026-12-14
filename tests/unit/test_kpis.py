import math

import pandas as pd

from healthcare_lab.analytics.kpis import mean_waiting_python


def test_mean_waiting_exact():
    s = pd.Series([10.0, 20.0, 30.0])
    assert mean_waiting_python(s) == 20.0


def test_mean_waiting_empty():
    assert math.isnan(mean_waiting_python(pd.Series(dtype=float)))
