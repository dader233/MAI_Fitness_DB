import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta, timezone
from threading import Barrier
from uuid import uuid4

import httpx
import psycopg
from psycopg.errors import DivisionByZero


BASE_URL = "http://127.0.0.1:8000"


def require(response: httpx.Response, status_code: int) -> dict | None:
    if response.status_code != status_code:
        raise RuntimeError(
            f"{response.request.method} {response.request.url}: "
            f"ожидался {status_code}, получен {response.status_code}: {response.text}"
        )
    return response.json() if response.content else None


def main() -> None:
    suffix = uuid4().hex[:12]
    tomorrow = datetime.combine(
        date.today() + timedelta(days=2),
        time(hour=18),
        tzinfo=timezone(timedelta(hours=3)),
    )
    with httpx.Client(base_url=BASE_URL, timeout=10) as client:
        client_row = require(client.post("/clients", json={
            "first_name": "Интеграционный",
            "last_name": f"Клиент-{suffix}",
            "phone": f"+7{int(uuid4().int % 10**10):010d}",
            "email": f"b8-{suffix}@example.test",
        }), 201)
        plan = require(client.post("/membership-plans", json={
            "name": f"B8 тариф {suffix}",
            "price": "3000.00",
            "duration_days": 30,
            "visit_limit": 10,
        }), 201)
        memberships = [
            require(client.post("/memberships/purchase", json={
                "client_id": client_row["client_id"],
                "plan_id": plan["plan_id"],
                "payment_method": "card",
            }), 201)["membership"]
            for _ in range(2)
        ]
        trainer = require(client.post("/scheduling/trainers", json={
            "first_name": "Интеграционный",
            "last_name": f"Тренер-{suffix}",
            "phone": f"+7{int(uuid4().int % 10**10):010d}",
        }), 201)
        activity = require(client.post("/scheduling/activity-types", json={
            "name": f"B8 занятие {suffix}",
        }), 201)
        hall = require(client.post("/scheduling/halls", json={
            "name": f"B8 зал {suffix}",
            "capacity": 5,
        }), 201)
        require(client.post(
            f"/scheduling/trainers/{trainer['trainer_id']}"
            f"/activity-types/{activity['activity_type_id']}"
        ), 204)

        sessions = []
        for offset, capacity in enumerate((1, 1, 2)):
            start = tomorrow + timedelta(days=offset)
            sessions.append(require(client.post("/scheduling/sessions", json={
                "trainer_id": trainer["trainer_id"],
                "activity_type_id": activity["activity_type_id"],
                "hall_id": hall["hall_id"],
                "start_time": start.isoformat(),
                "end_time": (start + timedelta(hours=1)).isoformat(),
                "max_participants": capacity,
            }), 201))

        first_booking = require(client.post("/scheduling/bookings", json={
            "membership_id": memberships[0]["membership_id"],
            "session_id": sessions[0]["session_id"],
        }), 201)
        cancelled = require(client.post(
            f"/scheduling/bookings/{first_booking['booking_id']}/cancel"
        ), 200)
        if cancelled["status"] != "cancelled":
            raise RuntimeError("Бронь не перешла в статус cancelled")
        reactivated = require(client.post("/scheduling/bookings", json={
            "membership_id": memberships[0]["membership_id"],
            "session_id": sessions[0]["session_id"],
        }), 201)
        if reactivated["booking_id"] != first_booking["booking_id"]:
            raise RuntimeError("При повторной записи изменился booking_id")

        barrier = Barrier(2, timeout=5)

        def race_booking(membership_id: int) -> tuple[int, str]:
            with httpx.Client(base_url=BASE_URL, timeout=10) as race_client:
                barrier.wait()
                response = race_client.post("/scheduling/bookings", json={
                    "membership_id": membership_id,
                    "session_id": sessions[1]["session_id"],
                })
                detail = response.json().get("detail", "")
                return response.status_code, detail

        with ThreadPoolExecutor(max_workers=2) as executor:
            race = sorted(executor.map(
                race_booking,
                (memberships[0]["membership_id"], memberships[1]["membership_id"]),
            ))
        if [status for status, _ in race] != [201, 409]:
            raise RuntimeError(f"Неожиданный результат гонки: {race}")
        if "Свободных мест нет" not in race[1][1]:
            raise RuntimeError("Второй участник гонки не получил понятный конфликт")

        rollback_booking = require(client.post("/scheduling/bookings", json={
            "membership_id": memberships[0]["membership_id"],
            "session_id": sessions[2]["session_id"],
        }), 201)

    connection_options = {
        "host": os.environ["DB_HOST"],
        "dbname": os.environ["DB_NAME"],
        "user": os.environ["DB_USER"],
        "password": os.environ["DB_PASSWORD"],
    }
    with psycopg.connect(**connection_options) as connection:
        try:
            with connection.transaction():
                connection.execute(
                    "SELECT cancel_session(%s)",
                    (sessions[2]["session_id"],),
                )
                inside = connection.execute("""
                    SELECT
                        (SELECT status FROM sessions WHERE session_id = %s),
                        (SELECT status FROM bookings WHERE booking_id = %s)
                """, (
                    sessions[2]["session_id"],
                    rollback_booking["booking_id"],
                )).fetchone()
                if inside != ("cancelled", "cancelled"):
                    raise RuntimeError(f"Неожиданные статусы до сбоя: {inside}")
                connection.execute("SELECT 1 / 0")
        except DivisionByZero:
            pass

        after_rollback = connection.execute("""
            SELECT
                (SELECT status FROM sessions WHERE session_id = %s),
                (SELECT status FROM bookings WHERE booking_id = %s)
        """, (
            sessions[2]["session_id"],
            rollback_booking["booking_id"],
        )).fetchone()
        if after_rollback != ("scheduled", "confirmed"):
            raise RuntimeError(f"Не выполнен откат: {after_rollback}")

    print(json.dumps({
        "client_id": client_row["client_id"],
        "membership_ids": [
            membership["membership_id"]
            for membership in memberships
        ],
        "session_ids": [session["session_id"] for session in sessions],
        "booking_cancel_reactivate": {
            "booking_id": reactivated["booking_id"],
            "status": reactivated["status"],
        },
        "race": [
            {"status_code": status, "detail": detail}
            for status, detail in race
        ],
        "rollback": {
            "session_status": after_rollback[0],
            "booking_status": after_rollback[1],
        },
        "result": "ok",
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
