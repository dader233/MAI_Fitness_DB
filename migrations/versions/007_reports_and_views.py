import os

from alembic import op
from psycopg.sql import Identifier


revision = "007_reports_and_views"
down_revision = "006_session_cancellation_audit"


def upgrade():
    op.execute("""
        CREATE VIEW sessions_with_free_places AS
        SELECT
            s.session_id,
            s.trainer_id,
            s.activity_type_id,
            s.hall_id,
            s.start_time,
            s.end_time,
            s.max_participants,
            s.status,
            count(b.booking_id) FILTER (
                WHERE b.status = 'confirmed'
            )::integer AS booked_places,
            s.max_participants - count(b.booking_id) FILTER (
                WHERE b.status = 'confirmed'
            )::integer AS free_places
        FROM sessions AS s
        LEFT JOIN bookings AS b ON b.session_id = s.session_id
        GROUP BY s.session_id
    """)
    op.execute("""
        CREATE MATERIALIZED VIEW hall_weekly_load AS
        WITH session_places AS (
            SELECT
                s.session_id,
                s.hall_id,
                date_trunc(
                    'week',
                    s.start_time AT TIME ZONE 'Europe/Moscow'
                )::date AS week_start,
                s.max_participants,
                count(b.booking_id) FILTER (
                    WHERE b.status = 'confirmed'
                )::integer AS booked_places
            FROM sessions AS s
            LEFT JOIN bookings AS b ON b.session_id = s.session_id
            WHERE s.status IN ('scheduled', 'completed')
            GROUP BY
                s.session_id,
                s.hall_id,
                s.start_time,
                s.max_participants
        ),
        weekly_places AS (
            SELECT
                hall_id,
                week_start,
                sum(max_participants)::bigint AS total_places,
                sum(booked_places)::bigint AS booked_places
            FROM session_places
            GROUP BY hall_id, week_start
        )
        SELECT
            w.hall_id,
            h.name AS hall_name,
            w.week_start,
            w.booked_places,
            w.total_places,
            round(
                w.booked_places::numeric / NULLIF(w.total_places, 0),
                4
            ) AS load_ratio
        FROM weekly_places AS w
        JOIN halls AS h ON h.hall_id = w.hall_id
        WITH DATA
    """)
    op.execute("""
        CREATE UNIQUE INDEX hall_weekly_load_hall_week_uidx
        ON hall_weekly_load (hall_id, week_start)
    """)

    app_user = Identifier(os.environ["APP_DB_USER"]).as_string()
    op.execute(f"""
        GRANT SELECT ON
            sessions_with_free_places,
            hall_weekly_load
        TO {app_user}
    """)
    op.execute(f"GRANT MAINTAIN ON hall_weekly_load TO {app_user}")


def downgrade():
    op.execute("DROP MATERIALIZED VIEW hall_weekly_load")
    op.execute("DROP VIEW sessions_with_free_places")
