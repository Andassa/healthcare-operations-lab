# Power BI import sample

Full star-schema CSVs are regenerable via `uv run healthcare-lab export-powerbi --profile full`.
This sample keeps all dimension tables and 200 rows per fact table for review without shipping bulky exports.
Canonical DAX/relationships/theme also live in `/powerbi/`.
