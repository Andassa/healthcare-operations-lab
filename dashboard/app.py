"""Streamlit dashboard for Healthcare Operations Research Lab (synthetic data)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
TABLES = RESULTS / "tables"
EXPORTS = RESULTS / "warehouse" / "exports"

st.set_page_config(page_title="Healthcare Operations Lab", layout="wide")
st.title("Healthcare Operations Research Lab")
st.caption(
    "Independent academic prototype using entirely synthetic healthcare data. "
    "Not an official healthcare information system."
)


def _load_csv(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path)


def _safe_div(n: float, d: float) -> float:
    return float(n) / float(d) if d else float("nan")


def _empty_selection_message() -> None:
    st.info("Empty selection: no entities selected. Charts and KPIs are blank by design.")


view = st.sidebar.radio(
    "View",
    [
        "1. General oversight",
        "2. Pharmacy",
        "3. Appointments",
        "4. Simulation",
        "5. Multidimensional analysis",
    ],
)

consult = _load_csv(EXPORTS / "fact_consultation.csv")
waiting = _load_csv(EXPORTS / "fact_waiting_time.csv")
appt = _load_csv(EXPORTS / "fact_appointment.csv")
disp = _load_csv(EXPORTS / "fact_dispensing.csv")

if view.startswith("1"):
    st.header("General oversight")
    if consult.empty:
        st.warning("No consultation export found. Run: uv run healthcare-lab run-all --profile quick")
    else:
        consult = consult.copy()
        consult["date_key"] = pd.to_datetime(consult["date_key"])
        centers = sorted(consult["center_id"].dropna().unique())
        services = sorted(consult["service_id"].dropna().unique())
        dmin, dmax = consult["date_key"].min(), consult["date_key"].max()
        selected_centers = st.multiselect("Centers", centers, default=centers)
        selected_services = st.multiselect("Services", services, default=services)
        date_range = st.date_input("Date range", value=(dmin.date(), dmax.date()))
        if not selected_centers or not selected_services:
            _empty_selection_message()
            filtered = consult.iloc[0:0]
        else:
            start = pd.Timestamp(date_range[0]) if isinstance(date_range, tuple) else dmin
            end = pd.Timestamp(date_range[1]) if isinstance(date_range, tuple) and len(date_range) > 1 else dmax
            filtered = consult[
                consult["center_id"].isin(selected_centers)
                & consult["service_id"].isin(selected_services)
                & (consult["date_key"] >= start)
                & (consult["date_key"] <= end)
            ]
        st.caption("KPIs below match the selected scope (not global network totals).")
        w = waiting.copy()
        if not w.empty:
            w["date_key"] = pd.to_datetime(w["date_key"])
            if selected_centers and selected_services and isinstance(date_range, tuple):
                start = pd.Timestamp(date_range[0])
                end = pd.Timestamp(date_range[1]) if len(date_range) > 1 else start
                w = w[
                    w["center_id"].isin(selected_centers)
                    & w["service_id"].isin(selected_services)
                    & (w["date_key"] >= start)
                    & (w["date_key"] <= end)
                ]
            elif not selected_centers or not selected_services:
                w = w.iloc[0:0]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Consultations (scope)", int(len(filtered)))
        c2.metric("Waiting passages (scope)", int(len(w)))
        c3.metric(
            "Mean wait (scope)",
            None if w.empty else round(float(w["waiting_minutes"].mean()), 2),
        )
        c4.metric(
            "P95 wait (scope)",
            None if w.empty else round(float(w["waiting_minutes"].quantile(0.95)), 2),
        )
        if len(filtered):
            daily = filtered.groupby("date_key").size().reset_index(name="n_consultations")
            st.plotly_chart(
                px.line(daily, x="date_key", y="n_consultations", title="Consultations over time"),
                width="stretch",
            )
            if not w.empty:
                by_c = w.groupby("center_id", as_index=False)["waiting_minutes"].mean()
                st.plotly_chart(
                    px.bar(by_c, x="center_id", y="waiting_minutes", title="Mean wait by center"),
                    width="stretch",
                )

elif view.startswith("2"):
    st.header("Pharmacy")
    metrics = _load_csv(TABLES / "forecasting_metrics.csv")
    details = _load_csv(TABLES / "forecasting_details.csv")
    if disp.empty:
        st.warning("No dispensing export found.")
    else:
        meds = sorted(disp["medication_id"].unique())
        centers = sorted(disp["center_id"].unique())
        med = st.selectbox("Medication", meds)
        selected_centers = st.multiselect("Centers", centers, default=centers)
        if not selected_centers:
            _empty_selection_message()
            subset = disp.iloc[0:0]
        else:
            subset = disp[(disp["medication_id"] == med) & (disp["center_id"].isin(selected_centers))]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Requested", round(float(subset["qty_requested"].sum()), 1) if len(subset) else None)
        c2.metric("Dispensed", round(float(subset["qty_dispensed"].sum()), 1) if len(subset) else None)
        c3.metric(
            "Satisfaction",
            None
            if subset.empty
            else round(_safe_div(subset["qty_dispensed"].sum(), subset["qty_requested"].sum()), 3),
        )
        c4.metric("Stockout lines", int(subset["is_stockout"].sum()) if len(subset) else None)
        if len(subset):
            by_center = subset.groupby("center_id", as_index=False)[
                ["qty_requested", "qty_dispensed"]
            ].sum()
            st.plotly_chart(
                px.bar(
                    by_center,
                    x="center_id",
                    y=["qty_requested", "qty_dispensed"],
                    barmode="group",
                    title="Requested vs dispensed",
                ),
                width="stretch",
            )
            if "stock_after" in subset.columns:
                st.plotly_chart(
                    px.histogram(subset, x="stock_after", title="Stock after dispensing (events)"),
                    width="stretch",
                )
        if not details.empty and selected_centers:
            hist = details[
                (details["medication_id"] == med)
                & (details["center_id"].isin(selected_centers))
                & (details["model"] == "ses")
            ]
            fut = details[
                (details["medication_id"] == med)
                & (details["center_id"].isin(selected_centers))
                & details["model"].astype(str).str.contains("future", na=False)
            ]
            if len(hist):
                st.plotly_chart(
                    px.line(
                        hist,
                        x="week_start",
                        y=["actual", "forecast"],
                        title="Historical test actual vs SES forecast",
                    ),
                    width="stretch",
                )
            if len(fut):
                st.plotly_chart(
                    px.line(fut, x="week_start", y="forecast", title="Future horizon forecasts"),
                    width="stretch",
                )
        if not metrics.empty:
            g = metrics.dropna(subset=["mae"]).groupby("model", as_index=False)["mae"].mean()
            st.plotly_chart(
                px.bar(g, x="model", y="mae", title="Mean MAE by model (global evaluation set)"),
                width="stretch",
            )
            st.caption("Model comparison MAE is global across the evaluated series set.")

elif view.startswith("3"):
    st.header("Appointments / optimisation")
    opt = _load_csv(TABLES / "optimization_metrics.csv")
    assign = _load_csv(TABLES / "optimization_assignments.csv")
    if opt.empty:
        st.warning("No optimization results found.")
    else:
        st.dataframe(opt, width="stretch")
        inst = st.selectbox("Instance", sorted(opt["instance"].unique()))
        methods = opt[opt["instance"] == inst]
        plot_cols = [c for c in ["n_assigned", "n_unassigned", "total_cost", "solve_seconds"] if c in methods.columns]
        long = methods[methods["method"].isin(["greedy", "cpsat"])][["method", *plot_cols]]
        melted = long.melt(id_vars="method", var_name="metric", value_name="value")
        st.plotly_chart(
            px.bar(melted, x="metric", y="value", color="method", barmode="group", title="Greedy vs CP-SAT"),
            width="stretch",
        )
        if not assign.empty:
            a = assign[(assign["instance"] == inst) & (assign["method"] == "cpsat")]
            if len(a) and {"demand", "slot"}.issubset(a.columns):
                mat = a.pivot_table(index="demand", columns="slot", values="cost", aggfunc="count").fillna(0)
                st.write("CP-SAT assignment matrix")
                st.dataframe(mat)

elif view.startswith("4"):
    st.header("Simulation")
    sim = _load_csv(TABLES / "simulation_metrics.csv")
    details = _load_csv(TABLES / "simulation_waiting_details.csv")
    if sim.empty:
        st.warning("No simulation metrics found.")
    else:
        scenarios = st.multiselect(
            "Scenarios",
            sorted(sim["scenario"].unique()),
            default=sorted(sim["scenario"].unique()),
        )
        if not scenarios:
            _empty_selection_message()
            filtered = sim.iloc[0:0]
        else:
            filtered = sim[sim["scenario"].isin(scenarios)]
        st.dataframe(filtered, width="stretch")
        if len(filtered) and {"waiting_mean", "waiting_mean_ci95_low", "waiting_mean_ci95_high"}.issubset(
            filtered.columns
        ):
            plot_df = filtered.copy()
            plot_df["err_plus"] = plot_df["waiting_mean_ci95_high"] - plot_df["waiting_mean"]
            plot_df["err_minus"] = plot_df["waiting_mean"] - plot_df["waiting_mean_ci95_low"]
            fig = px.bar(
                plot_df,
                x="scenario",
                y="waiting_mean",
                error_y="err_plus",
                error_y_minus="err_minus",
                title="Replication-mean waiting time with 95% CI",
            )
            st.plotly_chart(fig, width="stretch")
            st.caption("CI is computed on per-replication mean waits (Student t when available).")
        if not details.empty and scenarios:
            d = details[details["scenario"].isin(scenarios)]
            st.plotly_chart(
                px.histogram(
                    d, x="waiting_minutes", color="scenario", barmode="overlay", opacity=0.6
                ),
                width="stretch",
            )

else:
    st.header("Multidimensional analysis")
    med_center = _load_csv(TABLES / "medication_center_matrix.csv")
    rollup = _load_csv(TABLES / "olap_aggregations.csv")
    drill = _load_csv(TABLES / "olap_drilldown.csv")
    if consult.empty and med_center.empty:
        st.warning("No OLAP outputs found.")
    else:
        if not consult.empty:
            consult = consult.copy()
            consult["date_key"] = pd.to_datetime(consult["date_key"])
            centers = sorted(consult["center_id"].unique())
            services = sorted(consult["service_id"].unique())
            csel = st.multiselect("Center", centers, default=centers[: min(3, len(centers))])
            ssel = st.multiselect("Service", services, default=services)
            level = st.selectbox("Temporal level", ["day", "month", "quarter", "year"])
            if not csel or not ssel:
                _empty_selection_message()
            else:
                c = consult[consult["center_id"].isin(csel) & consult["service_id"].isin(ssel)].copy()
                if level == "month":
                    c["period"] = c["date_key"].dt.to_period("M").astype(str)
                elif level == "quarter":
                    c["period"] = c["date_key"].dt.to_period("Q").astype(str)
                elif level == "year":
                    c["period"] = c["date_key"].dt.year.astype(str)
                else:
                    c["period"] = c["date_key"].dt.strftime("%Y-%m-%d")
                agg = c.groupby("period").size().reset_index(name="n_consultations")
                st.plotly_chart(
                    px.line(agg, x="period", y="n_consultations", title="Temporal navigation"),
                    width="stretch",
                )
        if not med_center.empty:
            meds = sorted(med_center["medication_id"].unique())
            msel = st.multiselect("Medications", meds, default=meds[:10])
            if not msel:
                _empty_selection_message()
            else:
                m = med_center[med_center["medication_id"].isin(msel)]
                pivot = m.pivot_table(
                    index="medication_id", columns="center_id", values="qty_dispensed", aggfunc="sum"
                ).fillna(0)
                st.write("Medication × center matrix")
                st.dataframe(pivot)
        if not rollup.empty:
            st.write("ROLLUP aggregations")
            st.dataframe(rollup.head(50), width="stretch")
        if not drill.empty:
            st.write("Drill-down excerpt")
            st.dataframe(drill.head(50), width="stretch")
