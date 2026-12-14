"""Command-line interface for the Healthcare Operations Research Lab."""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console

from healthcare_lab.analytics.kpis import compute_kpis
from healthcare_lab.analytics.olap import run_olap
from healthcare_lab.config import LabConfig, load_config
from healthcare_lab.data_generation.generator import generate_dataset
from healthcare_lab.forecasting.models import run_forecasting
from healthcare_lab.optimization.appointments import run_optimization
from healthcare_lab.recommendations.engine import generate_recommendations
from healthcare_lab.reporting.figures import generate_all_figures
from healthcare_lab.reporting.manifest import write_manifest
from healthcare_lab.simulation.patient_flow import run_simulation
from healthcare_lab.validation.checks import validate_dataset, validate_fixtures
from healthcare_lab.warehouse.build import build_warehouse
from healthcare_lab.warehouse.powerbi_export import export_powerbi

app = typer.Typer(
    name="healthcare-lab",
    help="Healthcare Operations Research Lab — synthetic academic experiments",
    add_completion=False,
)
console = Console()


def _cfg(profile: str, config: Path | None) -> LabConfig:
    return load_config(profile=profile, config_path=config)


@app.command("generate-data")
def generate_data(
    profile: str = typer.Option("quick", help="quick|full"),
    config: Path | None = typer.Option(None, help="Optional TOML config path"),
) -> None:
    """Generate synthetic healthcare operational data."""
    cfg = _cfg(profile, config)
    bundle = generate_dataset(cfg, write=True)
    report = validate_dataset(bundle.tables, cfg, write=True)
    console.print(
        f"[green]Generated[/green] profile={cfg.profile} seed={cfg.seed} "
        f"tables={list(bundle.summary['volumes'].keys())}"
    )
    console.print(
        f"Validation: {report['n_passed']}/{report['n_checks']} passed, "
        f"anomalies={report['n_anomalies']}"
    )
    # Persist theoretical demand already included in tables
    (cfg.path("results_dir") / "metrics" / "dataset_summary.json").write_text(
        json.dumps(bundle.summary, indent=2, default=str), encoding="utf-8"
    )


@app.command("build-warehouse")
def build_warehouse_cmd(
    profile: str = typer.Option("quick"),
    config: Path | None = typer.Option(None),
) -> None:
    cfg = _cfg(profile, config)
    summary = build_warehouse(cfg)
    console.print(f"[green]Warehouse built[/green]: {summary['database']}")
    console.print(summary["table_counts"])


@app.command("analyze")
def analyze_cmd(
    profile: str = typer.Option("quick"),
    config: Path | None = typer.Option(None),
) -> None:
    cfg = _cfg(profile, config)
    out = compute_kpis(cfg)
    console.print(f"[green]KPIs computed[/green]: {len(out['kpis'])} indicators")


@app.command("forecast")
def forecast_cmd(
    profile: str = typer.Option("quick"),
    config: Path | None = typer.Option(None),
) -> None:
    cfg = _cfg(profile, config)
    out = run_forecasting(cfg)
    console.print(f"[green]Forecasting done[/green]: {out.get('summary', out)}")


@app.command("optimize")
def optimize_cmd(
    profile: str = typer.Option("quick"),
    config: Path | None = typer.Option(None),
) -> None:
    cfg = _cfg(profile, config)
    out = run_optimization(cfg)
    console.print(f"[green]Optimization done[/green]: {len(out['metrics'])} result rows")


@app.command("simulate")
def simulate_cmd(
    profile: str = typer.Option("quick"),
    config: Path | None = typer.Option(None),
) -> None:
    cfg = _cfg(profile, config)
    out = run_simulation(cfg)
    console.print(f"[green]Simulation done[/green]: scenarios={out['scenarios']}")


