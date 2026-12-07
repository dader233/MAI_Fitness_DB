from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from psycopg import IsolationLevel
from psycopg.rows import dict_row

from app.api_errors import CONFLICT, NOT_FOUND
from app.api_types import Limit, Offset, Order, RecordId, Search
from app.db import connect
from app.db.db_types import DbRow
from app.db.queries import fetch_page, fetch_record
from app.memberships.schemas import (
    Client, ClientInput, Membership, Payment, Plan, PlanInput, Profile, ProfileInput, Purchase, PurchaseInput,
    Visit, VisitInput,
)

router = APIRouter()


@router.post(
    "/clients",
    response_model=Client,
    status_code=201,
    responses=CONFLICT,
    tags=["Абонементы"],
)
def create_client(body: ClientInput) -> DbRow:
    return fetch_record("""
        INSERT INTO clients (first_name, last_name, birth_date, phone, email)
        VALUES (%(first_name)s, %(last_name)s, %(birth_date)s, %(phone)s, %(email)s)
        RETURNING *
    """, body.model_dump())


@router.get("/clients", response_model=list[Client], tags=["Абонементы"])
def list_clients(
        last_name: Annotated[str, Query(max_length=100)] = "",
        sort: Literal["client_id", "last_name", "registered_at"] = "client_id",
        order: Order = "asc",
        limit: Limit = 20,
        offset: Offset = 0,
) -> list[DbRow]:
    return fetch_page("""
        SELECT * FROM clients
        WHERE last_name ILIKE '%%' || %(last_name)s || '%%'
        ORDER BY {sort} {direction}, {key} ASC
        LIMIT %(limit)s OFFSET %(offset)s
    """, {"last_name": last_name}, sort, order, "client_id", limit, offset)


@router.get(
    "/clients/{client_id}",
    response_model=Client,
    responses=NOT_FOUND,
    tags=["Абонементы"],
)
def get_client(client_id: RecordId) -> DbRow:
    return fetch_record("SELECT * FROM clients WHERE client_id = %s", (client_id,))


@router.put(
    "/clients/{client_id}",
    response_model=Client,
    responses={**NOT_FOUND, **CONFLICT},
    tags=["Абонементы"],
)
def update_client(client_id: RecordId, body: ClientInput) -> DbRow:
    return fetch_record("""
        UPDATE clients
        SET first_name = %(first_name)s, last_name = %(last_name)s, birth_date = %(birth_date)s,
            phone = %(phone)s, email = %(email)s
        WHERE client_id = %(client_id)s
        RETURNING *
    """, {**body.model_dump(), "client_id": client_id})


@router.delete(
    "/clients/{client_id}",
    status_code=204,
    responses={**NOT_FOUND, **CONFLICT},
    tags=["Абонементы"],
)
def delete_client(client_id: RecordId) -> None:
    fetch_record("DELETE FROM clients WHERE client_id = %s RETURNING client_id", (client_id,))


@router.post(
    "/client-profiles/{client_id}",
    response_model=Profile,
    status_code=201,
    responses={**NOT_FOUND, **CONFLICT},
    tags=["Абонементы"],
)
def create_profile(client_id: RecordId, body: ProfileInput) -> DbRow:
    return fetch_record("""
        INSERT INTO client_profiles (client_id, height, weight, fitness_goal, fitness_level)
        SELECT client_id, %(height)s, %(weight)s, %(fitness_goal)s, %(fitness_level)s
        FROM clients WHERE client_id = %(client_id)s
        RETURNING *
    """, {**body.model_dump(), "client_id": client_id}, "Клиент не найден")


@router.get(
    "/client-profiles",
    response_model=list[Profile],
    tags=["Абонементы"],
)
def list_profiles(
        fitness_level: Search | None = None,
        sort: Literal["client_id", "updated_at"] = "client_id",
        order: Order = "asc",
        limit: Limit = 20,
        offset: Offset = 0,
) -> list[DbRow]:
    return fetch_page("""
        SELECT * FROM client_profiles
        WHERE (%(fitness_level)s::text IS NULL OR lower(fitness_level) = lower(%(fitness_level)s))
        ORDER BY {sort} {direction}, {key} ASC
        LIMIT %(limit)s OFFSET %(offset)s
    """, {"fitness_level": fitness_level}, sort, order, "client_id", limit, offset)


