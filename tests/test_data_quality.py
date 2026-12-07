"""Data-quality tests on the built database. Run after: generate -> load_raw -> build."""
import pytest

from pipeline.db import get_connection


@pytest.fixture(scope="module")
def q():
    conn = get_connection()
    cur = conn.cursor()

    def query(sql):
        cur.execute(sql)
        return cur.fetchone()[0]

    yield query
    conn.close()


def test_one_record_per_employee_and_day(q):
    assert q("SELECT COUNT(*) - COUNT(DISTINCT (employee_id, date)) FROM staging.attendance") == 0


def test_no_attendance_outside_employment(q):
    assert q("""SELECT COUNT(*) FROM staging.attendance a JOIN staging.employees e USING (employee_id)
                WHERE a.date < e.hire_date OR a.date > COALESCE(e.termination_date, a.date)""") == 0


def test_no_future_dates(q):
    assert q("SELECT COUNT(*) FROM staging.attendance WHERE date > CURRENT_DATE") == 0


def test_hours_are_possible(q):
    assert q("SELECT COUNT(*) FROM staging.attendance WHERE hours_worked < 0 OR hours_worked > 24") == 0


def test_every_record_has_a_shift_and_known_status(q):
    assert q("""SELECT COUNT(*) FROM staging.attendance
                WHERE shift_code IS NULL OR status NOT IN ('present', 'sick', 'vacation', 'unexcused')""") == 0


def test_absence_rates_are_between_0_and_1(q):
    assert q("SELECT COUNT(*) FROM marts.weekly_absence WHERE absence_rate < 0 OR absence_rate > 1") == 0


def test_year_end_headcount_matches_hr_master_data(q):
    marts = q("SELECT SUM(headcount_end) FROM marts.monthly_headcount WHERE month_start = '2025-12-01'")
    master = q("""SELECT COUNT(*) FROM staging.employees
                  WHERE hire_date <= '2025-12-31' AND (termination_date IS NULL OR termination_date > '2025-12-31')""")
    assert marts == master


def test_marts_contain_no_person_level_data(q):
    """Privacy by design: leadership tables are aggregates and never carry an employee ID."""
    assert q("""SELECT COUNT(*) FROM information_schema.columns
                WHERE table_schema = 'marts' AND column_name = 'employee_id'""") == 0
