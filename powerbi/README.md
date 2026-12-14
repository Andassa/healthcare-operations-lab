# Power BI Desktop preparation

This folder contains import guidance, DAX measures, relationship documentation and a theme.

Synthetic star-schema CSV files are produced by:

```bash
uv run healthcare-lab export-powerbi --profile full
```

Outputs are written to `results/powerbi/`.

Power BI Desktop execution is optional and machine-dependent. The Streamlit dashboard remains the verified interactive demonstration in this repository.
