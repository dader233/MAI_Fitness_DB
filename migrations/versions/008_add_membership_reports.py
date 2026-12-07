import os

from alembic import op
from psycopg.sql import Identifier


revision = "008_add_membership_reports"
down_revision = "007_reports_and_views"


def upgrade() -> None:
    op.execute("""
        CREATE VIEW membership_visit_balances AS
        SELECT m.membership_id, m.client_id, m.plan_id, m.granted_visit_limit,
               COUNT(v.visit_id) AS used_visits,
               CASE WHEN m.granted_visit_limit IS NOT NULL
                    THEN GREATEST(m.granted_visit_limit - COUNT(v.visit_id), 0)
               END AS remaining_visits
        FROM memberships AS m
        LEFT JOIN visits AS v ON v.membership_id = m.membership_id
        GROUP BY m.membership_id
    """)
    app_user = Identifier(os.environ["APP_DB_USER"]).as_string()
    op.execute(f"GRANT SELECT ON membership_visit_balances TO {app_user}")
    op.execute("""
        CREATE INDEX payments_succeeded_date_idx ON payments (payment_date)
        WHERE status = 'succeeded'
    """)


def downgrade() -> None:
    op.execute("DROP INDEX payments_succeeded_date_idx")
    op.execute("DROP VIEW membership_visit_balances")
