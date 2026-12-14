from pathlib import Path

from healthcare_lab.analytics.kpis import compute_kpis
from healthcare_lab.analytics.olap import run_olap
from healthcare_lab.config import load_config
from healthcare_lab.data_generation.generator import generate_dataset
from healthcare_lab.forecasting.models import run_forecasting
from healthcare_lab.optimization.appointments import run_optimization
from healthcare_lab.simulation.patient_flow import run_simulation
from healthcare_lab.validation.checks import validate_dataset
from healthcare_lab.warehouse.build import build_warehouse


def test_quick_scientific_pipeline(tmp_path: Path):
    """Run the scientific chain in an isolated temporary directory."""
    cfg = load_config("quick")
    cfg.raw["paths"]["data_dir"] = str(tmp_path / "data")
    cfg.raw["paths"]["warehouse_dir"] = str(tmp_path / "warehouse")
    cfg.raw["paths"]["results_dir"] = str(tmp_path / "results")
    cfg.raw["paths"]["powerbi_export_dir"] = str(tmp_path / "powerbi")
    cfg.ensure_dirs()

    bundle = generate_dataset(cfg, write=True)
    validation = validate_dataset(bundle.tables, cfg, write=True)
    assert validation["n_checks"] > 0
    wh = build_warehouse(cfg, tables=bundle.tables)
    assert wh["table_counts"]["fact_consultation"] == len(bundle.tables["consultations"])
    kpis = compute_kpis(cfg)
    assert any(k["indicator"] == "n_consultations" for k in kpis["kpis"])
    forecast = run_forecasting(cfg)
    assert "summary" in forecast
    opt = run_optimization(cfg)
    assert any(r["method"] == "cpsat" for r in opt["metrics"])
    sim = run_simulation(cfg)
    assert len(sim["scenarios"]) == 3
    olap = run_olap(cfg)
    assert olap["reference_checks"]["passed"]
