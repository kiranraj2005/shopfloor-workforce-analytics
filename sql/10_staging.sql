-- Staging layer: cleaned, typed data. Every rejected row goes to a quarantine table with a reason,
-- so each number can be reconciled against the source.
-- Order matters: repair first (a missing shift code can be filled from HR master data), THEN
-- remove duplicates, so a duplicate whose copy lost its shift code is still recognised.
CREATE SCHEMA IF NOT EXISTS staging;

-- Employees: HR master data (one row per employee)
DROP TABLE IF EXISTS staging.employees CASCADE;
CREATE TABLE staging.employees AS
SELECT DISTINCT ON (employee_id)
       employee_id, shop, shift, hire_date, termination_date, onboarding_training_completed
FROM raw.employees
WHERE employee_id IS NOT NULL
ORDER BY employee_id;
ALTER TABLE staging.employees ADD PRIMARY KEY (employee_id);

-- Attendance: step 1, label every raw row
DROP TABLE IF EXISTS attendance_checked;
CREATE TEMP TABLE attendance_checked AS
SELECT a.employee_id,
       a.date,
       COALESCE(a.shift_code, e.shift)          AS shift_code,
       (a.shift_code IS NULL)                   AS shift_code_filled,
       a.status,
       a.hours_worked,
       CASE
         WHEN e.employee_id IS NULL                        THEN 'unknown_employee'
         WHEN a.date > CURRENT_DATE                        THEN 'future_date'
         WHEN a.date > e.termination_date                  THEN 'after_termination'
         WHEN a.date < e.hire_date                         THEN 'before_hire'
         WHEN a.hours_worked < 0 OR a.hours_worked > 24    THEN 'impossible_hours'
         WHEN a.status NOT IN ('present', 'sick', 'vacation', 'unexcused') THEN 'unknown_status'
       END                                      AS reject_reason
FROM raw.attendance a
LEFT JOIN staging.employees e USING (employee_id);

-- Step 2: rejected rows go to quarantine, with the reason
DROP TABLE IF EXISTS staging.attendance_quarantine;
CREATE TABLE staging.attendance_quarantine AS
SELECT * FROM attendance_checked WHERE reject_reason IS NOT NULL;

-- Step 3: valid rows, duplicates removed (same employee, same day = one record)
DROP TABLE IF EXISTS staging.attendance;
CREATE TABLE staging.attendance AS
SELECT DISTINCT ON (employee_id, date)
       employee_id, date, shift_code, shift_code_filled, status, hours_worked
FROM attendance_checked
WHERE reject_reason IS NULL
ORDER BY employee_id, date, shift_code_filled;      -- prefer the copy that had its own shift code
ALTER TABLE staging.attendance ADD PRIMARY KEY (employee_id, date);

-- Requisitions
DROP TABLE IF EXISTS staging.requisitions;
CREATE TABLE staging.requisitions AS
SELECT DISTINCT ON (requisition_id)
       requisition_id, shop, opened_date, filled_date, employee_id,
       (filled_date - opened_date) AS days_to_fill
FROM raw.requisitions
WHERE filled_date >= opened_date
ORDER BY requisition_id;
ALTER TABLE staging.requisitions ADD PRIMARY KEY (requisition_id);
