from pathlib import Path

import pandas as pd

from healthcare_lab.config import ROOT
from healthcare_lab.validation.checks import validate_dataset


def test_overlap_fixture_is_detected():
    path = ROOT / "data" / "fixtures" / "invalid_overlap_consultations.csv"
    tables = {"consultations": pd.read_csv(path)}
    report = validate_dataset(tables, write=False)
    names = {c["name"]: c for c in report["checks"]}
    assert names["resource_consultation_overlap"]["n_anomalies"] > 0
    assert names["patient_consultation_overlap"]["n_anomalies"] > 0


def test_path_exists():
    assert Path(ROOT / "data" / "fixtures" / "invalid_overlap_consultations.csv").exists()
