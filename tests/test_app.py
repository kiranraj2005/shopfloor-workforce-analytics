"""Smoke test: the dashboard runs end to end on the exported data without raising an error."""
from streamlit.testing.v1 import AppTest


def test_dashboard_runs_without_errors():
    at = AppTest.from_file("../app/app.py").run(timeout=60)
    assert not at.exception
    assert at.title[0].value == "Shopfloor Workforce Pulse"
