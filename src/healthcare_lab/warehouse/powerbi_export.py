"""Export star-schema tables and helpers for Power BI Desktop import."""

from __future__ import annotations

import json
import shutil
from typing import Any

from healthcare_lab.config import ROOT, LabConfig


def export_powerbi(cfg: LabConfig) -> dict[str, Any]:
    src = cfg.path("warehouse_dir") / "exports"
    dest = cfg.path("powerbi_export_dir")
    dest.mkdir(parents=True, exist_ok=True)
    copied = []
    if src.exists():
        for path in src.glob("*.csv"):
            target = dest / path.name
            shutil.copy2(path, target)
            copied.append(str(target))

    # Copy curated Power BI assets
    powerbi_docs = ROOT / "powerbi"
    relationships = {
        "note": "Import CSV files from results/powerbi into Power BI Desktop.",
        "relationships": [
            {
                "from": "fact_consultation.date_key",
                "to": "dim_date.date_key",
                "cardinality": "many-to-one",
                "cross_filter": "single",
            },
            {
                "from": "fact_consultation.center_id",
                "to": "dim_center.center_id",
                "cardinality": "many-to-one",
                "cross_filter": "single",
            },
            {
                "from": "fact_consultation.service_id",
                "to": "dim_service.service_id",
                "cardinality": "many-to-one",
                "cross_filter": "single",
            },
            {
                "from": "fact_consultation.resource_id",
                "to": "dim_resource.resource_id",
                "cardinality": "many-to-one",
                "cross_filter": "single",
            },
            {
                "from": "fact_appointment.date_key",
                "to": "dim_date.date_key",
                "cardinality": "many-to-one",
                "cross_filter": "single",
            },
            {
                "from": "fact_waiting_time.date_key",
                "to": "dim_date.date_key",
                "cardinality": "many-to-one",
                "cross_filter": "single",
            },
            {
                "from": "fact_prescription.medication_id",
                "to": "dim_medication.medication_id",
                "cardinality": "many-to-one",
                "cross_filter": "single",
            },
            {
                "from": "fact_dispensing.medication_id",
                "to": "dim_medication.medication_id",
                "cardinality": "many-to-one",
                "cross_filter": "single",
            },
            {
                "from": "fact_resource_capacity.resource_id",
                "to": "dim_resource.resource_id",
                "cardinality": "many-to-one",
                "cross_filter": "single",
            },
        ],
        "warning": (
            "Do not create fact-to-fact relationships that multiply rows. "
            "Prefer shared dimensions and measures."
        ),
    }
    (dest / "relationships.json").write_text(json.dumps(relationships, indent=2), encoding="utf-8")
    if (powerbi_docs / "measures.dax").exists():
        shutil.copy2(powerbi_docs / "measures.dax", dest / "measures.dax")
    if (powerbi_docs / "theme.json").exists():
        shutil.copy2(powerbi_docs / "theme.json", dest / "theme.json")

    summary = {"copied_csv": copied, "destination": str(dest), "n_files": len(copied)}
    (cfg.path("results_dir") / "metrics" / "powerbi_export.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    return summary
