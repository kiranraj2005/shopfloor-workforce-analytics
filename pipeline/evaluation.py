"""Store evaluation results in the database so the dashboard and README show measured numbers."""
from psycopg2.extras import execute_values


def save_evaluation(conn, component, rows):
    """rows: list of (method, metric, value). Replaces earlier results for this component."""
    with conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS marts.model_evaluation (
                  component TEXT, method TEXT, metric TEXT, value NUMERIC)""")
            cur.execute("DELETE FROM marts.model_evaluation WHERE component = %s", (component,))
            execute_values(cur, "INSERT INTO marts.model_evaluation VALUES %s",
                           [(component, m, k, float(v)) for m, k, v in rows])
