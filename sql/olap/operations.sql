-- OLAP operations for pharmaceutical and activity cubes (DuckDB)

-- Pharmaceutical cube base (grain: medication × center × calendar day)
CREATE OR REPLACE VIEW cube_pharma_base AS
SELECT
  d.medication_id,
  d.center_id,
  dt.year,
  dt.quarter,
  dt.month,
  dt.day,
  dt.date_key,
  strftime(CAST(dt.date_key AS DATE), '%Y-%m') AS period_ym,
  SUM(p.qty_prescribed) AS qty_prescribed,
  SUM(d.qty_requested) AS qty_requested,
  SUM(d.qty_dispensed) AS qty_dispensed
FROM fact_dispensing d
JOIN fact_prescription p ON p.prescription_id = d.prescription_id
JOIN dim_date dt ON dt.date_key = d.date_key
GROUP BY 1, 2, 3, 4, 5, 6, 7, 8;

-- Activity cube base (grain: center × service × calendar day)
CREATE OR REPLACE VIEW cube_activity_base AS
SELECT
  c.center_id,
  c.service_id,
  dt.year,
  dt.quarter,
  dt.month,
  dt.day,
  dt.date_key,
  strftime(CAST(dt.date_key AS DATE), '%Y-%m') AS period_ym,
  COUNT(*) AS n_consultations,
  SUM(COALESCE(w.waiting_minutes, 0)) AS total_waiting_minutes,
  COUNT(w.waiting_id) AS n_waiting
FROM fact_consultation c
LEFT JOIN fact_waiting_time w ON w.consultation_id = c.consultation_id
JOIN dim_date dt ON dt.date_key = c.date_key
GROUP BY 1, 2, 3, 4, 5, 6, 7, 8;

-- Weighted waiting mean at each aggregation grain (ratio of sums, not sum of cell means).
CREATE OR REPLACE VIEW cube_waiting_weighted AS
SELECT
  center_id,
  service_id,
  year,
  quarter,
  month,
  GROUPING(center_id) AS g_center,
  GROUPING(service_id) AS g_service,
  GROUPING(year) AS g_year,
  GROUPING(quarter) AS g_quarter,
  GROUPING(month) AS g_month,
  GROUPING_ID(center_id, service_id, year, quarter, month) AS grouping_id,
  SUM(total_waiting_minutes) AS total_waiting_minutes,
  SUM(n_waiting) AS n_waiting,
  SUM(total_waiting_minutes) / NULLIF(SUM(n_waiting), 0) AS waiting_mean_weighted
FROM cube_activity_base
GROUP BY CUBE (center_id, service_id, year, quarter, month);

-- Pharmaceutical CUBE: medication × center × period (year-month)
-- GROUPING_ID bitmask (medication_id, center_id, period_ym):
--   0 detail | 1 med×center | 2 med×period | 3 med | 4 center×period | 5 center | 6 period | 7 grand
CREATE OR REPLACE VIEW olap_pharma_cube AS
SELECT
  medication_id,
  center_id,
  period_ym,
  GROUPING(medication_id) AS g_medication,
  GROUPING(center_id) AS g_center,
  GROUPING(period_ym) AS g_period,
  GROUPING_ID(medication_id, center_id, period_ym) AS grouping_id,
  CASE GROUPING_ID(medication_id, center_id, period_ym)
    WHEN 0 THEN 'medication×center×period'
    WHEN 1 THEN 'medication×center'
    WHEN 2 THEN 'medication×period'
    WHEN 3 THEN 'medication'
    WHEN 4 THEN 'center×period'
    WHEN 5 THEN 'center'
    WHEN 6 THEN 'period'
    ELSE 'grand_total'
  END AS aggregation_level,
  SUM(qty_prescribed) AS qty_prescribed,
  SUM(qty_requested) AS qty_requested,
  SUM(qty_dispensed) AS qty_dispensed
FROM cube_pharma_base
GROUP BY CUBE (medication_id, center_id, period_ym);

-- Time hierarchy roll-up (activity consultations)
CREATE OR REPLACE VIEW olap_activity_rollup AS
SELECT
  year,
  quarter,
  month,
  GROUPING(year) AS g_year,
  GROUPING(quarter) AS g_quarter,
  GROUPING(month) AS g_month,
  GROUPING_ID(year, quarter, month) AS grouping_id,
  CASE GROUPING_ID(year, quarter, month)
    WHEN 0 THEN 'year×quarter×month'
    WHEN 1 THEN 'year×quarter'
    WHEN 3 THEN 'year'
    WHEN 7 THEN 'grand_total'
    ELSE 'partial'
  END AS aggregation_level,
  SUM(n_consultations) AS n_consultations,
  SUM(total_waiting_minutes) AS total_waiting_minutes,
  SUM(n_waiting) AS n_waiting,
  SUM(total_waiting_minutes) / NULLIF(SUM(n_waiting), 0) AS waiting_mean_weighted
FROM cube_activity_base
GROUP BY ROLLUP (year, quarter, month);

-- Drill-down ladder: year → quarter → month → day (activity)
CREATE OR REPLACE VIEW olap_drilldown_time AS
SELECT 'year' AS drill_level, year, NULL::INT AS quarter, NULL::INT AS month, NULL::INT AS day,
       SUM(n_consultations) AS n_consultations
FROM cube_activity_base
GROUP BY year
UNION ALL
SELECT 'quarter', year, quarter, NULL, NULL, SUM(n_consultations)
FROM cube_activity_base
GROUP BY year, quarter
UNION ALL
SELECT 'month', year, quarter, month, NULL, SUM(n_consultations)
FROM cube_activity_base
GROUP BY year, quarter, month
UNION ALL
SELECT 'day', year, quarter, month, day, SUM(n_consultations)
FROM cube_activity_base
GROUP BY year, quarter, month, day;