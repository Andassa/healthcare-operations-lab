from healthcare_lab.config import ROOT
from healthcare_lab.validation.checks import validate_fixtures


def test_invalid_fixtures_produce_anomalies():
    report = validate_fixtures(ROOT / "data" / "fixtures")
    assert report["n_anomalies"] > 0
    assert report["n_failed"] > 0
