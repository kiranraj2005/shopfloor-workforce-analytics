-- Raw layer: the three source exports exactly as delivered, errors included.
-- No primary keys and loose constraints on purpose: duplicates and bad rows must load
-- so the staging layer can find, count and quarantine them.
CREATE SCHEMA IF NOT EXISTS raw;

DROP TABLE IF EXISTS raw.employees;
CREATE TABLE raw.employees (
  employee_id                   TEXT,
  shop                          TEXT,
  shift                         TEXT,
  hire_date                     DATE,
  termination_date              DATE,
  onboarding_training_completed BOOLEAN
);

DROP TABLE IF EXISTS raw.attendance;
CREATE TABLE raw.attendance (
  employee_id   TEXT,
  date          DATE,
  shift_code    TEXT,
  status        TEXT,
  hours_worked  NUMERIC(5, 2)
);

DROP TABLE IF EXISTS raw.requisitions;
CREATE TABLE raw.requisitions (
  requisition_id TEXT,
  shop           TEXT,
  opened_date    DATE,
  filled_date    DATE,
  employee_id    TEXT
);