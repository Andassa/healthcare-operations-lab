"""Configuration loading and path helpers."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs" / "default.toml"
QUICK_CONFIG = ROOT / "configs" / "quick.toml"


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in override.items():
        if key in out and isinstance(out[key], dict) and isinstance(value, dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


@dataclass
class LabConfig:
    raw: dict[str, Any]
    root: Path = field(default_factory=lambda: ROOT)

    @property
    def seed(self) -> int:
        return int(self.raw["project"]["seed"])

    @property
    def profile(self) -> str:
        return str(self.raw["project"]["profile"])

    def section(self, name: str) -> dict[str, Any]:
        return dict(self.raw.get(name, {}))

    def path(self, key: str) -> Path:
        relative = Path(self.raw["paths"][key])
        return relative if relative.is_absolute() else self.root / relative

    def ensure_dirs(self) -> None:
        for key in ("data_dir", "fixtures_dir", "warehouse_dir", "results_dir", "powerbi_export_dir"):
            self.path(key).mkdir(parents=True, exist_ok=True)
        for sub in ("figures", "tables", "metrics"):
            (self.path("results_dir") / sub).mkdir(parents=True, exist_ok=True)


def load_config(profile: str = "full", config_path: Path | None = None) -> LabConfig:
    """Load configuration. Profile 'quick' overlays quick.toml on default.toml."""
    base = tomllib.loads(DEFAULT_CONFIG.read_text(encoding="utf-8"))
    if config_path is not None:
        overlay = tomllib.loads(Path(config_path).read_text(encoding="utf-8"))
        merged = _deep_merge(base, overlay)
    elif profile == "quick":
        overlay = tomllib.loads(QUICK_CONFIG.read_text(encoding="utf-8"))
        merged = _deep_merge(base, overlay)
    else:
        merged = base
        merged["project"]["profile"] = "full"
    cfg = LabConfig(raw=merged)
    cfg.ensure_dirs()
    return cfg
