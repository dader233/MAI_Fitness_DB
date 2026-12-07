from datetime import date, datetime, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException

from app.api_errors import CONFLICT, NOT_FOUND
from app.api_types import Limit, Offset, Order, RecordId, Search
from app.db import connect
from app.db.db_types import DbRow
from app.db.queries import fetch_all, fetch_page, fetch_record, fetch_one
from app.scheduling.bookings import (
    cancel_booking_record,
    cancel_session_record,
    create_booking_record,
)
from app.scheduling.reports import (
    get_hall_weekly_load,
    get_trainer_rating,
    refresh_hall_weekly_load,
)
from app.scheduling.schemas import (
    ActivityType,
    ActivityTypeInput,
    Booking,
    BookingInput,
    Hall,
    HallInput,
    HallWeeklyLoad,
    Session,
    SessionInput,
    Trainer,
    TrainerInput,
    TrainerRating,
)

router = APIRouter(prefix="/scheduling")


def validate_session_data(body: SessionInput) -> None:
    hall = fetch_one(
        "SELECT capacity, is_active FROM halls WHERE hall_id = %s",
        (body.hall_id,),
    )
    if hall is None:
        raise HTTPException(status_code=404, detail="Зал не найден")
    if not hall["is_active"]:
        raise HTTPException(status_code=422, detail="Зал неактивен")
    if body.max_participants > hall["capacity"]:
        raise HTTPException(
            status_code=422,
            detail="Лимит участников превышает вместимость зала",
        )

    specialty = fetch_one("""
        SELECT 1
        FROM trainer_activity_types AS tat
        JOIN trainers AS t ON t.trainer_id = tat.trainer_id
        WHERE tat.trainer_id = %s
          AND tat.activity_type_id = %s
          AND t.is_active
    """, (body.trainer_id, body.activity_type_id))
    if specialty is None:
        raise HTTPException(
            status_code=422,
            detail="Тренер не проводит выбранный вид занятия или неактивен",
        )


@router.post(
    "/trainers",
    response_model=Trainer,
    status_code=201,
    responses=CONFLICT,
    tags=["Расписание"],
)
def create_trainer(body: TrainerInput) -> DbRow:
    return fetch_record("""
        INSERT INTO trainers (
            first_name, last_name, phone, hire_date, description, is_active
        )
        VALUES (
            %(first_name)s, %(last_name)s, %(phone)s,
            %(hire_date)s, %(description)s, %(is_active)s
        )
        RETURNING *
    """, body.model_dump())


@router.get("/trainers", response_model=list[Trainer], tags=["Расписание"])
def list_trainers(
        last_name: Search | None = None,
        is_active: bool | None = None,
        sort: Literal["trainer_id", "first_name", "last_name", "hire_date"] = "trainer_id",
        order: Order = "asc",
        limit: Limit = 20,
        offset: Offset = 0,
) -> list[DbRow]:
    return fetch_page("""
        SELECT * FROM trainers
        WHERE (%(last_name)s::text IS NULL
               OR last_name ILIKE '%%' || %(last_name)s || '%%')
          AND (%(is_active)s::boolean IS NULL OR is_active = %(is_active)s)
        ORDER BY {sort} {direction}, {key} ASC
        LIMIT %(limit)s OFFSET %(offset)s
    """, {"last_name": last_name, "is_active": is_active},
        sort, order, "trainer_id", limit, offset)


@router.get(
    "/trainers/{trainer_id}",
    response_model=Trainer,
    responses=NOT_FOUND,
    tags=["Расписание"],
)
def get_trainer(trainer_id: RecordId) -> DbRow:
    return fetch_record(
        "SELECT * FROM trainers WHERE trainer_id = %s",
        (trainer_id,),
    )


@router.put(
    "/trainers/{trainer_id}",
    response_model=Trainer,
    responses={**NOT_FOUND, **CONFLICT},
    tags=["Расписание"],
)
def update_trainer(trainer_id: RecordId, body: TrainerInput) -> DbRow:
    return fetch_record("""
        UPDATE trainers
        SET first_name = %(first_name)s, last_name = %(last_name)s,
            phone = %(phone)s, hire_date = %(hire_date)s,
            description = %(description)s, is_active = %(is_active)s
        WHERE trainer_id = %(trainer_id)s
        RETURNING *
    """, {**body.model_dump(), "trainer_id": trainer_id})


@router.delete(
    "/trainers/{trainer_id}",
    status_code=204,
    responses=NOT_FOUND,
    description="Деактивировать тренера с сохранением истории занятий.",
    tags=["Расписание"],
)
def deactivate_trainer(trainer_id: RecordId) -> None:
    fetch_record("""
        UPDATE trainers SET is_active = false
        WHERE trainer_id = %s
        RETURNING trainer_id
    """, (trainer_id,))


