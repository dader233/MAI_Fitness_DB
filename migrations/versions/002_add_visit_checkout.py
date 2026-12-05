import os

from alembic import op
from psycopg.sql import Identifier


revision = "002_add_visit_checkout"
down_revision = "001_create_tables"


def upgrade():
    op.execute("""
        ALTER TABLE visits
            ADD COLUMN check_out timestamptz,
            ADD CONSTRAINT visits_checkout_time CHECK (check_out >= check_in)
    """)
    app_user = Identifier(os.environ["APP_DB_USER"]).as_string()
    op.execute(f"GRANT UPDATE (check_out) ON visits TO {app_user}")


def downgrade():
    op.execute("ALTER TABLE visits DROP COLUMN check_out")