@router.get(
    "/client-profiles/{client_id}",
    response_model=Profile,
    responses=NOT_FOUND,
    tags=["Абонементы"],
)
def get_profile(client_id: RecordId) -> DbRow:
    return fetch_record("SELECT * FROM client_profiles WHERE client_id = %s", (client_id,))


@router.put(
    "/client-profiles/{client_id}",
    response_model=Profile,
    responses=NOT_FOUND,
    tags=["Абонементы"],
)
def update_profile(client_id: RecordId, body: ProfileInput) -> DbRow:
    return fetch_record("""
        UPDATE client_profiles
        SET height = %(height)s, weight = %(weight)s, fitness_goal = %(fitness_goal)s,
            fitness_level = %(fitness_level)s, updated_at = now()
        WHERE client_id = %(client_id)s
        RETURNING *
    """, {**body.model_dump(), "client_id": client_id})


@router.delete(
    "/client-profiles/{client_id}",
    status_code=204,
    responses=NOT_FOUND,
    tags=["Абонементы"],
)
def delete_profile(client_id: RecordId) -> None:
    fetch_record("DELETE FROM client_profiles WHERE client_id = %s RETURNING client_id", (client_id,))


@router.post(
    "/membership-plans",
    response_model=Plan,
    status_code=201,
    responses=CONFLICT,
    tags=["Абонементы"],
)
def create_plan(body: PlanInput) -> DbRow:
    return fetch_record("""
        INSERT INTO membership_plans (name, description, price, duration_days, visit_limit)
        VALUES (%(name)s, %(description)s, %(price)s, %(duration_days)s, %(visit_limit)s)
        RETURNING *
    """, body.model_dump())


@router.get(
    "/membership-plans",
    response_model=list[Plan],
    tags=["Абонементы"],
)
def list_plans(
        name: Annotated[str, Query(max_length=100)] = "",
        is_active: bool | None = None,
        sort: Literal["plan_id", "name", "price", "duration_days"] = "plan_id",
        order: Order = "asc",
        limit: Limit = 20,
        offset: Offset = 0,
) -> list[DbRow]:
    return fetch_page("""
        SELECT * FROM membership_plans
        WHERE name ILIKE '%%' || %(name)s || '%%'
          AND (%(is_active)s::boolean IS NULL OR is_active = %(is_active)s)
        ORDER BY {sort} {direction}, {key} ASC
        LIMIT %(limit)s OFFSET %(offset)s
    """, {"name": name, "is_active": is_active}, sort, order, "plan_id", limit, offset)


@router.get(
    "/membership-plans/{plan_id}",
    response_model=Plan,
    responses=NOT_FOUND,
    tags=["Абонементы"],
)
def get_plan(plan_id: RecordId) -> DbRow:
    return fetch_record("SELECT * FROM membership_plans WHERE plan_id = %s", (plan_id,))


@router.put(
    "/membership-plans/{plan_id}",
    response_model=Plan,
    responses={**NOT_FOUND, **CONFLICT},
    tags=["Абонементы"],
)
def update_plan(plan_id: RecordId, body: PlanInput) -> DbRow:
    return fetch_record("""
        UPDATE membership_plans
        SET name = %(name)s, description = %(description)s, price = %(price)s,
            duration_days = %(duration_days)s, visit_limit = %(visit_limit)s
        WHERE plan_id = %(plan_id)s
        RETURNING *
    """, {**body.model_dump(), "plan_id": plan_id})


@router.delete(
    "/membership-plans/{plan_id}",
    status_code=204,
    responses=NOT_FOUND,
    description="Деактивировать тариф с сохранением записи и связанных абонементов.",
    tags=["Абонементы"],
)
def deactivate_plan(plan_id: RecordId) -> None:
    fetch_record("""
        UPDATE membership_plans SET is_active = false WHERE plan_id = %s RETURNING plan_id
    """, (plan_id,))


