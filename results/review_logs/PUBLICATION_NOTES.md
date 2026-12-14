# Publication preparation notes

Date: 2026-12-15 (local)

## Checks performed

- README rewritten with installation, reproduction, synthetic-data disclaimer, V3 results, figures, Streamlit captures
- Documentary distinction: warehouse resource utilisation average ≈ 5.71 % vs simulation scheduled utilisation max replication ≈ 88.73 %
- `.gitignore` excludes regenerable bulk (`data/synthetic` CSV/parquet, `results/warehouse`, `results/powerbi`), caches, venvs, secrets, review zips
- LICENSE: MIT
- GitHub Actions CI: uv sync, ruff (`src tests dashboard`), pytest, quick pipeline
- Secret / proprietary scan: no OSTIE/Constellation operational data or credentials in committed paths
- `uv run pytest`: 31 passed
- `uv run ruff check src tests dashboard`: OK

## Not done by the agent

- `git push` / GitHub repository creation (owner runs the commands below)
