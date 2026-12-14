"""Generate static scientific figures from computed results."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Polygon

from healthcare_lab.analytics.olap import build_reference_fixture
from healthcare_lab.config import LabConfig
from healthcare_lab.reporting.style import apply_academic_style

BLUE = "#1f4e79"
ORANGE = "#c65911"
GREEN = "#548235"
RED = "#c00000"


def generate_all_figures(cfg: LabConfig) -> dict[str, Any]:
    rep = cfg.section("reporting")
    font = apply_academic_style(str(rep.get("font_family", "Times New Roman")))
    fig_dir = cfg.path("results_dir") / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    formats = list(rep.get("figure_format", ["svg", "png"]))
    dpi = int(rep.get("figure_dpi", 200))
    created = []

    created.append(_star_schema(fig_dir, formats, dpi))
    created.append(_hourly(cfg, fig_dir, formats, dpi))
    created.append(_waiting_dist(cfg, fig_dir, formats, dpi))
    created.append(_forecast(cfg, fig_dir, formats, dpi))
    created.append(_forecast_compare(cfg, fig_dir, formats, dpi))
    created.append(_appointment_assignment(cfg, fig_dir, formats, dpi))
    created.append(_appointment_schedule(cfg, fig_dir, formats, dpi))
    created.append(_opt_compare(cfg, fig_dir, formats, dpi))
    created.append(_sim_compare(cfg, fig_dir, formats, dpi))
    created.append(_olap_cube(fig_dir, formats, dpi))
    created.append(_olap_period_slice(cfg, fig_dir, formats, dpi))
    created.append(_olap_medication_slice(cfg, fig_dir, formats, dpi))
    created.append(_olap_center_aggregation(cfg, fig_dir, formats, dpi))
    created.append(_olap_rollup(cfg, fig_dir, formats, dpi))
    created.append(_olap_drilldown(cfg, fig_dir, formats, dpi))
    created.append(_heatmap(cfg, fig_dir, formats, dpi))

    return {"font_used": font, "figures": [c for c in created if c]}


def _save(fig: plt.Figure, path_base: Path, formats: list[str], dpi: int) -> list[str]:
    paths = []
    for fmt in formats:
        out = path_base.with_suffix(f".{fmt}")
        fig.savefig(out, dpi=dpi, bbox_inches="tight", facecolor="white")
        paths.append(str(out))
    plt.close(fig)
    return paths


def _draw_box(ax, x: float, y: float, label: str, *, fact: bool = False) -> tuple[float, float]:
    w, h = 2.0, 0.65
    edge = BLUE if fact else "black"
    lw = 1.2 if fact else 1.0
    ax.add_patch(
        FancyBboxPatch(
            (x - w / 2, y - h / 2),
            w,
            h,
            boxstyle="round,pad=0.02",
            facecolor="white",
            edgecolor=edge,
            linewidth=lw,
        )
    )
    ax.text(x, y, label, ha="center", va="center", fontsize=7.5, color=edge if fact else "black")
    return x, y


def _arrow(ax, x0: float, y0: float, x1: float, y1: float, text: str) -> None:
    ax.add_patch(
        FancyArrowPatch(
            (x0, y0),
            (x1, y1),
            arrowstyle="-|>",
            mutation_scale=10,
            linewidth=0.9,
            color="#444444",
            shrinkA=4,
            shrinkB=4,
        )
    )
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    ax.text(mx, my + 0.12, text, ha="center", va="bottom", fontsize=6.5, color="#333333")


def _star_schema(fig_dir: Path, formats: list[str], dpi: int) -> dict[str, Any]:
    fig, ax = plt.subplots(figsize=(10, 6.5))
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 8)
    ax.axis("off")

    dim_pos = {
        "dim_date": (2.0, 6.8),
        "dim_time": (4.5, 6.8),
        "dim_center": (7.0, 6.8),
        "dim_service": (9.5, 6.8),
        "dim_medication": (2.0, 1.0),
        "dim_resource": (9.5, 1.0),
    }
    fact_pos = {
        "fact_consultation": (4.0, 4.0),
        "fact_appointment": (6.0, 4.0),
        "fact_waiting": (8.0, 4.0),
        "fact_prescription": (3.5, 2.6),
        "fact_dispensing": (6.5, 2.6),
    }

    for name, (x, y) in dim_pos.items():
        _draw_box(ax, x, y, f"{name}\n(PK)", fact=False)
    for name, (x, y) in fact_pos.items():
        _draw_box(ax, x, y, f"{name}\n(FK dims)", fact=True)

    relations = [
        ("fact_consultation", "dim_date", "date_key\nN:1"),
        ("fact_consultation", "dim_center", "center_id\nN:1"),
        ("fact_consultation", "dim_service", "service_id\nN:1"),
        ("fact_consultation", "dim_time", "time_key\nN:1"),
        ("fact_appointment", "dim_date", "date_key\nN:1"),
        ("fact_waiting", "dim_date", "date_key\nN:1"),
        ("fact_waiting", "dim_center", "center_id\nN:1"),
        ("fact_prescription", "dim_medication", "medication_id\nN:1"),
        ("fact_prescription", "dim_date", "date_key\nN:1"),
        ("fact_dispensing", "dim_medication", "medication_id\nN:1"),
        ("fact_dispensing", "dim_center", "center_id\nN:1"),
        ("fact_appointment", "dim_resource", "resource_id\nN:1"),
    ]
    for fact, dim, label in relations:
        fx, fy = fact_pos[fact]
        dx, dy = dim_pos[dim]
        _arrow(ax, fx, fy + 0.35, dx, dy - 0.35, label)

    ax.set_title("Star / constellation schema (PK/FK cardinalities)")
    paths = _save(fig, fig_dir / "warehouse_star_schema", formats, dpi)
    return {"name": "warehouse_star_schema", "paths": paths}


def _hourly(cfg: LabConfig, fig_dir: Path, formats: list[str], dpi: int) -> dict[str, Any] | None:
    path = cfg.path("results_dir") / "tables" / "hourly_attendance.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path)
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.bar(df["hour"], df["n_consultations"], color=BLUE, edgecolor="black", linewidth=0.4)
    ax.set_xlabel("Hour of day")
    ax.set_ylabel("Number of consultations")
    ax.set_title("Hourly attendance (synthetic)")
    paths = _save(fig, fig_dir / "hourly_attendance", formats, dpi)
    return {"name": "hourly_attendance", "paths": paths}


def _waiting_dist(cfg: LabConfig, fig_dir: Path, formats: list[str], dpi: int) -> dict[str, Any] | None:
    path = cfg.path("results_dir") / "warehouse" / "exports" / "fact_waiting_time.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path)
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.hist(df["waiting_minutes"], bins=30, color=BLUE, edgecolor="black", linewidth=0.3)
    ax.set_xlabel("Waiting time (minutes)")
    ax.set_ylabel("Frequency")
    ax.set_title("Waiting time distribution (synthetic)")
    paths = _save(fig, fig_dir / "waiting_time_distribution", formats, dpi)
    return {"name": "waiting_time_distribution", "paths": paths}


def _forecast(cfg: LabConfig, fig_dir: Path, formats: list[str], dpi: int) -> dict[str, Any] | None:
    path = cfg.path("results_dir") / "tables" / "forecasting_details.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path)
    sample = df[df["model"] == "holt"].copy()
    if sample.empty:
        sample = df[df["actual"].notna()].copy()
    if sample.empty:
        return None
    key = sample.groupby(["medication_id", "center_id"]).size().idxmax()
    s = sample[(sample["medication_id"] == key[0]) & (sample["center_id"] == key[1])]
    fig, ax = plt.subplots(figsize=(7.5, 4))
    x = np.arange(len(s))
    ax.plot(x, s["actual"], color=BLUE, marker="o", label="Observed dispensed")
    ax.plot(x, s["forecast"], color=ORANGE, marker="s", linestyle="--", label="Forecast")
    ax.set_xlabel("Test week index")
    ax.set_ylabel("Quantity dispensed (units)")
    ax.set_title(f"Medication forecast example ({key[0]} / {key[1]})")
    ax.legend(frameon=False)
    paths = _save(fig, fig_dir / "medication_forecast", formats, dpi)
    return {"name": "medication_forecast", "paths": paths}


def _forecast_compare(cfg: LabConfig, fig_dir: Path, formats: list[str], dpi: int) -> dict[str, Any] | None:
    path = cfg.path("results_dir") / "tables" / "forecasting_metrics.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path)
    if "mae" not in df.columns:
        return None
    g = df.dropna(subset=["mae"]).groupby("model", as_index=False)["mae"].mean()
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.bar(g["model"], g["mae"], color=BLUE, edgecolor="black", linewidth=0.4)
    ax.set_ylabel("Mean MAE (units)")
    ax.set_xlabel("Model")
    ax.set_title("Forecasting model comparison (mean MAE)")
    paths = _save(fig, fig_dir / "forecasting_model_comparison", formats, dpi)
    return {"name": "forecasting_model_comparison", "paths": paths}


def _appointment_assignment(cfg: LabConfig, fig_dir: Path, formats: list[str], dpi: int) -> dict[str, Any] | None:
    path = cfg.path("results_dir") / "tables" / "optimization_assignments.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path)
    small = df[(df["instance"] == "small") & (df["method"] == "cpsat")]
    if small.empty:
        return None
    n_d = int(small["demand"].max()) + 1
    n_s = int(small["slot"].max()) + 1
    mat = np.zeros((n_d, n_s))
    for _, r in small.iterrows():
        mat[int(r["demand"]), int(r["slot"])] = 1
    fig, ax = plt.subplots(figsize=(5.5, 4.5))
    im = ax.imshow(mat, cmap="Blues", vmin=0, vmax=1, aspect="equal")
    ax.set_xlabel("Slot")
    ax.set_ylabel("Demand")
    ax.set_title("CP-SAT assignment matrix (small instance)")
    ax.set_xticks(range(n_s))
    ax.set_yticks(range(n_d))
    for i in range(n_d):
        for j in range(n_s):
            ax.text(j, i, int(mat[i, j]), ha="center", va="center", color="black")
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    paths = _save(fig, fig_dir / "appointment_assignment", formats, dpi)
    return {"name": "appointment_assignment", "paths": paths}


def _appointment_schedule(cfg: LabConfig, fig_dir: Path, formats: list[str], dpi: int) -> dict[str, Any] | None:
    path = cfg.path("results_dir") / "tables" / "optimization_assignments.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path)
    small = df[(df["instance"] == "small") & (df["method"] == "cpsat")]
    if small.empty:
        return None
    fig, ax = plt.subplots(figsize=(7, 3.5))
    for _, r in small.iterrows():
        ax.barh(int(r["demand"]), 1, left=int(r["slot"]), color=BLUE, edgecolor="black")
        ax.text(int(r["slot"]) + 0.5, int(r["demand"]), f"d{int(r['demand'])}", ha="center", va="center", color="white")
    ax.set_xlabel("Slot")
    ax.set_ylabel("Demand")
    ax.set_title("Appointment schedule (CP-SAT, small instance)")
    ax.set_yticks(sorted(small["demand"].unique()))
    paths = _save(fig, fig_dir / "appointment_schedule", formats, dpi)
    return {"name": "appointment_schedule", "paths": paths}


def _opt_compare(cfg: LabConfig, fig_dir: Path, formats: list[str], dpi: int) -> dict[str, Any] | None:
    path = cfg.path("results_dir") / "tables" / "optimization_metrics.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path)
    df = df[df["method"].isin(["greedy", "cpsat"])]
    if df.empty:
        return None
    instances = list(df["instance"].unique())
    metrics = [
        ("n_assigned", "Assigned demands"),
        ("n_unassigned", "Unassigned demands"),
        ("total_cost", "Total cost"),
        ("solve_seconds", "Solve time (s)"),
    ]
    fig, axes = plt.subplots(2, 2, figsize=(9, 6), sharex=True)
    width = 0.35
    x = np.arange(len(instances))
    for ax, (col, title) in zip(axes.ravel(), metrics, strict=False):
        for i, method in enumerate(["greedy", "cpsat"]):
            vals = []
            for inst in instances:
                sub = df[(df["instance"] == inst) & (df["method"] == method)]
                vals.append(float(sub[col].iloc[0]) if len(sub) and col in sub.columns else 0.0)
            ax.bar(
                x + (i - 0.5) * width,
                vals,
                width=width,
                label=method,
                color=BLUE if method == "cpsat" else ORANGE,
                edgecolor="black",
                linewidth=0.35,
            )
        ax.set_title(title)
        ax.set_xticks(x)
        ax.set_xticklabels(instances)
    axes[0, 0].legend(frameon=False, loc="upper left")
    fig.suptitle("Greedy vs CP-SAT (assignments, cost, runtime)")
    fig.tight_layout()
    paths = _save(fig, fig_dir / "optimization_comparison", formats, dpi)
    return {"name": "optimization_comparison", "paths": paths}


def _sim_compare(cfg: LabConfig, fig_dir: Path, formats: list[str], dpi: int) -> dict[str, Any] | None:
    path = cfg.path("results_dir") / "tables" / "simulation_metrics.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path)
    if "waiting_mean" not in df.columns:
        return None
    fig, ax = plt.subplots(figsize=(7.5, 4))
    y = df["waiting_mean"].astype(float)
    has_ci = {"waiting_mean_ci95_low", "waiting_mean_ci95_high"}.issubset(df.columns)
    if has_ci:
        lo = df["waiting_mean_ci95_low"].astype(float)
        hi = df["waiting_mean_ci95_high"].astype(float)
        yerr = np.vstack([y - lo, hi - y])
        ax.errorbar(
            df["scenario"],
            y,
            yerr=yerr,
            fmt="o",
            color=BLUE,
            ecolor="black",
            capsize=4,
            label="Replication mean wait ± 95% CI",
        )
    else:
        ax.bar(df["scenario"], y, color=BLUE, edgecolor="black", linewidth=0.4, label="Replication mean wait")
    ax.set_ylabel("Waiting time (minutes)")
    ax.set_xlabel("Scenario")
    ax.set_title("Simulation scenario comparison (replication means)")
    ax.legend(frameon=False)
    paths = _save(fig, fig_dir / "simulation_comparison", formats, dpi)
    return {"name": "simulation_comparison", "paths": paths}


def _iso_coords(i: float, j: float, k: float, *, scale: float = 0.42) -> tuple[float, float]:
    """Isometric projection: i=product, j=center, k=period."""
    x = (i - k) * scale
    y = (i + k) * scale * 0.5 + j * scale * 0.85
    return x, y


def _draw_iso_voxel(ax, i: int, j: int, k: int, value: float, vmax: float) -> None:
    h = 0.15 + 0.65 * (value / vmax if vmax > 0 else 0)
    bx, by = _iso_coords(i, j, k)
    dx, dy = _iso_coords(i + 1, j, k)
    ex, ey = _iso_coords(i, j + 1, k)
    top = [
        (bx, by + h),
        (_iso_coords(i + 1, j, k)[0], _iso_coords(i + 1, j, k)[1] + h),
        (_iso_coords(i + 1, j + 1, k)[0], _iso_coords(i + 1, j + 1, k)[1] + h),
        (_iso_coords(i, j + 1, k)[0], _iso_coords(i, j + 1, k)[1] + h),
    ]
    right = [top[1], top[2], (top[2][0], top[2][1] - h), (dx, dy)]
    left = [top[0], top[3], (top[3][0], top[3][1] - h), (bx, by)]
    face_top = BLUE if value >= vmax * 0.45 else ORANGE
    ax.add_patch(Polygon(top, closed=True, facecolor=face_top, edgecolor="black", linewidth=0.5, alpha=0.92))
    ax.add_patch(Polygon(right, closed=True, facecolor=face_top, edgecolor="black", linewidth=0.4, alpha=0.75))
    ax.add_patch(Polygon(left, closed=True, facecolor="white", edgecolor="black", linewidth=0.4, alpha=0.9))
    cx = sum(p[0] for p in top) / 4
    cy = sum(p[1] for p in top) / 4
    if value >= 40:
        ax.text(cx, cy, f"{int(value)}", ha="center", va="center", fontsize=5.5, color="white")


def _olap_cube(fig_dir: Path, formats: list[str], dpi: int) -> dict[str, Any]:
    """Readable 3×3×3 reference cube: three period matrices + conceptual axes.

    Width ≈ 16 cm for A4 reports. All cell values come from the X/Y/Z fixture.
    """
    ref = build_reference_fixture()
    products = ["X", "Y", "Z"]
    centers = ["A", "B", "C"]
    periods = ["2024-01", "2024-02", "2024-03"]
    period_labels = ["January", "February", "March"]
    # ~16 cm wide at 2.54 cm/inch
    fig = plt.figure(figsize=(6.3, 7.2))
    fig.suptitle(
        "OLAP reference cube 3×3×3\nAxes: medication × centre × period; cell = quantity",
        fontsize=11,
        y=0.98,
    )
    gs = fig.add_gridspec(2, 3, height_ratios=[1.0, 1.15], hspace=0.45, wspace=0.35)

    vmax = float(ref["qty"].max())
    for col, (per, lab) in enumerate(zip(periods, period_labels, strict=True)):
        ax = fig.add_subplot(gs[0, col])
        mat = np.zeros((3, 3), dtype=float)
        for i, prod in enumerate(products):
            for j, cen in enumerate(centers):
                mat[i, j] = float(
                    ref[
                        (ref["product"] == prod)
                        & (ref["center"] == cen)
                        & (ref["period"] == per)
                    ]["qty"].iloc[0]
                )
        im = ax.imshow(mat, cmap="Blues", vmin=0, vmax=vmax, aspect="equal")
        ax.set_xticks(range(3))
        ax.set_yticks(range(3))
        ax.set_xticklabels(centers, fontsize=8)
        ax.set_yticklabels(products, fontsize=8)
        ax.set_xlabel("Centre", fontsize=8)
        if col == 0:
            ax.set_ylabel("Medication", fontsize=8)
        ax.set_title(lab, fontsize=9, pad=6)
        for i in range(3):
            for j in range(3):
                val = mat[i, j]
                ax.text(
                    j,
                    i,
                    f"{val:g}",
                    ha="center",
                    va="center",
                    fontsize=7.5,
                    color="white" if val >= 0.55 * vmax else "black",
                )
        if col == 2:
            cbar = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.08)
            cbar.set_label("Qty", fontsize=8)
            cbar.ax.tick_params(labelsize=7)

    # Conceptual wireframe cube (bottom spanning panels)
    axc = fig.add_subplot(gs[1, :])
    axc.set_title(
        "Conceptual layout of the three dimensions (period layers = matrices above)",
        fontsize=9,
        pad=8,
    )
    # Draw three offset squares as layers along the period axis
    layer_offsets = [(0.0, 0.0), (0.55, 0.35), (1.1, 0.7)]
    for (ox, oy), lab in zip(layer_offsets, period_labels, strict=True):
        square = [
            (ox, oy),
            (ox + 1.0, oy),
            (ox + 1.0, oy + 1.0),
            (ox, oy + 1.0),
        ]
        axc.add_patch(
            Polygon(
                square,
                closed=True,
                fill=False,
                edgecolor="black",
                linewidth=1.0,
                alpha=0.9,
            )
        )
        # cell grid
        for t in (1 / 3, 2 / 3):
            axc.plot([ox + t, ox + t], [oy, oy + 1], color="0.55", lw=0.5)
            axc.plot([ox, ox + 1], [oy + t, oy + t], color="0.55", lw=0.5)
        axc.text(ox + 0.5, oy + 1.08, lab, ha="center", va="bottom", fontsize=8)
        # sample corner labels without overlapping titles
        axc.text(ox - 0.05, oy + 0.5, "X/Y/Z", ha="right", va="center", fontsize=7, rotation=90)
        axc.text(ox + 0.5, oy - 0.08, "A / B / C", ha="center", va="top", fontsize=7)
    axc.text(
        0.5,
        -0.55,
        "Source: olap_reference_fixture.csv (synthetic X/Y/Z). Measure = qty in every cell.",
        transform=axc.transData,
        fontsize=8,
        ha="left",
    )
    axc.set_xlim(-0.4, 2.4)
    axc.set_ylim(-0.75, 2.0)
    axc.set_aspect("equal")
    axc.axis("off")
    fig.subplots_adjust(top=0.90, bottom=0.06, left=0.08, right=0.96)
    paths = _save(fig, fig_dir / "olap_cube", formats, dpi)
    return {"name": "olap_cube", "paths": paths}


def _olap_period_slice(cfg: LabConfig, fig_dir: Path, formats: list[str], dpi: int) -> dict[str, Any]:
    ref = build_reference_fixture()
    jan = ref[ref["period"] == "2024-01"]
    mat = jan.pivot_table(index="product", columns="center", values="qty", aggfunc="sum")
    fig, ax = plt.subplots(figsize=(5.5, 4))
    im = ax.imshow(mat.values, cmap="Blues", aspect="equal")
    ax.set_xticks(range(3))
    ax.set_yticks(range(3))
    ax.set_xticklabels(["A", "B", "C"])
    ax.set_yticklabels(["X", "Y", "Z"])
    for i in range(3):
        for j in range(3):
            ax.text(j, i, f"{mat.iloc[i, j]:.0f}", ha="center", va="center", color="black", fontsize=9)
    ax.set_xlabel("Center")
    ax.set_ylabel("Product (medication)")
    ax.set_title("OLAP slice: period = January (reference fixture)")
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04, label="Qty")
    paths = _save(fig, fig_dir / "olap_period_slice", formats, dpi)
    return {"name": "olap_period_slice", "paths": paths}


def _olap_medication_slice(cfg: LabConfig, fig_dir: Path, formats: list[str], dpi: int) -> dict[str, Any]:
    ref = build_reference_fixture()
    prod = "X"
    sub = ref[ref["product"] == prod]
    mat = sub.pivot_table(index="center", columns="period", values="qty", aggfunc="sum")
    fig, ax = plt.subplots(figsize=(6, 4))
    x = np.arange(len(mat.columns))
    width = 0.55
    for i, cen in enumerate(mat.index):
        ax.bar(
            x + (i - 1) * width * 0.35,
            mat.loc[cen].values,
            width=width * 0.9,
            label=f"Center {cen}",
            color=[BLUE, ORANGE, GREEN][i % 3],
            edgecolor="black",
            linewidth=0.35,
        )
    ax.set_xticks(x)
    ax.set_xticklabels(["Jan", "Feb", "Mar"])
    ax.set_ylabel("Qty dispensed (reference)")
    ax.set_title(f"OLAP slice: product = {prod}")
    ax.legend(frameon=False)
    paths = _save(fig, fig_dir / "olap_medication_slice", formats, dpi)
    return {"name": "olap_medication_slice", "paths": paths}


def _olap_center_aggregation(cfg: LabConfig, fig_dir: Path, formats: list[str], dpi: int) -> dict[str, Any]:
    ref = build_reference_fixture()
    jan = ref[ref["period"] == "2024-01"]
    by_center = jan.groupby("center")["qty"].sum()
    fig, ax = plt.subplots(figsize=(6, 4))
    centers = ["A", "B", "C"]
    vals = [float(by_center.get(c, 0)) for c in centers]
    ax.bar(centers, vals, color=BLUE, edgecolor="black", linewidth=0.4)
    for c, v in zip(centers, vals, strict=True):
        ax.text(c, v + 3, f"{v:.0f}", ha="center", fontsize=9)
    ax.set_ylabel("Total qty (January)")
    ax.set_xlabel("Center")
    ax.set_title("OLAP aggregation by center (reference slice)")
    paths = _save(fig, fig_dir / "olap_center_aggregation", formats, dpi)
    return {"name": "olap_center_aggregation", "paths": paths}


def _olap_rollup(cfg: LabConfig, fig_dir: Path, formats: list[str], dpi: int) -> dict[str, Any] | None:
    path = cfg.path("results_dir") / "tables" / "olap_rollup.csv"
    if not path.exists():
        path = cfg.path("results_dir") / "tables" / "olap_aggregations.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path)
    month_rows = df[df["month"].notna()] if "month" in df.columns else df
    if month_rows.empty:
        month_rows = df
    plot_df = month_rows.head(24)
    labels = []
    for _, r in plot_df.iterrows():
        if pd.notna(r.get("month")):
            labels.append(f"{int(r['year'])}-{int(r['month']):02d}")
        elif pd.notna(r.get("quarter")):
            labels.append(f"{int(r['year'])}-Q{int(r['quarter'])}")
        elif pd.notna(r.get("year")):
            labels.append(str(int(r["year"])))
        else:
            labels.append("ALL")
    ycol = "n_consultations" if "n_consultations" in plot_df.columns else plot_df.columns[-1]
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.plot(labels, plot_df[ycol], color=BLUE, marker="o")
    ax.set_ylabel("Consultations")
    ax.set_xlabel("Roll-up hierarchy (year / quarter / month)")
    ax.set_title("OLAP roll-up (activity time dimension)")
    plt.xticks(rotation=45, ha="right")
    paths = _save(fig, fig_dir / "olap_rollup", formats, dpi)
    return {"name": "olap_rollup", "paths": paths}


def _olap_drilldown(cfg: LabConfig, fig_dir: Path, formats: list[str], dpi: int) -> dict[str, Any] | None:
    path = cfg.path("results_dir") / "tables" / "olap_drilldown.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path)
    if df.empty:
        return None
    year = int(df["year"].dropna().iloc[0])
    sub = df[df["year"] == year].copy()
    fig, axes = plt.subplots(2, 2, figsize=(9, 6), sharey=True)
    panels = [
        ("year", sub[sub["drill_level"] == "year"]),
        ("quarter", sub[sub["drill_level"] == "quarter"]),
        ("month", sub[sub["drill_level"] == "month"]),
        ("day", sub[sub["drill_level"] == "day"].head(14)),
    ]
    for ax, (title, part) in zip(axes.ravel(), panels, strict=True):
        if part.empty:
            ax.set_visible(False)
            continue
        if title == "year":
            labels = [str(year)]
        elif title == "quarter":
            labels = [f"Q{int(q)}" for q in part["quarter"]]
        elif title == "month":
            labels = [f"M{int(m)}" for m in part["month"]]
        else:
            labels = [f"D{int(d)}" for d in part["day"]]
        ax.bar(labels, part["n_consultations"], color=ORANGE if title == "day" else BLUE, edgecolor="black", linewidth=0.35)
        ax.set_title(f"Drill-down: {title}")
        plt.setp(ax.get_xticklabels(), rotation=45, ha="right")
    fig.suptitle(f"OLAP drill-down ladder for {year}")
    fig.tight_layout()
    paths = _save(fig, fig_dir / "olap_drilldown", formats, dpi)
    return {"name": "olap_drilldown", "paths": paths}


def _heatmap(cfg: LabConfig, fig_dir: Path, formats: list[str], dpi: int) -> dict[str, Any] | None:
    path = cfg.path("results_dir") / "tables" / "service_hour_heatmap.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path, index_col=0)
    fig, ax = plt.subplots(figsize=(8, 4.5))
    im = ax.imshow(df.values, aspect="auto", cmap="Blues")
    ax.set_yticks(range(len(df.index)))
    ax.set_yticklabels(df.index)
    ax.set_xticks(range(len(df.columns)))
    ax.set_xticklabels(df.columns)
    ax.set_xlabel("Hour")
    ax.set_ylabel("Service")
    ax.set_title("Service × hour attendance heatmap (synthetic)")
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04, label="Consultations")
    paths = _save(fig, fig_dir / "service_attendance_heatmap", formats, dpi)
    return {"name": "service_attendance_heatmap", "paths": paths}