@router.post(
    "/memberships/purchase",
    response_model=Purchase,
    status_code=201,
    summary="Купить абонемент и зарегистрировать оплату",
    description=(
        "Абонемент действует с даты покупки по Москве. Обе границы срока включены. "
        "Ответ содержит абонемент с условиями на момент покупки и запись об успешной оплате."
    ),
    responses={**NOT_FOUND, 409: {"description": "Тариф неактивен или нарушена связь с другой записью"}},
    tags=["Абонементы"],
)
def purchase_membership(body: PurchaseInput) -> Purchase:
    with connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        plan = cursor.execute("""
            SELECT price, duration_days, visit_limit, is_active,
                   (now() AT TIME ZONE 'Europe/Moscow')::date AS start_date
            FROM membership_plans WHERE plan_id = %s
            FOR SHARE
        """, (body.plan_id,)).fetchone()
        if plan is None:
            raise HTTPException(status_code=404, detail="Тариф не найден")
        if not plan["is_active"]:
            raise HTTPException(status_code=409, detail="Тариф неактивен")

        start_date = plan["start_date"]
        try:
            end_date = start_date + timedelta(days=plan["duration_days"] - 1)
        except OverflowError as error:
            raise HTTPException(status_code=422, detail="Слишком большой срок абонемента") from error

        membership_row = cursor.execute("""
            INSERT INTO memberships (client_id, plan_id, start_date, end_date, purchased_price, granted_visit_limit)
            SELECT client_id, %s, %s, %s, %s, %s
            FROM clients WHERE client_id = %s
            RETURNING *
        """, (body.plan_id, start_date, end_date, plan["price"], plan["visit_limit"], body.client_id)).fetchone()
        if membership_row is None:
            raise HTTPException(status_code=404, detail="Клиент не найден")
        membership = Membership.model_validate(membership_row)

        payment_row = cursor.execute("""
            INSERT INTO payments (membership_id, amount, payment_method, status)
            VALUES (%s, %s, %s, 'succeeded')
            RETURNING *
        """, (membership.membership_id, membership.purchased_price, body.payment_method)).fetchone()
        return Purchase(membership=membership, payment=Payment.model_validate(payment_row))


@router.post(
    "/visits/check-in",
    response_model=Visit,
    status_code=201,
    summary="Зарегистрировать вход",
    responses={
        404: {"description": "Абонемент не найден"},
        409: {"description": "Абонемент недоступен, лимит исчерпан или уже есть открытое посещение"},
    },
    tags=["Абонементы"],
)
def check_in(body: VisitInput) -> Visit:
    with connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        connection.isolation_level = IsolationLevel.READ_COMMITTED
        membership = cursor.execute("""
            SELECT granted_visit_limit FROM memberships
            WHERE membership_id = %s
            FOR UPDATE
        """, (body.membership_id,)).fetchone()
        if membership is None:
            raise HTTPException(status_code=404, detail="Абонемент не найден")

        cursor.execute("SELECT check_membership_for_session(%s, now())", (body.membership_id,))
        visit_counts = cursor.execute("""
            SELECT count(*) AS total, count(*) FILTER (WHERE check_out IS NULL) AS open
            FROM visits WHERE membership_id = %s
        """, (body.membership_id,)).fetchone()
        if visit_counts["open"] > 0:
            raise HTTPException(status_code=409, detail="По абонементу уже есть открытое посещение")

        visit_limit = membership["granted_visit_limit"]
        if visit_limit is not None and visit_counts["total"] >= visit_limit:
            raise HTTPException(status_code=409, detail="Лимит посещений исчерпан")

        visit = cursor.execute("""
            INSERT INTO visits (membership_id) VALUES (%s)
            RETURNING visit_id, membership_id, check_in, check_out
        """, (body.membership_id,)).fetchone()
        return Visit.model_validate(visit)


@router.post(
    "/visits/check-out",
    response_model=Visit,
    summary="Закрыть посещение",
    responses={404: {"description": "Открытое посещение не найдено"}},
    tags=["Абонементы"],
)
def check_out(body: VisitInput) -> DbRow:
    return fetch_record("""
        UPDATE visits SET check_out = clock_timestamp()
        WHERE membership_id = %s AND check_out IS NULL
        RETURNING visit_id, membership_id, check_in, check_out
    """, (body.membership_id,), "Открытое посещение не найдено")
