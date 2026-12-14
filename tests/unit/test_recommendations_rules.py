"""Verification scenario for recommendation triggers (not the main full-profile run)."""

from pathlib import Path

import pandas as pd

from healthcare_lab.config import load_config
from healthcare_lab.recommendations.engine import generate_recommendations


def _write_kpi(path: Path, waiting_mean: float, waiting_p95: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "indicator": ["waiting_mean_minutes", "waiting_p95_minutes"],
            "value": [waiting_mean, waiting_p95],
        }
    ).to_csv(path, index=False)


def test_recommendation_triggers_and_absences(tmp_path: Path):
    """Isolated fixture: demonstrate fire / no-fire / invalid-data behaviour."""
    cfg = load_config("quick")
    results = tmp_path / "results"
    (results / "tables").mkdir(parents=True)
    (results / "metrics").mkdir(parents=True)
    cfg.raw["paths"]["results_dir"] = str(results)

    thr = cfg.section("recommendations")
    mean_thr = float(thr["waiting_mean_threshold_minutes"])
    tables = results / "tables"

    # 1) Above threshold -> recommendation
    _write_kpi(tables / "healthcare_kpis.csv", waiting_mean=mean_thr + 5, waiting_p95=10)
    out_hi = generate_recommendations(cfg)
    assert out_hi["n_recommendations"] >= 1
    assert any(r["rule"] == "waiting_mean_exceeded" for r in out_hi["recommendations"])

    # 2) Below threshold -> no waiting_mean recommendation
    _write_kpi(tables / "healthcare_kpis.csv", waiting_mean=max(0.0, mean_thr - 5), waiting_p95=10)
    out_lo = generate_recommendations(cfg)
    assert not any(r["rule"] == "waiting_mean_exceeded" for r in out_lo["recommendations"])

    # 3) Invalid / missing KPI file -> no crash, no fabricated waiting recommendation
    (tables / "healthcare_kpis.csv").unlink()
    out_missing = generate_recommendations(cfg)
    assert not any(r["rule"] == "waiting_mean_exceeded" for r in out_missing["recommendations"])
