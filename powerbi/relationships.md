# Power BI model relationships

This project prepares CSV exports for Microsoft Power BI Desktop. Measures were not executed inside Power BI unless explicitly verified on a machine with Power BI Desktop installed.

## Import order

1. Open Power BI Desktop.
2. Get data from folder `results/powerbi/` (CSV).
3. Load all `dim_*` and `fact_*` tables.
4. Create relationships below.
5. Create a measures table and paste `measures.dax`.
6. Optionally import `theme.json`.

## Relationships

| From | To | Cardinality | Cross-filter |
|---|---|---|---|
| fact_consultation[date_key] | dim_date[date_key] | many-to-one | single |
| fact_consultation[time_key] | dim_time[time_key] | many-to-one | single |
| fact_consultation[center_id] | dim_center[center_id] | many-to-one | single |
| fact_consultation[service_id] | dim_service[service_id] | many-to-one | single |
| fact_consultation[resource_id] | dim_resource[resource_id] | many-to-one | single |
| fact_appointment[date_key] | dim_date[date_key] | many-to-one | single |
| fact_appointment[center_id] | dim_center[center_id] | many-to-one | single |
| fact_waiting_time[date_key] | dim_date[date_key] | many-to-one | single |
| fact_prescription[medication_id] | dim_medication[medication_id] | many-to-one | single |
| fact_dispensing[medication_id] | dim_medication[medication_id] | many-to-one | single |
| fact_inventory_movement[medication_id] | dim_medication[medication_id] | many-to-one | single |
| fact_resource_capacity[resource_id] | dim_resource[resource_id] | many-to-one | single |

## Cardinality notes

- Date table should be marked as a date table on `dim_date[date_key]`.
- Do not relate fact tables directly to each other.
- Waiting mean must use `AVERAGE` on waiting grain, never an average of pre-aggregated averages.
