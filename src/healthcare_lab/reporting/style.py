"""Matplotlib style for academic figures."""

from __future__ import annotations

import matplotlib as mpl
from matplotlib import font_manager


def apply_academic_style(font_family: str = "Times New Roman") -> str:
    available = {f.name for f in font_manager.fontManager.ttflist}
    chosen = font_family if font_family in available else "DejaVu Serif"
    mpl.rcParams.update(
        {
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "savefig.facecolor": "white",
            "axes.edgecolor": "black",
            "axes.grid": False,
            "font.family": chosen,
            "font.size": 10,
            "axes.titlesize": 11,
            "axes.labelsize": 10,
            "legend.fontsize": 9,
            "xtick.labelsize": 9,
            "ytick.labelsize": 9,
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
        }
    )
    return chosen
