# ETL notes

Transformations are implemented in `healthcare_lab.warehouse.build`:

1. Load synthetic parquet/CSV sources into DuckDB temporary relations (`src_*`).
2. Create dimensions from centres, services, medications, resources and derived calendars.
3. Create facts at documented grains.
4. Export CSV and Parquet copies under `results/warehouse/exports/`.

No fact-to-fact joins are materialised in the warehouse load path.
