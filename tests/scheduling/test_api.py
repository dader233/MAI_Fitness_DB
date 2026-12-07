import os
import unittest
from datetime import date, datetime, time, timedelta, timezone
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient

from app.main import app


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


class SchedulingApiTest(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        suffix = uuid4().hex[:12]
        self.trainer_ids = []
        self.activity_type_ids = []
        self.hall_ids = []
        self.session_ids = []

        response = self.client.post("/scheduling/trainers", json={
            "first_name": "Тестовый",
            "last_name": f"Тренер-{suffix}",
            "phone": f"+7{int(uuid4().int % 10**10):010d}",
            "hire_date": date.today().isoformat(),
            "description": "Для API-теста",
        })
        self.assert_response(response, 201)
        self.trainer_id = response.json()["trainer_id"]
        self.trainer_ids.append(self.trainer_id)

        response = self.client.post("/scheduling/activity-types", json={
            "name": f"Тестовое занятие {suffix}",
            "description": "Для API-теста",
            "difficulty_level": "beginner",
        })
        self.assert_response(response, 201)
        self.activity_type_id = response.json()["activity_type_id"]
        self.activity_type_ids.append(self.activity_type_id)

        response = self.client.post("/scheduling/halls", json={
            "name": f"Тестовый зал {suffix}",
            "capacity": 5,
            "description": "Для API-теста",
        })
        self.assert_response(response, 201)
        self.hall_id = response.json()["hall_id"]
        self.hall_ids.append(self.hall_id)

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
            "max_participants": 4,
        })
        self.assert_response(response, 201)
        self.session_id = response.json()["session_id"]
        self.session_ids.append(self.session_id)

    def tearDown(self):
        with connect_to_database() as connection:
            for session_id in self.session_ids:
                connection.execute(
                    "DELETE FROM sessions WHERE session_id = %s",
                    (session_id,),
                )
            for trainer_id in self.trainer_ids:
                connection.execute(
                    "DELETE FROM trainer_activity_types WHERE trainer_id = %s",
                    (trainer_id,),
                )
            for activity_type_id in self.activity_type_ids:
                connection.execute(
                    "DELETE FROM activity_types WHERE activity_type_id = %s",
                    (activity_type_id,),
                )
            for hall_id in self.hall_ids:
                connection.execute("DELETE FROM halls WHERE hall_id = %s", (hall_id,))
            for trainer_id in self.trainer_ids:
                connection.execute(
                    "DELETE FROM trainers WHERE trainer_id = %s",
                    (trainer_id,),
                )
        self.client.close()

    def assert_response(self, response, status_code):
        self.assertEqual(response.status_code, status_code, response.text)

    def create_activity_type(self):
        response = self.client.post("/scheduling/activity-types", json={
            "name": f"Дополнительное занятие {uuid4().hex}",
            "difficulty_level": "advanced",
        })
        self.assert_response(response, 201)
        activity_type_id = response.json()["activity_type_id"]
        self.activity_type_ids.append(activity_type_id)
        return activity_type_id

    def test_crud_and_trainer_specialties(self):
        response = self.client.get(f"/scheduling/trainers/{self.trainer_id}")
        self.assert_response(response, 200)

        response = self.client.put(f"/scheduling/trainers/{self.trainer_id}", json={
            "first_name": "Изменённый",
            "last_name": response.json()["last_name"],
            "phone": response.json()["phone"],
            "hire_date": response.json()["hire_date"],
            "description": "Описание изменено",
            "is_active": True,
        })
        self.assert_response(response, 200)
        self.assertEqual(response.json()["description"], "Описание изменено")

        response = self.client.get("/scheduling/trainers", params={
            "last_name": response.json()["last_name"],
            "limit": 1,
        })
        self.assert_response(response, 200)
        self.assertEqual(len(response.json()), 1)

        response = self.client.get(
            f"/scheduling/trainers/{self.trainer_id}/activity-types"
        )
        self.assert_response(response, 200)
        self.assertEqual(
            [item["activity_type_id"] for item in response.json()],
            [self.activity_type_id],
        )

        extra_activity_id = self.create_activity_type()
        response = self.client.put(
            f"/scheduling/activity-types/{extra_activity_id}",
            json={
                "name": f"Изменённое занятие {uuid4().hex}",
                "description": "Новое описание",
                "difficulty_level": "advanced",
            },
        )
        self.assert_response(response, 200)
        response = self.client.delete(
            f"/scheduling/activity-types/{extra_activity_id}"
        )
        self.assert_response(response, 204)

        response = self.client.delete(f"/scheduling/trainers/{self.trainer_id}")
        self.assert_response(response, 204)
        response = self.client.get(f"/scheduling/trainers/{self.trainer_id}")
        self.assert_response(response, 200)
        self.assertFalse(response.json()["is_active"])

        response = self.client.put(f"/scheduling/halls/{self.hall_id}", json={
            "name": f"Изменённый зал {uuid4().hex}",
            "capacity": 8,
            "description": "Новая вместимость",
            "is_active": True,
        })
        self.assert_response(response, 200)
        response = self.client.delete(f"/scheduling/halls/{self.hall_id}")
        self.assert_response(response, 204)
        response = self.client.get(f"/scheduling/halls/{self.hall_id}")
        self.assert_response(response, 200)
        self.assertFalse(response.json()["is_active"])

    def test_invalid_trainer_specialization_is_rejected(self):
        other_activity_id = self.create_activity_type()

        response = self.client.post("/scheduling/sessions", json={
            "trainer_id": self.trainer_id,
            "activity_type_id": other_activity_id,
            "hall_id": self.hall_id,
            "start_time": self.start.isoformat(),
            "end_time": (self.start + timedelta(hours=1)).isoformat(),
            "max_participants": 3,
        })
        self.assert_response(response, 422)
        self.assertIn("не проводит", response.json()["detail"])

    def test_session_capacity_cannot_exceed_hall_capacity(self):
        response = self.client.post("/scheduling/sessions", json={
            "trainer_id": self.trainer_id,
            "activity_type_id": self.activity_type_id,
            "hall_id": self.hall_id,
            "start_time": self.start.isoformat(),
            "end_time": (self.start + timedelta(hours=1)).isoformat(),
            "max_participants": 6,
        })
        self.assert_response(response, 422)
        self.assertIn("вместимость", response.json()["detail"])

    def test_schedule_filters_sorting_pagination_and_session_crud(self):
        second_start = self.start + timedelta(hours=2)
        response = self.client.post("/scheduling/sessions", json={
            "trainer_id": self.trainer_id,
            "activity_type_id": self.activity_type_id,
            "hall_id": self.hall_id,
            "start_time": second_start.isoformat(),
            "end_time": (second_start + timedelta(hours=1)).isoformat(),
            "max_participants": 3,
        })
        self.assert_response(response, 201)
        second_session_id = response.json()["session_id"]
        self.session_ids.append(second_session_id)

        response = self.client.get("/scheduling/sessions", params={
            "start_from": (self.start - timedelta(hours=1)).isoformat(),
            "start_to": (second_start + timedelta(hours=1)).isoformat(),
            "trainer_id": self.trainer_id,
            "activity_type_id": self.activity_type_id,
            "sort": "start_time",
            "order": "desc",
            "limit": 1,
            "offset": 0,
        })
        self.assert_response(response, 200)
        self.assertEqual(response.json()[0]["session_id"], second_session_id)

        response = self.client.get(f"/scheduling/sessions/{self.session_id}")
        self.assert_response(response, 200)
        response = self.client.put(f"/scheduling/sessions/{self.session_id}", json={
            "trainer_id": self.trainer_id,
            "activity_type_id": self.activity_type_id,
            "hall_id": self.hall_id,
            "start_time": self.start.isoformat(),
            "end_time": (self.start + timedelta(hours=1)).isoformat(),
            "max_participants": 5,
            "status": "scheduled",
        })
        self.assert_response(response, 200)
        self.assertEqual(response.json()["max_participants"], 5)

        response = self.client.delete(f"/scheduling/sessions/{self.session_id}")
        self.assert_response(response, 204)
        response = self.client.get(f"/scheduling/sessions/{self.session_id}")
        self.assert_response(response, 404)

    def test_openapi_contains_scheduling_operations(self):
        response = self.client.get("/openapi.json")
        self.assert_response(response, 200)
        schema = response.json()
        paths = schema["paths"]

        for path in (
            "/scheduling/trainers",
            "/scheduling/activity-types",
            "/scheduling/halls",
            "/scheduling/sessions",
            "/scheduling/sessions/{session_id}/cancel",
            "/scheduling/bookings",
            "/scheduling/bookings/{booking_id}/cancel",
            "/scheduling/reports/hall-load",
            "/scheduling/reports/hall-load/refresh",
            "/scheduling/reports/trainer-rating",
            "/scheduling/trainers/{trainer_id}/activity-types/{activity_type_id}",
        ):
            self.assertIn(path, paths)

        response = self.client.get("/docs")
        self.assert_response(response, 200)

        tag_names = {tag["name"] for tag in schema["tags"]}
        self.assertTrue({
            "Абонементы",
            "Расписание",
            "Отчёты по абонементам",
        }.issubset(tag_names))
        self.assertEqual(
            paths["/memberships/purchase"]["post"]["tags"],
            ["Абонементы"],
        )
        self.assertEqual(
            paths["/visits/check-in"]["post"]["tags"],
            ["Абонементы"],
        )
        self.assertEqual(
            paths["/scheduling/bookings"]["post"]["tags"],
            ["Расписание"],
        )
        self.assertIn("examples", schema["components"]["schemas"]["PurchaseInput"])
        self.assertIn("examples", schema["components"]["schemas"]["BookingInput"])


if __name__ == "__main__":
    unittest.main()
