"""Experiment manifest for reproducibility."""

from __future__ import annotations

import json
import platform
import sys
from datetime import UTC, datetime
from importlib import metadata
from typing import Any

from healthcare_lab.config import LabConfig

PACKAGES = [
    "numpy",
    "pandas",
    "pyarrow",
    "duckdb",
    "scipy",
    "statsmodels",
    "ortools",
    "simpy",
    "matplotlib",
    "plotly",
    "streamlit",
]


def write_manifest(cfg: LabConfig, extras: dict[str, Any] | None = None) -> dict[str, Any]:
    versions = {}
    for name in PACKAGES:
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
    manifest = {
        "generated_at": datetime.now(UTC).isoformat(),
        "profile": cfg.profile,
        "seed": cfg.seed,
        "python": sys.version,
        "platform": platform.platform(),
        "dependency_versions": versions,
        "config": cfg.raw,
        "commands": [
            "uv sync --all-extras",
            f"uv run healthcare-lab run-all --profile {cfg.profile}",
            "uv run pytest",
            "uv run streamlit run dashboard/app.py",
        ],
        "artefacts": {
            "figures": "results/figures/",
            "tables": "results/tables/",
            "metrics": "results/metrics/",
            "warehouse": "results/warehouse/",
            "powerbi": "results/powerbi/",
        },
        "extras": extras or {},
    }
    path = cfg.path("results_dir") / "manifest.json"
    path.write_text(json.dumps(manifest, indent=2, default=str), encoding="utf-8")
    return manifest
