# Healthcare Operations Research Lab

Independent academic research prototype for healthcare operations modelling: indicators, medication forecasting, appointment optimisation, discrete-event simulation, and OLAP analysis on a local DuckDB data mart.

**All data in this repository are entirely synthetic.** The project is not an official healthcare information system. Results do not represent the operational performance of any real institution, including OSTIE or Constellation Group. No proprietary schemas, credentials, or patient records from those organisations are included.

## Academic context

The laboratory supports a Master 1 thesis (EMIT — École de Management et d'Innovation Technologique, Université de Fianarantsoa). OSTIE may appear as a narrative case study in the thesis text; this code base remains an independent synthetic experimental platform.

## What the laboratory does

1. Generates a coherent synthetic multi-centre healthcare operations dataset
2. Validates critical scientific invariants (stocks, overlaps, conservation, referential integrity)
3. Builds a DuckDB star / constellation schema
4. Computes organisational KPIs
5. Forecasts dispensed medication quantities (naive, moving average, SES, Holt)
6. Optimises appointment assignment (greedy vs OR-Tools CP-SAT)
7. Simulates patient flow with common random numbers and paired comparisons
8. Runs multidimensional OLAP operations
9. Serves a Streamlit dashboard and prepares a Power BI import kit (Desktop not required to use the lab)

## Repository layout

```
src/healthcare_lab/   Scientific package
configs/              quick and full experiment profiles
sql/                  DuckDB schema and OLAP SQL
dashboard/            Streamlit application
powerbi/              Import guide, DAX, relationships, theme
tests/                Unit, integration, and scientific tests
results/              Committed metrics, tables, figures (full warehouse dumps regenerable)
docs/                 French scientific notes
data/fixtures/        Negative validation fixtures
data/sample_for_review/  Small CSV samples for inspection
```

Full synthetic CSVs/parquets and the DuckDB warehouse are excluded from git (regenerate with the commands below).

## Requirements

- Python 3.12
- [uv](https://github.com/astral-sh/uv)

## Installation

```bash
git clone https://github.com/<OWNER>/healthcare-operations-lab.git
cd healthcare-operations-lab
uv sync --all-extras
```

## Reproduce experiments

Quick profile (CI / fast loop):

```bash
uv run healthcare-lab run-all --profile quick
uv run pytest
uv run ruff check src tests dashboard
uv run streamlit run dashboard/app.py
```

Full profile (thesis-scale volumes, seed 42):

```bash
uv run healthcare-lab run-all --profile full
```

Individual steps are available via `uv run healthcare-lab --help` and the `Makefile`.

Reproducibility metadata is written to `results/manifest.json`. Locked dependencies: `uv.lock`.

## Selected results (profile `full`, seed 42)

Executed pipeline artefacts under `results/`. Do not treat these figures as real clinic performance.

| Area | Result |
|---|---|
| Volumes | 9 centres, 20 000 appointments, 49 996 consultations, 99 936 dispensing lines, 135 772 inventory movements, `dim_date` = 728 days |
| Validation | 29/29 checks, `critical_ok` |
| Waiting (calendar KPIs) | mean ≈ 7.95 min; P95 = 30 min |
| Pharmacy | demand satisfaction ≈ 97.9 %; stockout line rate ≈ 2.3 % |
| Resource utilisation (warehouse KPI) | network average ≈ 5.71 % of theoretical capacity minutes |
| Forecasting (80 stratified series) | lowest mean MAE: SES ≈ 1.96 (see also mean-of-series WAPE vs global WAPE in metrics JSON) |
| Optimisation | small instance CP-SAT = exhaustive (cost 62); no assignment with slot before request |
| Simulation (30 replications, CRN) | mean waits A ≈ 10.29, B ≈ 7.33, C ≈ 13.23 min; planned staff A/C = 18 h, B = 20 h |
| Simulation utilisation | replication means ≈ 0.68–0.72 of planned staff minutes; **maximum individual replication ≈ 88.73 %** |

The low warehouse resource-utilisation average (≈ 5.71 %) measures consultation minutes over the full theoretical capacity calendar. It is not the same quantity as simulation scheduled utilisation (busy time within each practitioner’s planned window), whose maximum over replications is ≈ 88.73 %.

Narrative package for the university report: `RESEARCH_RESULTS_FOR_REPORT.md`. Scientific review response: `SCIENTIFIC_REVIEW_RESPONSE.md`.

### Figures

![Forecasting model comparison](results/figures/forecasting_model_comparison.png)

![Simulation scenario comparison](results/figures/simulation_comparison.png)

![Optimisation comparison](results/figures/optimization_comparison.png)

![OLAP reference cube](results/figures/olap_cube.png)

![Warehouse star schema](results/figures/warehouse_star_schema.png)

![Waiting time distribution](results/figures/waiting_time_distribution.png)

Additional OLAP slices, medication forecasts, and schedules are under `results/figures/` (SVG, PDF, PNG).

### Streamlit dashboard

Authentic captures from a local `streamlit run` against the committed full-profile artefacts:

![Streamlit overview](docs/screenshots/streamlit_overview.png)

![Streamlit pharmacy / forecasting](docs/screenshots/streamlit_pharmacy.png)

![Streamlit simulation](docs/screenshots/streamlit_simulation.png)

A successful HTTP response from Streamlit is a smoke check only; it is not a full interaction test suite.

## Power BI

Import kit: `powerbi/`. Sample CSVs: `results/powerbi_sample/`. Full fact exports are regenerable (`healthcare-lab export-powerbi`) and are not committed. Power BI Desktop is not executed in CI.

## Limits

- Synthetic data only; no external validity claim
- Dispensed-quantity forecasts are biased by synthetic stockouts
- CP-SAT optimality only when solver status is `OPTIMAL`
- Daily simulation is terminating; Little’s law is not applied globally
- GitHub Actions runs the quick profile, not the full thesis-scale run

## License

MIT for the original laboratory code in this repository. Third-party packages remain under their own licenses.

## References

- Little, J. D. C. (1961). A Proof for the Queuing Formula: L = λW.
- Cayirli, T., & Veral, E. (2003). Outpatient Scheduling in Health Care: A Review of Literature.
- Günal, M. M., & Pidd, M. (2010). Discrete Event Simulation for Performance Modelling in Health Care.
- Hyndman, R. J., & Athanasopoulos, G. Forecasting: Principles and Practice (3rd ed.). https://otexts.com/fpp3/
- DuckDB, Google OR-Tools, SimPy, Statsmodels, Streamlit, Power BI star-schema guidance (see documentation sites of each project)