@router.get(
    "/trainers/{trainer_id}/activity-types",
    response_model=list[ActivityType],
    responses=NOT_FOUND,
    tags=["Расписание"],
)
def list_trainer_activity_types(trainer_id: RecordId) -> list[DbRow]:
    fetch_record(
        "SELECT trainer_id FROM trainers WHERE trainer_id = %s",
        (trainer_id,),
        "Тренер не найден",
    )
    return fetch_all("""
        SELECT a.*
        FROM activity_types AS a
        JOIN trainer_activity_types AS tat
          ON tat.activity_type_id = a.activity_type_id
        WHERE tat.trainer_id = %s
        ORDER BY a.name, a.activity_type_id
    """, (trainer_id,))


@router.post(
    "/trainers/{trainer_id}/activity-types/{activity_type_id}",
    status_code=204,
    responses=NOT_FOUND,
    description="Добавить вид занятия в специализацию тренера.",
    tags=["Расписание"],
)
def add_trainer_activity_type(
        trainer_id: RecordId,
        activity_type_id: RecordId,
) -> None:
    fetch_record("""
        INSERT INTO trainer_activity_types (trainer_id, activity_type_id)
        SELECT t.trainer_id, a.activity_type_id
        FROM trainers AS t
        CROSS JOIN activity_types AS a
        WHERE t.trainer_id = %(trainer_id)s
          AND a.activity_type_id = %(activity_type_id)s
        RETURNING trainer_id
    """, {"trainer_id": trainer_id, "activity_type_id": activity_type_id},
        "Тренер или вид занятия не найден")


@router.delete(
    "/trainers/{trainer_id}/activity-types/{activity_type_id}",
    status_code=204,
    responses=NOT_FOUND,
    description="Удалить вид занятия из специализации тренера.",
    tags=["Расписание"],
)
def remove_trainer_activity_type(
        trainer_id: RecordId,
        activity_type_id: RecordId,
) -> None:
    fetch_record("""
        DELETE FROM trainer_activity_types
        WHERE trainer_id = %s AND activity_type_id = %s
        RETURNING trainer_id
    """, (trainer_id, activity_type_id), "Специализация не найдена")


@router.post(
    "/activity-types",
    response_model=ActivityType,
    status_code=201,
    responses=CONFLICT,
    tags=["Расписание"],
)
def create_activity_type(body: ActivityTypeInput) -> DbRow:
    return fetch_record("""
        INSERT INTO activity_types (name, description, difficulty_level)
        VALUES (%(name)s, %(description)s, %(difficulty_level)s)
        RETURNING *
    """, body.model_dump())


@router.get(
    "/activity-types",
    response_model=list[ActivityType],
    tags=["Расписание"],
)
def list_activity_types(
        name: Search | None = None,
        difficulty_level: Search | None = None,
        sort: Literal["activity_type_id", "name", "difficulty_level"] = "activity_type_id",
        order: Order = "asc",
        limit: Limit = 20,
        offset: Offset = 0,
) -> list[DbRow]:
    return fetch_page("""
        SELECT * FROM activity_types
        WHERE (%(name)s::text IS NULL
               OR name ILIKE '%%' || %(name)s || '%%')
          AND (%(difficulty_level)s::text IS NULL
               OR lower(difficulty_level) = lower(%(difficulty_level)s))
        ORDER BY {sort} {direction}, {key} ASC
        LIMIT %(limit)s OFFSET %(offset)s
    """, {"name": name, "difficulty_level": difficulty_level},
        sort, order, "activity_type_id", limit, offset)


@router.get(
    "/activity-types/{activity_type_id}",
    response_model=ActivityType,
    responses=NOT_FOUND,
    tags=["Расписание"],
)
def get_activity_type(activity_type_id: RecordId) -> DbRow:
    return fetch_record(
        "SELECT * FROM activity_types WHERE activity_type_id = %s",
        (activity_type_id,),
    )


@router.put(
    "/activity-types/{activity_type_id}",
    response_model=ActivityType,
    responses={**NOT_FOUND, **CONFLICT},
    tags=["Расписание"],
)
def update_activity_type(
        activity_type_id: RecordId,
        body: ActivityTypeInput,
) -> DbRow:
    return fetch_record("""
        UPDATE activity_types
        SET name = %(name)s, description = %(description)s,
            difficulty_level = %(difficulty_level)s
        WHERE activity_type_id = %(activity_type_id)s
        RETURNING *
    """, {**body.model_dump(), "activity_type_id": activity_type_id})


