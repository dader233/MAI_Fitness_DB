from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import AwareDatetime

from app.api_types import Limit, Offset
from app.db.constants import BIGINT_MAX
from app.db.db_types import DbRow
from app.db.queries import fetch_all
from app.memberships.schemas import CurrentMembership, FrequentClient, MembershipWithoutVisits, MonthlyRevenue


router = APIRouter(prefix="/reports", tags=["Отчёты по абонементам"])
AsOf = Annotated[
    AwareDatetime | None,
    Query(
        description="Дата и время с часовым поясом. Оставьте поле пустым для проверки на текущий момент.",
        openapi_examples={
            "moscow": {"summary": "Полночь 7 декабря по Москве", "value": "2026-12-07T00:00:00+03:00"},
            "utc": {"summary": "Тот же момент в UTC", "value": "2026-12-06T21:00:00Z"},
        },
    ),
]
StartDate = Annotated[date, Query(description="Первый день периода включительно, по Москве")]
EndDate = Annotated[date, Query(description="День окончания периода, по Москве, исключается")]
MinVisits = Annotated[int, Query(ge=0, le=BIGINT_MAX, description="Число посещений должно быть выше порога")]

DEFAULT_START_DATE = date(2026, 11, 1)
DEFAULT_END_DATE = date(2026, 12, 8)


MONTHLY_REVENUE = """
    WITH monthly_revenue AS (
        SELECT m.plan_id,
               date_trunc('month', p.payment_date AT TIME ZONE 'Europe/Moscow')::date AS month,
               SUM(p.amount) AS revenue
        FROM payments AS p
        JOIN memberships AS m ON m.membership_id = p.membership_id
        WHERE p.status = 'succeeded'
          AND p.payment_date >= (%(start_date)s::date::timestamp AT TIME ZONE 'Europe/Moscow')
          AND p.payment_date < (%(end_date)s::date::timestamp AT TIME ZONE 'Europe/Moscow')
        GROUP BY m.plan_id, month
    ), compared AS (
        SELECT plan_id, month, revenue,
               LAG(revenue) OVER (PARTITION BY plan_id ORDER BY month) AS previous_revenue
        FROM monthly_revenue
    )
    SELECT c.plan_id, p.name AS plan_name, c.month, c.revenue, c.previous_revenue,
           c.revenue - c.previous_revenue AS revenue_change
    FROM compared AS c
    JOIN membership_plans AS p ON p.plan_id = c.plan_id
    ORDER BY c.plan_id, c.month
"""


def report_period(start_date: date, end_date: date) -> dict[str, date]:
    if start_date >= end_date:
        raise HTTPException(status_code=422, detail="Дата начала должна быть раньше даты окончания")
    return {"start_date": start_date, "end_date": end_date}


@router.get(
    "/current-memberships",
    response_model=list[CurrentMembership],
    summary="Клиенты с текущим абонементом и без него",
)
def current_memberships(as_of: AsOf = None, limit: Limit = 20, offset: Offset = 0) -> list[DbRow]:
    return fetch_all("""
        SELECT c.client_id, c.first_name, c.last_name, m.membership_id,
               m.plan_id, m.start_date, m.end_date
        FROM clients AS c
        LEFT JOIN memberships AS m
            ON m.client_id = c.client_id
           AND m.status = 'active'
           AND (COALESCE(%(as_of)s::timestamptz, now()) AT TIME ZONE 'Europe/Moscow')::date
               BETWEEN m.start_date AND m.end_date
        ORDER BY c.client_id, m.membership_id
        LIMIT %(limit)s OFFSET %(offset)s
    """, {"as_of": as_of, "limit": limit, "offset": offset})


@router.get(
    "/memberships-without-visits",
    response_model=list[MembershipWithoutVisits],
    summary="Абонементы без посещений за период",
)
def memberships_without_visits(
    start_date: StartDate = DEFAULT_START_DATE,
    end_date: EndDate = DEFAULT_END_DATE,
    limit: Limit = 20,
    offset: Offset = 0,
) -> list[DbRow]:
    return fetch_all("""
        SELECT m.membership_id, m.client_id, m.plan_id, m.start_date, m.end_date, m.status
        FROM memberships AS m
        WHERE NOT EXISTS (
            SELECT 1
            FROM visits AS v
            WHERE v.membership_id = m.membership_id
              AND v.check_in >= (%(start_date)s::date::timestamp AT TIME ZONE 'Europe/Moscow')
              AND v.check_in < (%(end_date)s::date::timestamp AT TIME ZONE 'Europe/Moscow')
        )
        ORDER BY m.membership_id
        LIMIT %(limit)s OFFSET %(offset)s
    """, {**report_period(start_date, end_date), "limit": limit, "offset": offset})


@router.get(
    "/monthly-revenue",
    response_model=list[MonthlyRevenue],
    summary="Помесячная выручка по тарифам",
    description="Месяцы без успешных платежей пропускаются. Сравнение идёт с предыдущим месяцем в выборке.",
)
def monthly_revenue(
    start_date: StartDate = DEFAULT_START_DATE,
    end_date: EndDate = DEFAULT_END_DATE,
    limit: Limit = 20,
    offset: Offset = 0,
) -> list[DbRow]:
    return fetch_all(
        MONTHLY_REVENUE + "LIMIT %(limit)s OFFSET %(offset)s",
        {**report_period(start_date, end_date), "limit": limit, "offset": offset},
    )


@router.get("/frequent-clients", response_model=list[FrequentClient], summary="Клиенты с посещениями выше порога")
def frequent_clients(
    start_date: StartDate = DEFAULT_START_DATE,
    end_date: EndDate = DEFAULT_END_DATE,
    min_visits: MinVisits = 2,
    limit: Limit = 20,
    offset: Offset = 0,
) -> list[DbRow]:
    return fetch_all("""
        SELECT c.client_id, c.first_name, c.last_name, COUNT(*) AS visit_count
        FROM clients AS c
        JOIN memberships AS m ON m.client_id = c.client_id
        JOIN visits AS v ON v.membership_id = m.membership_id
        WHERE v.check_in >= (%(start_date)s::date::timestamp AT TIME ZONE 'Europe/Moscow')
          AND v.check_in < (%(end_date)s::date::timestamp AT TIME ZONE 'Europe/Moscow')
        GROUP BY c.client_id, c.first_name, c.last_name
        HAVING COUNT(*) > %(min_visits)s::bigint
        ORDER BY visit_count DESC, c.client_id
        LIMIT %(limit)s OFFSET %(offset)s
    """, {**report_period(start_date, end_date), "min_visits": min_visits, "limit": limit, "offset": offset})
