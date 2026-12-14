-- Star / constellation schema for Healthcare Operations Research Lab
-- Grain documentation is in docs/data_dictionary.md

CREATE TABLE IF NOT EXISTS dim_date (
  date_key DATE PRIMARY KEY,
  year INTEGER,
  quarter INTEGER,
  month INTEGER,
  day INTEGER,
  week INTEGER,
  day_of_week INTEGER,
  is_weekend BOOLEAN
);

CREATE TABLE IF NOT EXISTS dim_time (
  time_key INTEGER PRIMARY KEY,
  hour INTEGER,
  day_part VARCHAR
);

CREATE TABLE IF NOT EXISTS dim_center (
  center_id VARCHAR PRIMARY KEY,
  center_name VARCHAR,
  region VARCHAR,
  size_class VARCHAR,
  capacity_factor DOUBLE,
  open_hour INTEGER,
  close_hour INTEGER
);

CREATE TABLE IF NOT EXISTS dim_service (
  service_id VARCHAR PRIMARY KEY,
  service_name VARCHAR,
  is_clinical BOOLEAN
);

CREATE TABLE IF NOT EXISTS dim_medication (
  medication_id VARCHAR PRIMARY KEY,
  medication_name VARCHAR,
  unit VARCHAR,
  demand_profile VARCHAR,
  base_weekly_demand DOUBLE,
  unit_cost DOUBLE
);

CREATE TABLE IF NOT EXISTS dim_resource (
  resource_id VARCHAR PRIMARY KEY,
  center_id VARCHAR,
  service_id VARCHAR,
  resource_name VARCHAR,
  slot_minutes INTEGER
);

-- fact_consultation grain: one completed consultation
CREATE TABLE IF NOT EXISTS fact_consultation (
  consultation_id VARCHAR PRIMARY KEY,
  appointment_id VARCHAR,
  patient_id VARCHAR,
  center_id VARCHAR,
  service_id VARCHAR,
  resource_id VARCHAR,
  date_key DATE,
  time_key INTEGER,
  is_walk_in BOOLEAN,
  duration_minutes INTEGER,
  status VARCHAR,
  arrival_datetime TIMESTAMP,
  consult_start_datetime TIMESTAMP,
  consult_end_datetime TIMESTAMP
);

-- fact_appointment grain: one appointment request/slot booking
CREATE TABLE IF NOT EXISTS fact_appointment (
  appointment_id VARCHAR PRIMARY KEY,
  patient_id VARCHAR,
  center_id VARCHAR,
  service_id VARCHAR,
  resource_id VARCHAR,
  date_key DATE,
  time_key INTEGER,
  duration_minutes INTEGER,
  status VARCHAR,
  preferred_hour INTEGER,
  request_datetime TIMESTAMP,
  scheduled_datetime TIMESTAMP
);

-- fact_waiting_time grain: one waiting episode linked to a consultation
CREATE TABLE IF NOT EXISTS fact_waiting_time (
  waiting_id VARCHAR PRIMARY KEY,
  consultation_id VARCHAR,
  patient_id VARCHAR,
  center_id VARCHAR,
  service_id VARCHAR,
  date_key DATE,
  time_key INTEGER,
  waiting_minutes DOUBLE,
  queue_start_datetime TIMESTAMP,
  service_start_datetime TIMESTAMP
);

-- fact_prescription grain: one prescription line
CREATE TABLE IF NOT EXISTS fact_prescription (
  prescription_id VARCHAR PRIMARY KEY,
  consultation_id VARCHAR,
  patient_id VARCHAR,
  center_id VARCHAR,
  medication_id VARCHAR,
  date_key DATE,
  qty_prescribed DOUBLE,
  unit VARCHAR
);

-- fact_dispensing grain: one pharmacy dispensing attempt for a prescription line
CREATE TABLE IF NOT EXISTS fact_dispensing (
  dispensing_id VARCHAR PRIMARY KEY,
  prescription_id VARCHAR,
  consultation_id VARCHAR,
  center_id VARCHAR,
  medication_id VARCHAR,
  date_key DATE,
  qty_requested DOUBLE,
  qty_dispensed DOUBLE,
  is_partial BOOLEAN,
  is_stockout BOOLEAN
);

-- fact_inventory_movement grain: one stock movement event
CREATE TABLE IF NOT EXISTS fact_inventory_movement (
  movement_id VARCHAR PRIMARY KEY,
  medication_id VARCHAR,
  center_id VARCHAR,
  date_key DATE,
  movement_type VARCHAR,
  quantity DOUBLE,
  quantity_ordered DOUBLE,
  quantity_lost DOUBLE,
  stock_after DOUBLE
);

-- fact_resource_capacity grain: available slots for one resource on one day
CREATE TABLE IF NOT EXISTS fact_resource_capacity (
  capacity_id VARCHAR PRIMARY KEY,
  center_id VARCHAR,
  service_id VARCHAR,
  resource_id VARCHAR,
  date_key DATE,
  available_slots INTEGER,
  slot_minutes INTEGER
);