@router.delete(
    "/activity-types/{activity_type_id}",
    status_code=204,
    responses={**NOT_FOUND, **CONFLICT},
    tags=["Расписание"],
)
def delete_activity_type(activity_type_id: RecordId) -> None:
    fetch_record("""
        DELETE FROM activity_types
        WHERE activity_type_id = %s
        RETURNING activity_type_id
    """, (activity_type_id,))


@router.post(
    "/halls",
    response_model=Hall,
    status_code=201,
    responses=CONFLICT,
    tags=["Расписание"],
)
def create_hall(body: HallInput) -> DbRow:
    return fetch_record("""
        INSERT INTO halls (name, capacity, description, is_active)
        VALUES (%(name)s, %(capacity)s, %(description)s, %(is_active)s)
        RETURNING *
    """, body.model_dump())


@router.get("/halls", response_model=list[Hall], tags=["Расписание"])
def list_halls(
        name: Search | None = None,
        is_active: bool | None = None,
        sort: Literal["hall_id", "name", "capacity"] = "hall_id",
        order: Order = "asc",
        limit: Limit = 20,
        offset: Offset = 0,
) -> list[DbRow]:
    return fetch_page("""
        SELECT * FROM halls
        WHERE (%(name)s::text IS NULL
               OR name ILIKE '%%' || %(name)s || '%%')
          AND (%(is_active)s::boolean IS NULL OR is_active = %(is_active)s)
        ORDER BY {sort} {direction}, {key} ASC
        LIMIT %(limit)s OFFSET %(offset)s
    """, {"name": name, "is_active": is_active},
        sort, order, "hall_id", limit, offset)


@router.get(
    "/halls/{hall_id}",
    response_model=Hall,
    responses=NOT_FOUND,
    tags=["Расписание"],
)
def get_hall(hall_id: RecordId) -> DbRow:
    return fetch_record("SELECT * FROM halls WHERE hall_id = %s", (hall_id,))


@router.put(
    "/halls/{hall_id}",
    response_model=Hall,
    responses={**NOT_FOUND, **CONFLICT},
    tags=["Расписание"],
)
def update_hall(hall_id: RecordId, body: HallInput) -> DbRow:
    return fetch_record("""
        UPDATE halls
        SET name = %(name)s, capacity = %(capacity)s,
            description = %(description)s, is_active = %(is_active)s
        WHERE hall_id = %(hall_id)s
        RETURNING *
    """, {**body.model_dump(), "hall_id": hall_id})


@router.delete(
    "/halls/{hall_id}",
    status_code=204,
    responses=NOT_FOUND,
    description="Деактивировать зал с сохранением истории занятий.",
    tags=["Расписание"],
)
def deactivate_hall(hall_id: RecordId) -> None:
    fetch_record("""
        UPDATE halls SET is_active = false
        WHERE hall_id = %s
        RETURNING hall_id
    """, (hall_id,))


@router.post(
    "/sessions",
    response_model=Session,
    status_code=201,
    responses=CONFLICT,
    tags=["Расписание"],
)
def create_session(body: SessionInput) -> DbRow:
    validate_session_data(body)
    return fetch_record("""
        INSERT INTO sessions (
            trainer_id, activity_type_id, hall_id,
            start_time, end_time, max_participants, status
        )
        VALUES (
            %(trainer_id)s, %(activity_type_id)s, %(hall_id)s,
            %(start_time)s, %(end_time)s, %(max_participants)s, %(status)s
        )
        RETURNING *
    """, body.model_dump())


@router.get("/sessions", response_model=list[Session], tags=["Расписание"])
def list_sessions(
        start_from: datetime | None = None,
        start_to: datetime | None = None,
        trainer_id: int | None = None,
        activity_type_id: int | None = None,
        sort: Literal["session_id", "start_time", "end_time", "max_participants"] = "start_time",
        order: Order = "asc",
        limit: Limit = 20,
        offset: Offset = 0,
) -> list[DbRow]:
    if start_from is not None and start_to is not None and start_from > start_to:
        raise HTTPException(
            status_code=422,
            detail="Начало периода позже окончания",
        )
    return fetch_page("""
        SELECT * FROM sessions
        WHERE (%(start_from)s::timestamptz IS NULL OR start_time >= %(start_from)s)
          AND (%(start_to)s::timestamptz IS NULL OR start_time <= %(start_to)s)
          AND (%(trainer_id)s::bigint IS NULL OR trainer_id = %(trainer_id)s)
          AND (%(activity_type_id)s::bigint IS NULL
               OR activity_type_id = %(activity_type_id)s)
        ORDER BY {sort} {direction}, {key} ASC
        LIMIT %(limit)s OFFSET %(offset)s
    """, {
        "start_from": start_from,
        "start_to": start_to,
        "trainer_id": trainer_id,
        "activity_type_id": activity_type_id,
    }, sort, order, "session_id", limit, offset)


