import os
import threading
import unittest
from datetime import date, datetime, time, timedelta, timezone
from uuid import uuid4

import psycopg
from fastapi import HTTPException
from fastapi.testclient import TestClient
from psycopg import sql

from app.main import app
from app.scheduling.bookings import create_booking_record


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


class BookingCreateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with connect_to_database(admin=True) as connection:
            function_exists = connection.execute("""
                SELECT to_regprocedure(
                    'check_membership_for_session(bigint,timestamp with time zone)'
                )
            """).fetchone()[0]
            if function_exists is None:
                connection.execute("""
                    CREATE FUNCTION check_membership_for_session(
                        p_membership_id bigint,
                        p_session_start timestamptz
                    )
                    RETURNS boolean
                    LANGUAGE sql
                    STABLE
                    AS $function$
                        SELECT EXISTS (
                            SELECT 1
                            FROM memberships
                            WHERE membership_id = p_membership_id
                              AND status = 'active'
                              AND (p_session_start AT TIME ZONE 'Europe/Moscow')::date
                                  BETWEEN start_date AND end_date
                        )
                    $function$
                """)

            app_user = (
                os.environ.get("APP_DB_USER")
                or os.environ.get("TEST_DB_USER")
                or os.environ["DB_USER"]
            )
            connection.execute(
                sql.SQL("""
                    GRANT EXECUTE ON FUNCTION
                    check_membership_for_session(bigint, timestamptz)
                    TO {}
                """).format(sql.Identifier(app_user))
            )

    def setUp(self):
        self.client = TestClient(app)
        suffix = uuid4().hex[:12]
        self.trainer_id = None
        self.activity_type_id = None
        self.hall_id = None
        self.session_id = None
        self.client_id = None
        self.plan_id = None
        self.membership_ids = []

        response = self.client.post("/scheduling/trainers", json={
            "first_name": "Тестовый",
            "last_name": f"Тренер-{suffix}",
            "phone": f"+7{int(uuid4().int % 10**10):010d}",
            "hire_date": date.today().isoformat(),
        })
        self.assert_response(response, 201)
        self.trainer_id = response.json()["trainer_id"]

        response = self.client.post("/scheduling/activity-types", json={
            "name": f"Запись {suffix}",
        })
        self.assert_response(response, 201)
        self.activity_type_id = response.json()["activity_type_id"]

        response = self.client.post("/scheduling/halls", json={
            "name": f"Зал для записи {suffix}",
            "capacity": 1,
        })
        self.assert_response(response, 201)
        self.hall_id = response.json()["hall_id"]

        response = self.client.post(
            f"/scheduling/trainers/{self.trainer_id}"
            f"/activity-types/{self.activity_type_id}"
        )
        self.assert_response(response, 204)

        self.start = datetime.combine(
            date.today() + timedelta(days=10),
            time(hour=18),
            tzinfo=timezone.utc,
        )
        response = self.client.post("/scheduling/sessions", json={
            "trainer_id": self.trainer_id,
            "activity_type_id": self.activity_type_id,
            "hall_id": self.hall_id,
            "start_time": self.start.isoformat(),
            "end_time": (self.start + timedelta(hours=1)).isoformat(),
            "max_participants": 1,
        })
        self.assert_response(response, 201)
        self.session_id = response.json()["session_id"]

        with connect_to_database(admin=True) as connection:
            self.client_id = connection.execute("""
                INSERT INTO clients (first_name, last_name, phone)
                VALUES ('Тестовый', 'Клиент', %s)
                RETURNING client_id
            """, (f"+7{int(uuid4().int % 10**10):010d}",)).fetchone()[0]

            self.plan_id = connection.execute("""
                INSERT INTO membership_plans (
                    name, price, duration_days, visit_limit
                )
                VALUES (%s, 1000, 30, 10)
                RETURNING plan_id
            """, (f"Тариф для записи {suffix}",)).fetchone()[0]

            for _ in range(2):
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
                    date.today(),
                    date.today() + timedelta(days=30),
                )).fetchone()[0]
                self.membership_ids.append(membership_id)

    def tearDown(self):
        with connect_to_database(admin=True) as connection:
            for membership_id in self.membership_ids:
                connection.execute(
                    "DELETE FROM bookings WHERE membership_id = %s",
                    (membership_id,),
                )
            if self.membership_ids:
                connection.execute("""
                    DELETE FROM booking_audit
                    WHERE (COALESCE(new_data, old_data) ->> 'membership_id')::bigint
                        = ANY(%s)
                """, (self.membership_ids,))
            if self.session_id is not None:
                connection.execute(
                    "DELETE FROM sessions WHERE session_id = %s",
                    (self.session_id,),
                )
            for membership_id in self.membership_ids:
                connection.execute(
                    "DELETE FROM memberships WHERE membership_id = %s",
                    (membership_id,),
                )
            if self.client_id is not None:
                connection.execute(
                    "DELETE FROM clients WHERE client_id = %s",
                    (self.client_id,),
                )
            if self.plan_id is not None:
                connection.execute(
                    "DELETE FROM membership_plans WHERE plan_id = %s",
                    (self.plan_id,),
                )
            if self.trainer_id is not None:
                connection.execute(
                    "DELETE FROM trainer_activity_types WHERE trainer_id = %s",
                    (self.trainer_id,),
                )
            if self.activity_type_id is not None:
                connection.execute(
                    "DELETE FROM activity_types WHERE activity_type_id = %s",
                    (self.activity_type_id,),
                )
            if self.hall_id is not None:
                connection.execute(
                    "DELETE FROM halls WHERE hall_id = %s",
                    (self.hall_id,),
                )
            if self.trainer_id is not None:
                connection.execute(
                    "DELETE FROM trainers WHERE trainer_id = %s",
                    (self.trainer_id,),
                )
        self.client.close()

    def assert_response(self, response, status_code):
        self.assertEqual(response.status_code, status_code, response.text)

    def test_create_booking(self):
        response = self.client.post("/scheduling/bookings", json={
            "membership_id": self.membership_ids[0],
            "session_id": self.session_id,
        })
        self.assert_response(response, 201)
        booking = response.json()
        self.assertEqual(booking["membership_id"], self.membership_ids[0])
        self.assertEqual(booking["session_id"], self.session_id)
        self.assertEqual(booking["status"], "confirmed")

    def test_duplicate_and_full_session_are_rejected(self):
        self.assert_response(self.client.post("/scheduling/bookings", json={
            "membership_id": self.membership_ids[0],
            "session_id": self.session_id,
        }), 201)

        response = self.client.post("/scheduling/bookings", json={
            "membership_id": self.membership_ids[0],
            "session_id": self.session_id,
        })
        self.assert_response(response, 409)
        self.assertIn("уже записан", response.json()["detail"])

        response = self.client.post("/scheduling/bookings", json={
            "membership_id": self.membership_ids[1],
            "session_id": self.session_id,
        })
        self.assert_response(response, 409)
        self.assertIn("Свободных мест нет", response.json()["detail"])

    def test_unavailable_session_and_invalid_membership_are_rejected(self):
        response = self.client.post("/scheduling/bookings", json={
            "membership_id": self.membership_ids[0],
            "session_id": 9223372036854775807,
        })
        self.assert_response(response, 404)

        response = self.client.post("/scheduling/bookings", json={
            "membership_id": 9223372036854775807,
            "session_id": self.session_id,
        })
        self.assert_response(response, 422)

        with connect_to_database(admin=True) as connection:
            connection.execute("""
                UPDATE sessions SET status = 'cancelled' WHERE session_id = %s
            """, (self.session_id,))

        response = self.client.post("/scheduling/bookings", json={
            "membership_id": self.membership_ids[0],
            "session_id": self.session_id,
        })
        self.assert_response(response, 409)
        self.assertIn("недоступно", response.json()["detail"])

    def test_cancel_releases_seat_and_is_idempotent(self):
        response = self.client.post("/scheduling/bookings", json={
            "membership_id": self.membership_ids[0],
            "session_id": self.session_id,
        })
        self.assert_response(response, 201)
        booking_id = response.json()["booking_id"]

        response = self.client.post(
            f"/scheduling/bookings/{booking_id}/cancel"
        )
        self.assert_response(response, 200)
        self.assertEqual(response.json()["status"], "cancelled")

        response = self.client.post(
            f"/scheduling/bookings/{booking_id}/cancel"
        )
        self.assert_response(response, 200)
        self.assertEqual(response.json()["status"], "cancelled")

        response = self.client.post("/scheduling/bookings", json={
            "membership_id": self.membership_ids[1],
            "session_id": self.session_id,
        })
        self.assert_response(response, 201)

    def test_cancelled_booking_is_reactivated(self):
        response = self.client.post("/scheduling/bookings", json={
            "membership_id": self.membership_ids[0],
            "session_id": self.session_id,
        })
        self.assert_response(response, 201)
        booking_id = response.json()["booking_id"]

        self.assert_response(self.client.post(
            f"/scheduling/bookings/{booking_id}/cancel"
        ), 200)

        response = self.client.post("/scheduling/bookings", json={
            "membership_id": self.membership_ids[0],
            "session_id": self.session_id,
        })
        self.assert_response(response, 201)
        self.assertEqual(response.json()["booking_id"], booking_id)
        self.assertEqual(response.json()["status"], "confirmed")

    def test_cancel_unknown_booking_returns_not_found(self):
        response = self.client.post(
            "/scheduling/bookings/9223372036854775807/cancel"
        )
        self.assert_response(response, 404)
        self.assertIn("не найдена", response.json()["detail"])

    def test_cancel_session_endpoint(self):
        self.assert_response(self.client.post("/scheduling/bookings", json={
            "membership_id": self.membership_ids[0],
            "session_id": self.session_id,
        }), 201)

        response = self.client.post(
            f"/scheduling/sessions/{self.session_id}/cancel"
        )
        self.assert_response(response, 200)
        self.assertEqual(response.json()["status"], "cancelled")

        with connect_to_database(admin=True) as connection:
            statuses = connection.execute("""
                SELECT status
                FROM bookings
                WHERE session_id = %s
                ORDER BY booking_id
            """, (self.session_id,)).fetchall()
        self.assertEqual(
            [status[0] for status in statuses],
            ["cancelled"],
        )

        response = self.client.post(
            f"/scheduling/sessions/{self.session_id}/cancel"
        )
        self.assert_response(response, 200)

        response = self.client.post(
            "/scheduling/sessions/9223372036854775807/cancel"
        )
        self.assert_response(response, 404)

    def test_without_lock_can_overbook(self):
        count_barrier = threading.Barrier(2)
        insert_barrier = threading.Barrier(2)
        results = []
        errors = []

        def book_without_lock(membership_id):
            try:
                with connect_to_database() as connection:
                    occupied = connection.execute("""
                        SELECT count(*)
                        FROM bookings
                        WHERE session_id = %s AND status = 'confirmed'
                    """, (self.session_id,)).fetchone()[0]
                    count_barrier.wait(timeout=5)
                    booking_id = connection.execute("""
                        INSERT INTO bookings (membership_id, session_id)
                        VALUES (%s, %s)
                        RETURNING booking_id
                    """, (membership_id, self.session_id)).fetchone()[0]
                    insert_barrier.wait(timeout=5)
                    results.append((booking_id, occupied))
            except Exception as error:
                errors.append(error)

        threads = [
            threading.Thread(
                target=book_without_lock,
                args=(membership_id,),
            )
            for membership_id in self.membership_ids
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        self.assertEqual(errors, [])
        self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertEqual(len(results), 2)
        self.assertEqual({occupied for _, occupied in results}, {0})

        with connect_to_database(admin=True) as connection:
            occupied = connection.execute("""
                SELECT count(*)
                FROM bookings
                WHERE session_id = %s AND status = 'confirmed'
            """, (self.session_id,)).fetchone()[0]
        self.assertEqual(occupied, 2)

    def test_concurrent_booking_allows_only_one(self):
        start_barrier = threading.Barrier(2)
        results = []
        errors = []

        def book(membership_id):
            try:
                with connect_to_database() as connection:
                    start_barrier.wait(timeout=5)
                    try:
                        booking = create_booking_record(
                            connection,
                            membership_id,
                            self.session_id,
                        )
                    except HTTPException as error:
                        results.append(("error", error.status_code, error.detail))
                        return
                    results.append(("ok", booking["booking_id"]))
            except Exception as error:
                errors.append(error)

        threads = [
            threading.Thread(target=book, args=(membership_id,))
            for membership_id in self.membership_ids
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        self.assertEqual(errors, [])
        self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertEqual(len(results), 2)
        self.assertEqual(
            sorted(result[0] for result in results),
            ["error", "ok"],
        )
        conflict = next(result for result in results if result[0] == "error")
        self.assertEqual(conflict[1], 409)
        self.assertIn("Свободных мест нет", conflict[2])

        with connect_to_database(admin=True) as connection:
            occupied = connection.execute("""
                SELECT count(*)
                FROM bookings
                WHERE session_id = %s AND status = 'confirmed'
            """, (self.session_id,)).fetchone()[0]
        self.assertEqual(occupied, 1)


if __name__ == "__main__":
    unittest.main()
