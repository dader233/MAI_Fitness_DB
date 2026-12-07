from alembic import op


revision = "009_scheduling_report_indexes"
down_revision = "008_add_membership_reports"


def upgrade() -> None:
    op.execute("""
        CREATE INDEX sessions_start_time_idx
        ON sessions (start_time, session_id)
    """)
    op.execute("""
        CREATE INDEX bookings_session_status_idx
        ON bookings (session_id, status)
    """)


def downgrade() -> None:
    op.execute("DROP INDEX bookings_session_status_idx")
    op.execute("DROP INDEX sessions_start_time_idx")
