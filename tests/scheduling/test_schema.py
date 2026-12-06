import os
import unittest
from datetime import date, datetime, time, timedelta, timezone
from uuid import uuid4

import psycopg
from psycopg.errors import (
    CheckViolation,
    ForeignKeyViolation,
    RestrictViolation,
    UniqueViolation,
)


def connect_to_database():
    host = os.environ.get("TEST_DB_HOST") or os.environ["DB_HOST"]
    port = os.environ.get("TEST_DB_PORT") or os.environ.get("DB_PORT")
    dbname = os.environ.get("TEST_DB_NAME") or os.environ["DB_NAME"]
    user = os.environ.get("TEST_DB_USER") or os.environ["DB_USER"]
    password = os.environ.get("TEST_DB_PASSWORD") or os.environ["DB_PASSWORD"]

    return psycopg.connect(
        host=host,
        port=port,
        dbname=dbname,
        user=user,
        password=password,
    )


class SchedulingSchemaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.connection = connect_to_database()
        cls.connection.autocommit = False

    @classmethod
    def tearDownClass(cls):
        cls.connection.rollback()
        cls.connection.close()

    def setUp(self):
        self.cursor = self.connection.cursor()
        suffix = uuid4().hex[:12]

        self.cursor.execute("""
            INSERT INTO trainers (first_name, last_name, phone)
            VALUES ('Тестовый', 'Тренер', %s)
            RETURNING trainer_id
        """, (f"test-trainer-{suffix}",))
        self.trainer_id = self.cursor.fetchone()[0]

        self.cursor.execute("""
            INSERT INTO activity_types (name)
            VALUES (%s)
            RETURNING activity_type_id
        """, (f"Тестовое занятие {suffix}",))
        self.activity_type_id = self.cursor.fetchone()[0]

        self.cursor.execute("""
            INSERT INTO halls (name, capacity)
            VALUES (%s, 20)
            RETURNING hall_id
        """, (f"Тестовый зал {suffix}",))
        self.hall_id = self.cursor.fetchone()[0]

        start = datetime.combine(
            date.today() + timedelta(days=1),
            time(hour=18),
            tzinfo=timezone.utc,
        )
        self.cursor.execute("""
            INSERT INTO sessions (
                trainer_id, activity_type_id, hall_id,
                start_time, end_time, max_participants
            )
            VALUES (%s, %s, %s, %s, %s, 10)
            RETURNING session_id
        """, (
            self.trainer_id,
            self.activity_type_id,
            self.hall_id,
            start,
            start + timedelta(hours=1),
        ))
        self.session_id = self.cursor.fetchone()[0]

        self.cursor.execute("""
            INSERT INTO clients (first_name, last_name, phone)
            VALUES ('Тестовый', 'Клиент', %s)
            RETURNING client_id
        """, (f"test-client-{suffix}",))
        self.client_id = self.cursor.fetchone()[0]

        self.cursor.execute("""
            INSERT INTO membership_plans (name, price, duration_days, visit_limit)
            VALUES (%s, 1000, 30, 10)
            RETURNING plan_id
        """, (f"Тестовый тариф {suffix}",))
        self.plan_id = self.cursor.fetchone()[0]

        self.cursor.execute("""
            INSERT INTO memberships (
                client_id, plan_id, start_date, end_date,
                purchased_price, granted_visit_limit
            )
            VALUES (%s, %s, %s, %s, 1000, 10)
            RETURNING membership_id
        """, (
            self.client_id,
            self.plan_id,
            date.today(),
            date.today() + timedelta(days=30),
        ))
        self.membership_id = self.cursor.fetchone()[0]

    def tearDown(self):
        self.cursor.close()
        self.connection.rollback()

    def assert_database_error(self, error, query, params=None):
        self.cursor.execute("SAVEPOINT expected_error")
        with self.assertRaises(error):
            self.cursor.execute(query, params)
        self.cursor.execute("ROLLBACK TO SAVEPOINT expected_error")

    def test_scheduling_tables_exist(self):
        self.cursor.execute("""
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public'
        """)
        tables = {row[0] for row in self.cursor.fetchall()}

        self.assertTrue({
            "trainers",
            "activity_types",
            "trainer_activity_types",
            "halls",
            "sessions",
            "bookings",
        }.issubset(tables))

    def test_trainer_activity_link_references_activity_types(self):
        self.cursor.execute("""
            SELECT pg_get_constraintdef(oid)
            FROM pg_constraint
            WHERE conname = 'trainer_activity_types_activity_type_fk'
        """)
        definition = self.cursor.fetchone()[0]

        self.assertIn("REFERENCES activity_types(activity_type_id)", definition)

    def test_session_time_must_be_positive(self):
        start = datetime.combine(
            date.today() + timedelta(days=2),
            time(hour=10),
            tzinfo=timezone.utc,
        )

        self.assert_database_error(CheckViolation, """
            INSERT INTO sessions (
                trainer_id, activity_type_id, hall_id,
                start_time, end_time, max_participants
            )
            VALUES (%s, %s, %s, %s, %s, 5)
        """, (self.trainer_id, self.activity_type_id, self.hall_id, start, start))

    def test_capacity_must_be_positive(self):
        self.assert_database_error(CheckViolation, """
            INSERT INTO halls (name, capacity)
            VALUES (%s, 0)
        """, (f"Нулевой зал {uuid4().hex}",))

        self.assert_database_error(CheckViolation, """
            INSERT INTO sessions (
                trainer_id, activity_type_id, hall_id,
                start_time, end_time, max_participants
            )
            VALUES (%s, %s, %s, now() + interval '1 day',
                    now() + interval '1 day 1 hour', 0)
        """, (self.trainer_id, self.activity_type_id, self.hall_id))

    def test_membership_and_session_pair_is_unique(self):
        self.cursor.execute("""
            INSERT INTO bookings (membership_id, session_id)
            VALUES (%s, %s)
        """, (self.membership_id, self.session_id))

        self.assert_database_error(UniqueViolation, """
            INSERT INTO bookings (membership_id, session_id)
            VALUES (%s, %s)
        """, (self.membership_id, self.session_id))

    def test_booking_references_membership_and_session(self):
        self.assert_database_error(ForeignKeyViolation, """
            INSERT INTO bookings (membership_id, session_id)
            VALUES (9223372036854775807, %s)
        """, (self.session_id,))

        self.assert_database_error(ForeignKeyViolation, """
            INSERT INTO bookings (membership_id, session_id)
            VALUES (%s, 9223372036854775807)
        """, (self.membership_id,))

    def test_hall_with_sessions_prevents_delete(self):
        self.cursor.execute("""
            INSERT INTO bookings (membership_id, session_id)
            VALUES (%s, %s)
        """, (self.membership_id, self.session_id))

        self.assert_database_error(
            RestrictViolation,
            "DELETE FROM halls WHERE hall_id = %s",
            (self.hall_id,),
        )


if __name__ == "__main__":
    unittest.main()
