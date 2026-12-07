-- Marts: the metrics leadership looks at. Aggregates only: no table here identifies a person.
-- Absence rate = (sick + unexcused days) / (scheduled days - vacation days),
-- i.e. the share of days people were planned to work but did not.
CREATE SCHEMA IF NOT EXISTS marts;

-- Daily attendance per shop and shift: the base for everything else
DROP TABLE IF EXISTS marts.daily_attendance CASCADE;
CREATE TABLE marts.daily_attendance AS
SELECT a.date,
       e.shop,
       a.shift_code                                         AS shift,
       COUNT(*)                                             AS scheduled,
       COUNT(*) FILTER (WHERE a.status = 'present')         AS present,
       COUNT(*) FILTER (WHERE a.status = 'sick')            AS sick,
       COUNT(*) FILTER (WHERE a.status = 'unexcused')       AS unexcused,
       COUNT(*) FILTER (WHERE a.status = 'vacation')        AS vacation
FROM staging.attendance a
JOIN staging.employees e USING (employee_id)
GROUP BY a.date, e.shop, a.shift_code;

-- Weekly absence per shop and shift (input for the early warning and the forecast)
DROP TABLE IF EXISTS marts.weekly_absence;
CREATE TABLE marts.weekly_absence AS
SELECT date_trunc('week', date)::date                       AS week_start,
       shop, shift,
       SUM(scheduled)                                       AS scheduled,
       SUM(present)                                         AS present,
       SUM(vacation)                                        AS vacation,
       SUM(sick + unexcused)                                AS absent,
       ROUND(SUM(sick + unexcused)::numeric / NULLIF(SUM(scheduled - vacation), 0), 4) AS absence_rate
FROM marts.daily_attendance
GROUP BY 1, 2, 3;

-- Absence by weekday and by shop/shift (for the "where and when" questions)
DROP TABLE IF EXISTS marts.absence_by_weekday;
CREATE TABLE marts.absence_by_weekday AS
SELECT EXTRACT(ISODOW FROM date)::int                       AS weekday,      -- 1 = Monday
       to_char(date, 'Dy')                                  AS weekday_name,
       ROUND(SUM(sick + unexcused)::numeric / NULLIF(SUM(scheduled - vacation), 0), 4) AS absence_rate
FROM marts.daily_attendance
GROUP BY 1, 2;

DROP TABLE IF EXISTS marts.absence_by_shop_shift;
CREATE TABLE marts.absence_by_shop_shift AS
SELECT shop, shift,
       ROUND(SUM(sick + unexcused)::numeric / NULLIF(SUM(scheduled - vacation), 0), 4) AS absence_rate,
       SUM(scheduled)                                       AS scheduled_days
FROM marts.daily_attendance
GROUP BY 1, 2;

-- Monthly headcount, hires, leavers and attrition per shop
DROP TABLE IF EXISTS marts.monthly_headcount;
CREATE TABLE marts.monthly_headcount AS
WITH months AS (
  SELECT generate_series(date '2025-01-01', date '2025-12-01', interval '1 month')::date AS month_start
)
SELECT m.month_start,
       e.shop,
       COUNT(*) FILTER (WHERE e.hire_date <= (m.month_start + interval '1 month - 1 day')
                          AND (e.termination_date IS NULL
                               OR e.termination_date > (m.month_start + interval '1 month - 1 day')))
                                                            AS headcount_end,
       COUNT(*) FILTER (WHERE date_trunc('month', e.hire_date) = m.month_start)        AS hires,
       COUNT(*) FILTER (WHERE date_trunc('month', e.termination_date) = m.month_start) AS leavers
FROM months m
CROSS JOIN staging.employees e
GROUP BY 1, 2;

-- Early attrition: share of each shop's 2025 hires who left within 90 days
DROP TABLE IF EXISTS marts.early_attrition;
CREATE TABLE marts.early_attrition AS
SELECT shop,
       COUNT(*)                                                                 AS hires_2025,
       COUNT(*) FILTER (WHERE termination_date < hire_date + 90)                AS left_within_90_days,
       ROUND(COUNT(*) FILTER (WHERE termination_date < hire_date + 90)::numeric / COUNT(*), 4)
                                                                                AS early_attrition_rate,
       ROUND(COUNT(*) FILTER (WHERE termination_date < hire_date + 90 AND NOT onboarding_training_completed)::numeric
             / NULLIF(COUNT(*) FILTER (WHERE NOT onboarding_training_completed), 0), 4)
                                                                                AS rate_without_onboarding,
       -- counts behind the onboarding comparison, so the dashboard can show how uncertain it is
       COUNT(*) FILTER (WHERE NOT onboarding_training_completed)                AS hires_without_onboarding,
       COUNT(*) FILTER (WHERE NOT onboarding_training_completed
                          AND termination_date < hire_date + 90)                AS left_without_onboarding
FROM staging.employees
WHERE hire_date >= date '2025-01-01'
  AND hire_date <  date '2025-10-01'          -- only hires with a full 90 days to observe
GROUP BY shop;

-- Time to hire per shop
DROP TABLE IF EXISTS marts.time_to_hire;
CREATE TABLE marts.time_to_hire AS
SELECT shop,
       COUNT(*)                                                                 AS positions_filled,
       percentile_cont(0.5)  WITHIN GROUP (ORDER BY days_to_fill)               AS median_days,
       percentile_cont(0.75) WITHIN GROUP (ORDER BY days_to_fill)               AS p75_days
FROM staging.requisitions
GROUP BY shop;