@app.command("olap")
def olap_cmd(
    profile: str = typer.Option("quick"),
    config: Path | None = typer.Option(None),
) -> None:
    cfg = _cfg(profile, config)
    out = run_olap(cfg)
    console.print(f"[green]OLAP done[/green]: reference_passed={out['reference_checks']['passed']}")


@app.command("export-powerbi")
def export_powerbi_cmd(
    profile: str = typer.Option("quick"),
    config: Path | None = typer.Option(None),
) -> None:
    cfg = _cfg(profile, config)
    out = export_powerbi(cfg)
    console.print(f"[green]Power BI export[/green]: {out['n_files']} CSV files -> {out['destination']}")


@app.command("recommend")
def recommend_cmd(
    profile: str = typer.Option("quick"),
    config: Path | None = typer.Option(None),
) -> None:
    cfg = _cfg(profile, config)
    out = generate_recommendations(cfg)
    console.print(f"[green]Recommendations[/green]: {out['n_recommendations']}")


@app.command("figures")
def figures_cmd(
    profile: str = typer.Option("quick"),
    config: Path | None = typer.Option(None),
) -> None:
    cfg = _cfg(profile, config)
    out = generate_all_figures(cfg)
    console.print(f"[green]Figures[/green]: font={out['font_used']} n={len(out['figures'])}")


@app.command("validate-fixtures")
def validate_fixtures_cmd(
    profile: str = typer.Option("quick"),
    config: Path | None = typer.Option(None),
) -> None:
    cfg = _cfg(profile, config)
    out = validate_fixtures(cfg.path("fixtures_dir"))
    console.print(out)


@app.command("run-all")
def run_all(
    profile: str = typer.Option("full", help="quick|full"),
    config: Path | None = typer.Option(None),
) -> None:
    """Execute the full scientific pipeline in order."""
    cfg = _cfg(profile, config)
    console.rule(f"[bold]Healthcare Lab — profile={cfg.profile}[/bold]")
    bundle = generate_dataset(cfg, write=True)
    validation = validate_dataset(bundle.tables, cfg, write=True)
    (cfg.path("results_dir") / "metrics" / "dataset_summary.json").write_text(
        json.dumps(bundle.summary, indent=2, default=str), encoding="utf-8"
    )
    if not validation.get("critical_ok", True):
        console.print("[bold red]Critical validation failed — aborting scientific pipeline[/bold red]")
        console.print(validation.get("critical_failed"))
        raise typer.Exit(code=2)
    warehouse = build_warehouse(cfg, tables=bundle.tables)
    orphans = warehouse.get("date_orphans", {})
    if any(int(v) > 0 for v in orphans.values()):
        console.print("[bold red]Fact date orphans detected — aborting[/bold red]")
        console.print(orphans)
        raise typer.Exit(code=2)
    kpis = compute_kpis(cfg)
    forecast = run_forecasting(cfg)
    opt = run_optimization(cfg)
    sim = run_simulation(cfg)
    olap = run_olap(cfg)
    recs = generate_recommendations(cfg)
    figs = generate_all_figures(cfg)
    pbi = export_powerbi(cfg)
    fixture_report = validate_fixtures(cfg.path("fixtures_dir"))
    write_manifest(
        cfg,
        extras={
            "validation": validation,
            "warehouse_counts": warehouse["table_counts"],
            "n_kpis": len(kpis["kpis"]),
            "forecast_summary": forecast.get("summary"),
            "optimization_n_rows": len(opt["metrics"]),
            "simulation_scenarios": sim["scenarios"],
            "olap": olap,
            "recommendations": recs["n_recommendations"],
            "figures": figs,
            "powerbi": pbi,
            "invalid_fixture_validation": fixture_report,
        },
    )
    console.print("[bold green]Pipeline completed[/bold green]")
    console.print(f"Manifest: {cfg.path('results_dir') / 'manifest.json'}")
    console.print(json.dumps({"profile": cfg.profile, "seed": cfg.seed}, indent=2))


if __name__ == "__main__":
    app()
