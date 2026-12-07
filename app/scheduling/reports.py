from datetime import date, datetime

from psycopg.rows import dict_row

from app.db import connect
from app.db.db_types import DbRow


def get_hall_weekly_load(
        week_from: date | None,
        week_to: date | None,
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
        """, {
            "week_from": week_from,
            "week_to": week_to,
        }).fetchall()


def get_trainer_rating(
        start_from: datetime,
        start_to: datetime,
) -> list[DbRow]:
    with connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        return cursor.execute("""
            WITH trainer_bookings AS (
                SELECT
                    t.trainer_id,
                    t.first_name || ' ' || t.last_name AS trainer_name,
                    count(b.booking_id) FILTER (
                        WHERE b.status = 'confirmed'
                    )::integer AS confirmed_bookings
                FROM trainers AS t
                LEFT JOIN sessions AS s
                  ON s.trainer_id = t.trainer_id
                 AND s.start_time >= %(start_from)s
                 AND s.start_time < %(start_to)s
                 AND s.status IN ('scheduled', 'completed')
                LEFT JOIN bookings AS b ON b.session_id = s.session_id
                GROUP BY t.trainer_id, t.first_name, t.last_name
            ),
            ranked_trainers AS (
                SELECT
                    trainer_id,
                    trainer_name,
                    confirmed_bookings,
                    dense_rank() OVER (
                        ORDER BY confirmed_bookings DESC
                    ) AS rating_place
                FROM trainer_bookings
            )
            SELECT *
            FROM ranked_trainers
            ORDER BY rating_place, trainer_name, trainer_id
        """, {
            "start_from": start_from,
            "start_to": start_to,
        }).fetchall()


def refresh_hall_weekly_load() -> None:
    with connect() as connection:
        connection.execute("REFRESH MATERIALIZED VIEW hall_weekly_load")
