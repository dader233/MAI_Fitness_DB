import os

from alembic import op
from psycopg.sql import Identifier


revision = "005_add_membership_check"
down_revision = "004_add_membership_audit"


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION check_membership_for_session(
            membership_id bigint, session_start timestamptz
        ) RETURNS void
        LANGUAGE plpgsql
        STABLE
        AS $$
        DECLARE
            membership_status varchar(30);
            valid_from date;
            valid_until date;
        BEGIN
            IF membership_id IS NULL OR session_start IS NULL THEN
                RAISE EXCEPTION 'Идентификатор абонемента и время начала обязательны'
                    USING ERRCODE = '22004';
            END IF;

            SELECT status, start_date, end_date
            INTO membership_status, valid_from, valid_until
            FROM memberships
            WHERE memberships.membership_id = check_membership_for_session.membership_id;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'Абонемент не найден' USING ERRCODE = 'P1001';
            END IF;

            IF membership_status <> 'active' THEN
                RAISE EXCEPTION 'Абонемент неактивен' USING ERRCODE = 'P1002';
            END IF;

            IF (session_start AT TIME ZONE 'Europe/Moscow')::date NOT BETWEEN valid_from AND valid_until THEN
                RAISE EXCEPTION 'Дата вне срока действия абонемента' USING ERRCODE = 'P1003';
            END IF;
        END;
        $$
    """)
    app_user = Identifier(os.environ["APP_DB_USER"]).as_string()
    op.execute("REVOKE EXECUTE ON FUNCTION check_membership_for_session(bigint, timestamptz) FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION check_membership_for_session(bigint, timestamptz) TO {app_user}")


def downgrade() -> None:
    op.execute("DROP FUNCTION check_membership_for_session(bigint, timestamptz)")
