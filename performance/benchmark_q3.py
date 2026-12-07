import os
from datetime import date
from pathlib import Path

import psycopg
from psycopg import Connection

from app.memberships.reports import MONTHLY_REVENUE


SAMPLE_DATA = """
    SET LOCAL temp_buffers = '64MB';
    SET LOCAL search_path = pg_temp, pg_catalog;

    CREATE TEMP TABLE membership_plans (
        LIKE public.membership_plans INCLUDING CONSTRAINTS,
        PRIMARY KEY (plan_id)
    ) ON COMMIT DROP;
    CREATE TEMP TABLE memberships (
        LIKE public.memberships INCLUDING CONSTRAINTS,
        PRIMARY KEY (membership_id)
    ) ON COMMIT DROP;
    CREATE TEMP TABLE payments (
        LIKE public.payments INCLUDING CONSTRAINTS,
        PRIMARY KEY (payment_id)
    ) ON COMMIT DROP;

    INSERT INTO membership_plans (plan_id, name, price, duration_days, is_active)
    SELECT n, 'Plan ' || n, 2000 + n * 10, 30, true
    FROM generate_series(1, 12) AS n;

    INSERT INTO memberships (membership_id, client_id, plan_id, start_date, end_date, purchased_price, status)
    SELECT n, n, (n - 1) % 12 + 1, DATE '2020-01-01', DATE '2024-12-31', 2000, 'active'
    FROM generate_series(1, 24000) AS n;

    INSERT INTO payments (payment_id, membership_id, amount, payment_date, payment_method, status)
    SELECT n, (n - 1) % 24000 + 1, 1000 + n % 500,
           (TIMESTAMP '2020-01-01' + ((n * 17) % 1827) * INTERVAL '1 day') AT TIME ZONE 'Europe/Moscow',
           'card', CASE WHEN n % 5 = 0 THEN 'failed' ELSE 'succeeded' END
    FROM generate_series(1, 360000) AS n;

    ANALYZE membership_plans;
    ANALYZE memberships;
    ANALYZE payments;
"""

PAYMENTS_INDEX = """
    CREATE INDEX payments_succeeded_date_idx ON pg_temp.payments (payment_date)
    WHERE status = 'succeeded'
"""

PARAMS = {"start_date": date(2024, 5, 1), "end_date": date(2024, 7, 1)}
OUTPUT_DIR = Path(__file__).resolve().parent


def measure(connection: Connection) -> str:
    connection.execute(MONTHLY_REVENUE, PARAMS).fetchall()
    rows = connection.execute("EXPLAIN (ANALYZE, BUFFERS) " + MONTHLY_REVENUE, PARAMS).fetchall()
    return "\n".join(row[0] for row in rows) + "\n"


def main() -> None:
    with psycopg.connect(
        host=os.environ["DB_HOST"],
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        connect_timeout=5,
    ) as connection:
        connection.execute(SAMPLE_DATA)
        before = measure(connection)
        connection.execute(PAYMENTS_INDEX)
        connection.execute("ANALYZE pg_temp.payments")
        after = measure(connection)
        index_bytes, = connection.execute(
            "SELECT pg_relation_size('pg_temp.payments_succeeded_date_idx')"
        ).fetchone()

    for stage, plan in (("before", before), ("after", after)):
        path = OUTPUT_DIR / f"q3_{stage}_index.txt"
        path.write_text(plan, encoding="utf-8")
        print(path.name)
        for line in plan.splitlines():
            if line.startswith("Execution Time:") or " on payments p " in line or "on payments_succeeded_date_idx" in line:
                print(line.strip())
        print(next((line.strip() for line in plan.splitlines() if "Buffers:" in line), ""))
    print(f"Index size: {index_bytes} bytes")


if __name__ == "__main__":
    main()
