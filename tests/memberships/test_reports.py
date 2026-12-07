import unittest
from uuid import uuid4

from fastapi.testclient import TestClient

from app.db.queries import fetch_all
from app.main import app
from tests.memberships.test_visits import connect_to_database


class ReportsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        suffix = uuid4().hex[:16]
        self.period = {"start_date": "2040-01-01", "end_date": "2040-04-01"}

        with connect_to_database() as connection:
            self.client_ids = [
                connection.execute("""
                    INSERT INTO clients (first_name, last_name, phone)
                    VALUES ('Тестовый', 'Клиент', %s) RETURNING client_id
                """, (f"a6-{suffix}-{number}",)).fetchone()[0]
                for number in range(4)
            ]
            self.plan_ids = [
                connection.execute("""
                    INSERT INTO membership_plans (name, price, duration_days, visit_limit)
                    VALUES (%s, 900, 30, 10) RETURNING plan_id
                """, (f"A6-{suffix}-{number}",)).fetchone()[0]
                for number in range(2)
            ]
            self.membership_ids = [
                connection.execute("""
                    INSERT INTO memberships
                        (client_id, plan_id, start_date, end_date, purchased_price, granted_visit_limit, status)
                    VALUES (%s, %s, %s, %s, 750, %s, %s) RETURNING membership_id
                """, (self.client_ids[client], self.plan_ids[plan], start, end, limit, status)).fetchone()[0]
                for client, plan, start, end, limit, status in (
                    (0, 0, "2040-01-01", "2040-04-01", 3, "active"),
                    (0, 0, "2039-12-01", "2040-01-01", None, "active"),
                    (1, 1, "2040-01-01", "2040-04-01", 1, "cancelled"),
                    (2, 1, "2039-12-01", "2039-12-31", 4, "active"),
                )
            ]
            with connection.cursor() as cursor:
                cursor.executemany("""
                    INSERT INTO payments (membership_id, amount, payment_date, payment_method, status)
                    VALUES (%s, %s, %s, 'card', %s)
                """, [
                    (self.membership_ids[membership], amount, when, status)
                    for membership, amount, when, status in (
                        (0, 500, "2039-12-31 20:59:59+00", "succeeded"),
                        (0, 120, "2039-12-31 21:00:00+00", "succeeded"),
                        (1, 30, "2040-01-10 12:00:00+00", "succeeded"),
                        (0, 900, "2040-02-01 12:00:00+00", "failed"),
                        (0, 800, "2040-02-01 12:00:00+00", "pending"),
                        (0, 700, "2040-02-01 12:00:00+00", "refunded"),
                        (0, 200, "2040-03-31 20:59:59+00", "succeeded"),
                        (0, 600, "2040-03-31 21:00:00+00", "succeeded"),
                        (2, 70, "2040-02-10 12:00:00+00", "succeeded"),
                    )
                ])
                cursor.executemany("""
                    INSERT INTO visits (membership_id, check_in, check_out) VALUES (%s, %s, %s)
                """, [
                    (self.membership_ids[0], "2039-12-31 21:00:00+00", "2039-12-31 22:00:00+00"),
                    (self.membership_ids[1], "2040-03-31 20:59:59+00", None),
                    (self.membership_ids[2], "2040-02-10 12:00:00+00", "2040-02-10 13:00:00+00"),
                    (self.membership_ids[2], "2040-03-31 21:00:00+00", None),
                ])
        self.addCleanup(self.delete_test_data)

    def delete_test_data(self) -> None:
        with connect_to_database() as connection:
            connection.execute("DELETE FROM visits WHERE membership_id = ANY(%s)", (self.membership_ids,))
            connection.execute("DELETE FROM payments WHERE membership_id = ANY(%s)", (self.membership_ids,))
            connection.execute("DELETE FROM memberships WHERE membership_id = ANY(%s)", (self.membership_ids,))
            connection.execute("DELETE FROM membership_audit WHERE membership_id = ANY(%s)", (self.membership_ids,))
            connection.execute("DELETE FROM membership_plans WHERE plan_id = ANY(%s)", (self.plan_ids,))
            connection.execute("DELETE FROM clients WHERE client_id = ANY(%s)", (self.client_ids,))

    def test_q1_current_memberships_on_moscow_date(self) -> None:
        client, cancelled, expired, no_membership = self.client_ids
        starts_today, ends_today, _, expired_membership = self.membership_ids
        for when, expected in (
            ("2039-12-31T20:59:59Z", [(client, ends_today), (cancelled, None),
                                       (expired, expired_membership), (no_membership, None)]),
            ("2039-12-31T21:00:00Z", [(client, starts_today), (client, ends_today), (cancelled, None),
                                       (expired, None), (no_membership, None)]),
            ("2040-01-01T21:00:00Z", [(client, starts_today), (cancelled, None),
                                       (expired, None), (no_membership, None)]),
        ):
            with self.subTest(as_of=when):
                response = self.client.get("/reports/current-memberships", params={"as_of": when})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual([
                    (row["client_id"], row["membership_id"])
                    for row in response.json() if row["client_id"] in self.client_ids
                ], expected)

    def test_q2_memberships_without_visits_in_period(self) -> None:
        for period, expected in (
            (self.period, [self.membership_ids[3]]),
            ({"start_date": "2040-03-31", "end_date": "2040-04-01"},
             [self.membership_ids[0], self.membership_ids[2], self.membership_ids[3]]),
        ):
            with self.subTest(period=period):
                response = self.client.get("/reports/memberships-without-visits", params=period)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual([
                    row["membership_id"] for row in response.json() if row["membership_id"] in self.membership_ids
                ], expected)

    def test_view_counts_open_visit_and_uses_purchased_limit(self) -> None:
        rows = fetch_all("""
            SELECT membership_id, used_visits, remaining_visits FROM membership_visit_balances
            WHERE membership_id = ANY(%s) ORDER BY membership_id
        """, (self.membership_ids,))
        self.assertEqual([(row["used_visits"], row["remaining_visits"]) for row in rows],
                         [(1, 2), (1, None), (2, 0), (0, 4)])

    def test_q3_revenue_by_plan_month_and_payment_status(self) -> None:
        response = self.client.get("/reports/monthly-revenue", params=self.period)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([
            (row["plan_id"], row["month"], row["revenue"], row["previous_revenue"], row["revenue_change"])
            for row in response.json() if row["plan_id"] in self.plan_ids
        ], [
            (self.plan_ids[0], "2040-01-01", "150.00", None, None),
            (self.plan_ids[0], "2040-03-01", "200.00", "150.00", "50.00"),
            (self.plan_ids[1], "2040-02-01", "70.00", None, None),
        ])

    def test_q4_counts_visits_across_memberships_and_excludes_equal_threshold(self) -> None:
        for threshold, expected in (
            (1, [(self.client_ids[0], 2)]),
            (0, [(self.client_ids[0], 2), (self.client_ids[1], 1)]),
        ):
            with self.subTest(min_visits=threshold):
                response = self.client.get("/reports/frequent-clients", params={**self.period, "min_visits": threshold})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual([
                    (row["client_id"], row["visit_count"])
                    for row in response.json() if row["client_id"] in self.client_ids
                ], expected)

    def test_reports_reject_empty_or_reversed_period(self) -> None:
        for end_date in ("2040-01-01", "2039-12-31"):
            for path, params in (
                ("/reports/memberships-without-visits", self.period),
                ("/reports/monthly-revenue", self.period),
                ("/reports/frequent-clients", {**self.period, "min_visits": 1}),
            ):
                with self.subTest(path=path, end_date=end_date):
                    response = self.client.get(path, params={**params, "end_date": end_date})
                    self.assertEqual(response.status_code, 422, response.text)
