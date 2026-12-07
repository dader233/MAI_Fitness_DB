import argparse
import os
import re
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import psycopg

from app.memberships.reports import MONTHLY_REVENUE


ROOT = Path(__file__).resolve().parents[1]
PLAN_DIR = ROOT / "performance" / "plans"
COMPARISON_PATH = ROOT / "performance" / "performance_comparison.md"
Q5_QUERY = (ROOT / "sql" / "scheduling" / "q5_schedule.sql").read_text(encoding="utf-8")
Q7_QUERY = (ROOT / "sql" / "scheduling" / "q7_hall_weekly_load.sql").read_text(encoding="utf-8")
INDEXES = {
    "payments_succeeded_date_idx": """
        CREATE INDEX payments_succeeded_date_idx
        ON payments (payment_date)
        WHERE status = 'succeeded'
    """,
    "sessions_start_time_idx": """
        CREATE INDEX sessions_start_time_idx
        ON sessions (start_time, session_id)
    """,
    "bookings_session_status_idx": """
        CREATE INDEX bookings_session_status_idx
        ON bookings (session_id, status)
    """,
}


def measure(connection, query: str, params: dict) -> str:
    rows = connection.execute(
        "EXPLAIN (ANALYZE, BUFFERS) " + query,
        params,
    ).fetchall()
    return "\n".join(row[0] for row in rows) + "\n"


def execution_ms(plan: str) -> float:
    match = re.search(r"Execution Time: ([0-9.]+) ms", plan)
    return float(match.group(1)) if match else 0.0


def buffer_summary(plan: str) -> str:
    match = re.search(
        r"Buffers: shared hit=(\d+)(?: read=(\d+))?",
        plan,
    )
    if match is None:
        return "hit=0 read=0"
    return f"hit={match.group(1)} read={match.group(2) or 0}"


def plan_summary(plan: str) -> str:
    features = []
    for name in (
        "Index Only Scan",
        "Index Scan",
        "Bitmap Heap Scan",
        "Bitmap Index Scan",
        "Seq Scan",
        "Hash Join",
        "Nested Loop",
        "HashAggregate",
        "GroupAggregate",
    ):
        if name in plan:
            features.append(name)
    return ", ".join(features) or "scan"


def save_plan(name: str, plan: str) -> None:
    PLAN_DIR.mkdir(parents=True, exist_ok=True)
    (PLAN_DIR / f"{name}.txt").write_text(plan, encoding="utf-8")


def index_sizes(connection) -> dict[str, int]:
    result = {}
    for index_name in INDEXES:
        result[index_name] = connection.execute(
            "SELECT pg_relation_size(%s)",
            (f"public.{index_name}",),
        ).fetchone()[0]
    return result


def format_table(measurements: dict[str, dict[str, str]], sizes: dict[str, int]) -> str:
    rows = (
        ("Q3", "payments_succeeded_date_idx", "payments_succeeded_date_idx"),
        ("Q5", "sessions_start_time_idx", "sessions_start_time_idx"),
        (
            "Q7",
            "sessions_start_time_idx,bookings_session_status_idx",
            "sessions_start_time_idx + bookings_session_status_idx",
        ),
    )
    lines = [
        "# Сравнение производительности Q3, Q5 и Q7",
        "",
        "Замеры выполнены через `EXPLAIN (ANALYZE, BUFFERS)` на одном наборе данных",
        "после `ANALYZE` всех участвующих таблиц.",
        "Q5 и Q7 используют последние 90 дней набора, Q3 — последние 180 дней.",
        "",
        "| Запрос | Индекс | До индекса, мс | После индекса, мс | Ускорение | План до | План после | Буферы до | Буферы после | Размер индекса |",
        "| --- | --- | ---: | ---: | ---: | --- | --- | --- | --- | ---: |",
    ]
    for query, size_indexes, label in rows:
        before = execution_ms(measurements[query]["before"])
        after = execution_ms(measurements[query]["after"])
        speedup = before / after if after else 0
        size = sum(
            sizes[name.strip()]
            for name in size_indexes.split(",")
        )
        lines.append(
            f"| {query} | `{label}` | {before:.3f} | {after:.3f} | "
            f"{speedup:.2f}x | {plan_summary(measurements[query]['before'])} | "
            f"{plan_summary(measurements[query]['after'])} | "
            f"{buffer_summary(measurements[query]['before'])} | "
            f"{buffer_summary(measurements[query]['after'])} | {size} байт |"
        )
    lines.extend((
        "",
        "Цена индекса для записи оценивается по суммарному размеру созданных",
        "индексов: PostgreSQL должен обновлять их при вставке, изменении и удалении",
        "строк. Полные планы сохранены в `performance/plans/`.",
        "",
    ))
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Сравнение Q3, Q5 и Q7 до и после создания индексов"
    )
    parser.add_argument(
        "--anchor-date",
        type=date.fromisoformat,
        default=date(2026, 12, 7),
    )
    args = parser.parse_args()
    tz = timezone(timedelta(hours=3))
    start = datetime.combine(
        args.anchor_date - timedelta(days=90),
        time(hour=0),
        tzinfo=tz,
    )
    end = datetime.combine(
        args.anchor_date + timedelta(days=1),
        time(hour=0),
        tzinfo=tz,
    )
    params = {"start_from": start, "start_to": end}
    revenue_params = {
        "start_date": args.anchor_date - timedelta(days=180),
        "end_date": args.anchor_date + timedelta(days=1),
    }

    with psycopg.connect(
        host=os.environ["DB_HOST"],
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        connect_timeout=5,
    ) as connection:
        for index_name in INDEXES:
            connection.execute(f"DROP INDEX IF EXISTS {index_name}")
        connection.execute("""
            ANALYZE membership_plans;
            ANALYZE memberships;
            ANALYZE payments;
            ANALYZE trainers;
            ANALYZE halls;
            ANALYZE sessions;
            ANALYZE bookings;
        """)

        measurements = {
            query: {
                "before": measure(connection, sql, query_params),
            }
            for query, sql, query_params in (
                ("Q3", MONTHLY_REVENUE, revenue_params),
                ("Q5", Q5_QUERY, {
                    **params,
                    "trainer_id": None,
                    "activity_type_id": None,
                    "hall_id": None,
                }),
                ("Q7", Q7_QUERY, params),
            )
        }

        for command in INDEXES.values():
            connection.execute(command)
        connection.execute("""
            ANALYZE payments;
            ANALYZE sessions;
            ANALYZE bookings;
        """)

        for query, sql, query_params in (
            ("Q3", MONTHLY_REVENUE, revenue_params),
            ("Q5", Q5_QUERY, {
                **params,
                "trainer_id": None,
                "activity_type_id": None,
                "hall_id": None,
            }),
            ("Q7", Q7_QUERY, params),
        ):
            measurements[query]["after"] = measure(
                connection,
                sql,
                query_params,
            )

        sizes = index_sizes(connection)

    for query in ("Q3", "Q5", "Q7"):
        for stage in ("before", "after"):
            save_plan(f"{query.lower()}_{stage}_index", measurements[query][stage])
    COMPARISON_PATH.write_text(
        format_table(measurements, sizes),
        encoding="utf-8",
    )
    print(COMPARISON_PATH)


if __name__ == "__main__":
    main()
