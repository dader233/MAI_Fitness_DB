from datetime import date, datetime

from psycopg.rows import dict_row

from app.db import connect
from app.db.db_types import DbRow
from app.scheduling.sql_queries import Q8_TRAINER_RATING


def get_hall_weekly_load(
        week_from: date | None,
        week_to: date | None,
        limit: int,
        offset: int,
) -> list[DbRow]:
    with connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        return cursor.execute("""
            SELECT
                hall_id,
                hall_name,
                week_start,
                booked_places,
                total_places,
                load_ratio
            FROM hall_weekly_load
            WHERE (%(week_from)s::date IS NULL OR week_start >= %(week_from)s)
              AND (%(week_to)s::date IS NULL OR week_start <= %(week_to)s)
            ORDER BY week_start, hall_name, hall_id
            LIMIT %(limit)s OFFSET %(offset)s
        """, {
            "week_from": week_from,
            "week_to": week_to,
            "limit": limit,
            "offset": offset,
        }).fetchall()


def get_trainer_rating(
        start_from: datetime,
        start_to: datetime,
        limit: int,
        offset: int,
) -> list[DbRow]:
    with connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(Q8_TRAINER_RATING + "LIMIT %(limit)s OFFSET %(offset)s", {
            "start_from": start_from,
            "start_to": start_to,
            "limit": limit,
            "offset": offset,
        }).fetchall()


def refresh_hall_weekly_load() -> None:
    with connect() as connection:
        connection.execute("REFRESH MATERIALIZED VIEW hall_weekly_load")
