import os
import unittest
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient

from app.main import app
from app.scheduling.sql_queries import (
    Q5_SCHEDULE,
    Q6_FREE_SESSIONS,
    Q7_HALL_WEEKLY_LOAD,
    Q8_TRAINER_RATING,
)


def connect_to_database(admin=False):
    host = os.environ.get("TEST_DB_HOST") or os.environ["DB_HOST"]
    port = os.environ.get("TEST_DB_PORT") or os.environ.get("DB_PORT")
    dbname = os.environ.get("TEST_DB_NAME") or os.environ["DB_NAME"]

    if admin:
        user = os.environ.get("TEST_DB_ADMIN_USER") or os.environ["POSTGRES_USER"]
        password = (
            os.environ.get("TEST_DB_ADMIN_PASSWORD")
            or os.environ["POSTGRES_PASSWORD"]
        )
    else:
        user = os.environ.get("TEST_DB_USER") or os.environ["DB_USER"]
        password = os.environ.get("TEST_DB_PASSWORD") or os.environ["DB_PASSWORD"]

    return psycopg.connect(
        host=host,
        port=port,
        dbname=dbname,
        user=user,
        password=password,
    )


class SchedulingReportsTest(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        suffix = uuid4().hex[:12]
        self.trainer_ids = []
        self.hall_ids = []
        self.session_ids = []
        self.client_ids = []
        self.plan_ids = []
        self.membership_ids = []
        self.booking_ids = []

        today = date.today()
        self.week_start = today - timedelta(days=today.weekday())
        self.next_week = self.week_start + timedelta(days=7)
        self.period_start = datetime.combine(
            self.week_start,
            time(hour=0),
            tzinfo=timezone.utc,
        )
        self.period_end = self.period_start + timedelta(days=14)

        with connect_to_database(admin=True) as connection:
            trainer_ids = [
                connection.execute("""
                    INSERT INTO trainers (first_name, last_name, phone)
                    VALUES (%s, %s, %s)
                    RETURNING trainer_id
                """, (
                    first_name,
                    f"Тренер-{suffix}",
                    f"+7{int(uuid4().int % 10**10):010d}",
                )).fetchone()[0]
                for first_name in ("Анна", "Борис")
            ]
            self.trainer_ids.extend(trainer_ids)

            self.activity_type_id = connection.execute("""
                INSERT INTO activity_types (name)
                VALUES (%s)
                RETURNING activity_type_id
            """, (f"Отчётное занятие {suffix}",)).fetchone()[0]

            hall_ids = [
                connection.execute("""
                    INSERT INTO halls (name, capacity)
                    VALUES (%s, 10)
                    RETURNING hall_id
                """, (f"Отчётный зал {letter} {suffix}",)).fetchone()[0]
                for letter in ("А", "Б")
            ]
            self.hall_ids.extend(hall_ids)

            self.client_id = connection.execute("""
                INSERT INTO clients (first_name, last_name, phone)
                VALUES ('Отчётный', 'Клиент', %s)
                RETURNING client_id
            """, (f"+7{int(uuid4().int % 10**10):010d}",)).fetchone()[0]
            self.client_ids.append(self.client_id)

            self.plan_id = connection.execute("""
                INSERT INTO membership_plans (
                    name, price, duration_days, visit_limit
                )
                VALUES (%s, 1000, 30, 10)
                RETURNING plan_id
            """, (f"Отчётный тариф {suffix}",)).fetchone()[0]
            self.plan_ids.append(self.plan_id)

            for _ in range(4):
                membership_id = connection.execute("""
                    INSERT INTO memberships (
                        client_id, plan_id, start_date, end_date,
                        purchased_price, granted_visit_limit
                    )
                    VALUES (%s, %s, %s, %s, 1000, 10)
                    RETURNING membership_id
                """, (
                    self.client_id,
                    self.plan_id,
                    self.week_start,
                    self.next_week + timedelta(days=30),
                )).fetchone()[0]
                self.membership_ids.append(membership_id)

            session_rows = (
                (
                    trainer_ids[0],
                    self.activity_type_id,
                    hall_ids[0],
                    datetime.combine(
                        self.week_start,
                        time(hour=10),
                        tzinfo=timezone.utc,
                    ),
                    2,
                ),
                (
                    trainer_ids[1],
                    self.activity_type_id,
                    hall_ids[0],
                    datetime.combine(
                        self.week_start + timedelta(days=1),
                        time(hour=10),
                        tzinfo=timezone.utc,
                    ),
                    2,
                ),
                (
                    trainer_ids[0],
                    self.activity_type_id,
                    hall_ids[1],
                    datetime.combine(
                        self.next_week,
                        time(hour=10),
                        tzinfo=timezone.utc,
                    ),
                    2,
                ),
            )
            for trainer_id, activity_type_id, hall_id, start_time, capacity in session_rows:
                session_id = connection.execute("""
                    INSERT INTO sessions (
                        trainer_id, activity_type_id, hall_id,
                        start_time, end_time, max_participants
                    )
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING session_id
                """, (
                    trainer_id,
                    activity_type_id,
                    hall_id,
                    start_time,
                    start_time + timedelta(hours=1),
                    capacity,
                )).fetchone()[0]
                self.session_ids.append(session_id)

            booking_rows = (
                (self.membership_ids[0], self.session_ids[0], "confirmed"),
                (self.membership_ids[1], self.session_ids[0], "cancelled"),
                (self.membership_ids[2], self.session_ids[1], "confirmed"),
                (self.membership_ids[3], self.session_ids[1], "confirmed"),
            )
            for membership_id, session_id, status in booking_rows:
                booking_id = connection.execute("""
                    INSERT INTO bookings (membership_id, session_id, status)
                    VALUES (%s, %s, %s)
                    RETURNING booking_id
                """, (membership_id, session_id, status)).fetchone()[0]
                self.booking_ids.append(booking_id)

            connection.execute("REFRESH MATERIALIZED VIEW hall_weekly_load")

    def tearDown(self):
        with connect_to_database(admin=True) as connection:
            for session_id in self.session_ids:
                connection.execute(
                    "DELETE FROM bookings WHERE session_id = %s",
                    (session_id,),
                )
            if self.membership_ids:
                connection.execute("""
                    DELETE FROM booking_audit
                    WHERE (COALESCE(new_data, old_data) ->> 'membership_id')::bigint
                        = ANY(%s)
                """, (self.membership_ids,))
            for session_id in self.session_ids:
                connection.execute(
                    "DELETE FROM sessions WHERE session_id = %s",
                    (session_id,),
                )
            for membership_id in self.membership_ids:
                connection.execute(
                    "DELETE FROM memberships WHERE membership_id = %s",
                    (membership_id,),
                )
            for client_id in self.client_ids:
                connection.execute(
                    "DELETE FROM clients WHERE client_id = %s",
                    (client_id,),
                )
            for plan_id in self.plan_ids:
                connection.execute(
                    "DELETE FROM membership_plans WHERE plan_id = %s",
                    (plan_id,),
                )
            for trainer_id in self.trainer_ids:
                connection.execute(
                    "DELETE FROM trainer_activity_types WHERE trainer_id = %s",
                    (trainer_id,),
                )
            if getattr(self, "activity_type_id", None) is not None:
                connection.execute(
                    "DELETE FROM activity_types WHERE activity_type_id = %s",
                    (self.activity_type_id,),
                )
            for hall_id in self.hall_ids:
                connection.execute(
                    "DELETE FROM halls WHERE hall_id = %s",
                    (hall_id,),
                )
            for trainer_id in self.trainer_ids:
                connection.execute(
                    "DELETE FROM trainers WHERE trainer_id = %s",
                    (trainer_id,),
                )
            connection.execute("REFRESH MATERIALIZED VIEW hall_weekly_load")
        self.client.close()

    def assert_response(self, response, status_code):
        self.assertEqual(response.status_code, status_code, response.text)

    def run_query(self, query, params):
        with connect_to_database() as connection:
            return connection.execute(query, params).fetchall()

    def test_sql_queries_on_fixed_data(self):
        with connect_to_database() as connection:
            free_places = connection.execute("""
                SELECT session_id, booked_places, free_places
                FROM sessions_with_free_places
                WHERE session_id = ANY(%s)
                ORDER BY session_id
            """, (self.session_ids,)).fetchall()
        free_places_by_session = {
            row[0]: (row[1], row[2])
            for row in free_places
        }
        self.assertEqual(free_places_by_session[self.session_ids[0]], (1, 1))
        self.assertEqual(free_places_by_session[self.session_ids[1]], (2, 0))
        self.assertEqual(free_places_by_session[self.session_ids[2]], (0, 2))

        schedule = self.run_query(Q5_SCHEDULE, {
            "start_from": self.period_start,
            "start_to": self.period_end,
            "trainer_id": None,
            "activity_type_id": None,
            "hall_id": None,
        })
        self.assertEqual(
            {
                row[0]
                for row in schedule
                if row[0] in self.session_ids
            },
            set(self.session_ids),
        )

        free_sessions = self.run_query(Q6_FREE_SESSIONS, {
            "start_from": self.period_start,
            "start_to": self.period_end,
        })
        self.assertEqual(
            {
                row[0]
                for row in free_sessions
                if row[0] in self.session_ids
            },
            {self.session_ids[0], self.session_ids[2]},
        )

        hall_load = self.run_query(Q7_HALL_WEEKLY_LOAD, {
            "start_from": self.period_start,
            "start_to": self.period_end,
        })
        load_by_hall = {row[0]: row for row in hall_load}
        self.assertEqual(load_by_hall[self.hall_ids[0]][3], 3)
        self.assertEqual(load_by_hall[self.hall_ids[0]][4], 4)
        self.assertEqual(load_by_hall[self.hall_ids[0]][5], Decimal("0.7500"))
        self.assertEqual(load_by_hall[self.hall_ids[1]][3], 0)
        self.assertEqual(load_by_hall[self.hall_ids[1]][4], 2)
        self.assertEqual(load_by_hall[self.hall_ids[1]][5], Decimal("0.0000"))

        rating = self.run_query(Q8_TRAINER_RATING, {
            "start_from": self.period_start,
            "start_to": self.period_end,
        })
        rating_by_trainer = {row[0]: row for row in rating}
        self.assertEqual(rating_by_trainer[self.trainer_ids[1]][2], 2)
        self.assertEqual(rating_by_trainer[self.trainer_ids[0]][2], 1)
        self.assertLess(
            rating_by_trainer[self.trainer_ids[1]][3],
            rating_by_trainer[self.trainer_ids[0]][3],
        )

    def test_report_api_and_materialized_view_refresh(self):
        response = self.client.get("/scheduling/reports/hall-load", params={
            "week_from": self.week_start.isoformat(),
            "week_to": self.week_start.isoformat(),
        })
        self.assert_response(response, 200)
        report_by_hall = {
            row["hall_id"]: row
            for row in response.json()
        }
        self.assertIn(self.hall_ids[0], report_by_hall)
        self.assertEqual(
            Decimal(report_by_hall[self.hall_ids[0]]["load_ratio"]),
            Decimal("0.7500"),
        )

        response = self.client.get("/scheduling/reports/trainer-rating", params={
            "start_from": self.period_start.isoformat(),
            "start_to": self.period_end.isoformat(),
        })
        self.assert_response(response, 200)
        rating_by_trainer = {
            row["trainer_id"]: row
            for row in response.json()
        }
        self.assertLess(
            rating_by_trainer[self.trainer_ids[1]]["rating_place"],
            rating_by_trainer[self.trainer_ids[0]]["rating_place"],
        )

        with connect_to_database(admin=True) as connection:
            connection.execute("""
                UPDATE bookings
                SET status = 'cancelled'
                WHERE booking_id = %s
            """, (self.booking_ids[0],))

        response = self.client.get("/scheduling/reports/hall-load", params={
            "week_from": self.week_start.isoformat(),
            "week_to": self.week_start.isoformat(),
        })
        self.assert_response(response, 200)
        report_by_hall = {
            row["hall_id"]: row
            for row in response.json()
        }
        self.assertEqual(
            Decimal(report_by_hall[self.hall_ids[0]]["load_ratio"]),
            Decimal("0.7500"),
        )

        response = self.client.post("/scheduling/reports/hall-load/refresh")
        self.assert_response(response, 200)
        self.assertEqual(response.json()["status"], "refreshed")

        response = self.client.get("/scheduling/reports/hall-load", params={
            "week_from": self.week_start.isoformat(),
            "week_to": self.week_start.isoformat(),
        })
        self.assert_response(response, 200)
        report_by_hall = {
            row["hall_id"]: row
            for row in response.json()
        }
        self.assertEqual(
            Decimal(report_by_hall[self.hall_ids[0]]["load_ratio"]),
            Decimal("0.5000"),
        )


if __name__ == "__main__":
    unittest.main()