@router.get(
    "/sessions/{session_id}",
    response_model=Session,
    responses=NOT_FOUND,
    tags=["Расписание"],
)
def get_session(session_id: RecordId) -> DbRow:
    return fetch_record("SELECT * FROM sessions WHERE session_id = %s", (session_id,))


@router.put(
    "/sessions/{session_id}",
    response_model=Session,
    responses={**NOT_FOUND, **CONFLICT},
    tags=["Расписание"],
)
def update_session(session_id: RecordId, body: SessionInput) -> DbRow:
    validate_session_data(body)
    return fetch_record("""
        UPDATE sessions
        SET trainer_id = %(trainer_id)s,
            activity_type_id = %(activity_type_id)s,
            hall_id = %(hall_id)s,
            start_time = %(start_time)s,
            end_time = %(end_time)s,
            max_participants = %(max_participants)s,
            status = %(status)s
        WHERE session_id = %(session_id)s
        RETURNING *
    """, {**body.model_dump(), "session_id": session_id})


@router.delete(
    "/sessions/{session_id}",
    status_code=204,
    responses={**NOT_FOUND, **CONFLICT},
    tags=["Расписание"],
)
def delete_session(session_id: RecordId) -> None:
    fetch_record("""
        DELETE FROM sessions
        WHERE session_id = %s
        RETURNING session_id
    """, (session_id,))


@router.post(
    "/bookings",
    response_model=Booking,
    status_code=201,
    responses={**NOT_FOUND, **CONFLICT},
    tags=["Расписание"],
    summary="Записаться на занятие",
    description="Создать запись или повторно активировать отменённую бронь.",
)
def create_booking(body: BookingInput) -> DbRow:
    with connect() as connection:
        return create_booking_record(
            connection,
            body.membership_id,
            body.session_id,
        )


@router.post(
    "/bookings/{booking_id}/cancel",
    response_model=Booking,
    responses=NOT_FOUND,
    summary="Отменить бронь",
    description="Отменить подтверждённую бронь и освободить место.",
    tags=["Расписание"],
)
def cancel_booking(booking_id: RecordId) -> DbRow:
    with connect() as connection:
        return cancel_booking_record(connection, booking_id)


@router.post(
    "/sessions/{session_id}/cancel",
    response_model=Session,
    responses={**NOT_FOUND, **CONFLICT},
    summary="Отменить занятие и связанные брони",
    description="Отменить занятие и связанные подтверждённые брони.",
    tags=["Расписание"],
)
def cancel_session(session_id: RecordId) -> DbRow:
    with connect() as connection:
        return cancel_session_record(connection, session_id)


@router.get(
    "/reports/hall-load",
    response_model=list[HallWeeklyLoad],
    tags=["Расписание"],
)
def hall_weekly_load_report(
        week_from: date | None = None,
        week_to: date | None = None,
        limit: Limit = 20,
        offset: Offset = 0,
) -> list[DbRow]:
    if week_from is not None and week_to is not None and week_from > week_to:
        raise HTTPException(
            status_code=422,
            detail="Начало периода позже окончания",
        )
    return get_hall_weekly_load(week_from, week_to, limit, offset)


@router.post(
    "/reports/hall-load/refresh",
    description="Обновить материализованное представление загрузки залов.",
    tags=["Расписание"],
)
def refresh_hall_load() -> dict[str, str]:
    refresh_hall_weekly_load()
    return {"status": "refreshed"}


@router.get(
    "/reports/trainer-rating",
    response_model=list[TrainerRating],
    tags=["Расписание"],
)
def trainer_rating_report(
        start_from: datetime = datetime.fromisoformat("2025-12-08T00:00:00+03:00"),
        start_to: datetime = datetime.fromisoformat("2026-01-05T00:00:00+03:00"),
        limit: Limit = 20,
        offset: Offset = 0,
) -> list[DbRow]:
    if start_from.tzinfo is None:
        start_from = start_from.replace(tzinfo=timezone.utc)
    if start_to.tzinfo is None:
        start_to = start_to.replace(tzinfo=timezone.utc)
    if start_from >= start_to:
        raise HTTPException(
            status_code=422,
            detail="Начало периода должно быть раньше окончания",
        )
    return get_trainer_rating(start_from, start_to, limit, offset)
