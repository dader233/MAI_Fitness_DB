import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta, timezone
from threading import Barrier
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient
from httpx import Response

from app.db import connect
from app.main import app


def connect_to_database() -> psycopg.Connection:
    return psycopg.connect(
        host=os.environ.get("TEST_DB_HOST") or os.environ["DB_HOST"],
        port=os.environ.get("TEST_DB_PORT") or os.environ.get("DB_PORT"),
        dbname=os.environ.get("TEST_DB_NAME") or os.environ["DB_NAME"],
        user=os.environ.get("TEST_DB_USER") or os.environ["DB_USER"],
        password=os.environ.get("TEST_DB_PASSWORD") or os.environ["DB_PASSWORD"],
    )


class VisitsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        suffix = uuid4().hex
        with connect_to_database() as connection:
            self.client_id = connection.execute("""
                INSERT INTO clients (first_name, last_name, phone)
                VALUES ('Тестовый', 'Посетитель', %s) RETURNING client_id
            """, (f"test-a5-{suffix[:20]}",)).fetchone()[0]
            self.plan_id = connection.execute("""
                INSERT INTO membership_plans (name, price, duration_days, visit_limit)
                VALUES (%s, 1000, 3, 10) RETURNING plan_id
            """, (f"Тест A5 {suffix}",)).fetchone()[0]
            self.membership_id, self.start_date, self.end_date = connection.execute("""
                INSERT INTO memberships (client_id, plan_id, start_date, end_date,
                                         purchased_price, granted_visit_limit)
                VALUES (%s, %s, (now() AT TIME ZONE 'Europe/Moscow')::date - 1,
                                (now() AT TIME ZONE 'Europe/Moscow')::date + 1, 1000, 1)
                RETURNING membership_id, start_date, end_date
            """, (self.client_id, self.plan_id)).fetchone()
        self.addCleanup(self.delete_test_data)
        self.body = {"membership_id": self.membership_id}

    def delete_test_data(self) -> None:
        with connect_to_database() as connection:
            connection.execute("DELETE FROM visits WHERE membership_id = %s", (self.membership_id,))
            connection.execute("DELETE FROM memberships WHERE membership_id = %s", (self.membership_id,))
            connection.execute("DELETE FROM membership_audit WHERE membership_id = %s", (self.membership_id,))
            connection.execute("DELETE FROM membership_plans WHERE plan_id = %s", (self.plan_id,))
            connection.execute("DELETE FROM clients WHERE client_id = %s", (self.client_id,))

    def assert_response(self, response: Response, status: int, detail: str | None = None) -> None:
        self.assertEqual(response.status_code, status, response.text)
        if detail is not None:
            self.assertEqual(response.json()["detail"], detail)

    def assert_visit_count(self, total: int, open_visits: int) -> None:
        with connect() as connection:
            counts = connection.execute("""
                SELECT count(*), count(*) FILTER (WHERE check_out IS NULL)
                FROM visits WHERE membership_id = %s
            """, (self.membership_id,)).fetchone()
        self.assertEqual(counts, (total, open_visits))

    def test_expired_membership_is_rejected(self) -> None:
        with connect_to_database() as connection:
            connection.execute("""
                UPDATE memberships SET start_date = %s, end_date = %s WHERE membership_id = %s
            """, (self.start_date, self.start_date, self.membership_id))

        response = self.client.post("/visits/check-in", json=self.body)
        self.assert_response(response, 409, "Дата вне срока действия абонемента")
        self.assert_visit_count(0, 0)

    def test_purchased_limit_is_used_after_checkout(self) -> None:
        check_in = self.client.post("/visits/check-in", json=self.body)
        self.assert_response(check_in, 201)
        self.assertIsNone(check_in.json()["check_out"])
        check_out = self.client.post("/visits/check-out", json=self.body)
        self.assert_response(check_out, 200)
        visit = check_out.json()
        self.assertEqual(visit["visit_id"], check_in.json()["visit_id"])
        self.assertGreaterEqual(datetime.fromisoformat(visit["check_out"]), datetime.fromisoformat(visit["check_in"]))

        response = self.client.post("/visits/check-in", json=self.body)
        self.assert_response(response, 409, "Лимит посещений исчерпан")
        self.assert_visit_count(1, 0)

    def test_second_open_visit_is_rejected(self) -> None:
        with connect_to_database() as connection:
            connection.execute("""
                UPDATE memberships SET granted_visit_limit = NULL WHERE membership_id = %s
            """, (self.membership_id,))

        self.assert_response(self.client.post("/visits/check-in", json=self.body), 201)
        response = self.client.post("/visits/check-in", json=self.body)
        self.assert_response(response, 409, "По абонементу уже есть открытое посещение")
        self.assert_response(self.client.post("/visits/check-out", json=self.body), 200)
        self.assert_response(self.client.post("/visits/check-in", json=self.body), 201)
        self.assert_visit_count(2, 1)

    def test_checkout_without_open_visit_is_rejected(self) -> None:
        self.assert_response(self.client.post("/visits/check-in", json=self.body), 201)
        self.assert_response(self.client.post("/visits/check-out", json=self.body), 200)
        response = self.client.post("/visits/check-out", json=self.body)
        self.assert_response(response, 404, "Открытое посещение не найдено")
        self.assert_visit_count(1, 0)

    def test_function_checks_moscow_dates_and_sqlstates(self) -> None:
        query = "SELECT check_membership_for_session(%s, %s)"
        start = datetime.combine(self.start_date, time(21), timezone.utc) - timedelta(days=1)
        end = datetime.combine(self.end_date, time(21), timezone.utc) - timedelta(microseconds=1)
        with connect() as connection:
            for boundary in (start, end):
                connection.execute(query, (self.membership_id, boundary))

            for membership_id, session_start, sqlstate in (
                (None, start, "22004"),
                (self.membership_id, None, "22004"),
                (-1, start, "P1001"),
                (self.membership_id, start - timedelta(microseconds=1), "P1003"),
                (self.membership_id, end + timedelta(microseconds=1), "P1003"),
            ):
                with self.subTest(sqlstate=sqlstate, session_start=session_start):
                    with self.assertRaises(psycopg.Error) as error, connection.transaction():
                        connection.execute(query, (membership_id, session_start))
                    self.assertEqual(error.exception.sqlstate, sqlstate)

            connection.execute("UPDATE memberships SET status = 'cancelled' WHERE membership_id = %s",
                               (self.membership_id,))
            with self.assertRaises(psycopg.Error) as error, connection.transaction():
                connection.execute(query, (self.membership_id, start))
            self.assertEqual(error.exception.sqlstate, "P1002")

    def test_two_concurrent_check_ins_create_one_visit(self) -> None:
        start = Barrier(2, timeout=5)

        def check_in() -> Response:
            with TestClient(app) as client:
                start.wait()
                return client.post("/visits/check-in", json=self.body)

        with ThreadPoolExecutor(max_workers=2) as executor:
            requests = [executor.submit(check_in) for _ in range(2)]
            responses = sorted((request.result() for request in requests), key=lambda response: response.status_code)

        self.assert_response(responses[0], 201)
        self.assert_response(responses[1], 409, "По абонементу уже есть открытое посещение")
        self.assert_visit_count(1, 1)
