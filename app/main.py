import logging

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.db import connect
from app.memberships.reports import router as reports_router
from app.memberships.router import router as memberships_router
from app.scheduling.router import router as scheduling_router

DESCRIPTION = """
## Пользовательские сценарии

1. **Покупка абонемента.** Создайте клиента и тариф, затем вызовите
   `POST /memberships/purchase`. Абонемент и успешная оплата создаются одной
   транзакцией.
2. **Вход и выход.** Используйте `POST /visits/check-in`, затем
   `POST /visits/check-out` с одним `membership_id`.
3. **Запись на занятие.** Подготовьте тренера, вид занятия, зал и занятие.
   Затем вызовите `POST /scheduling/bookings`, а для отмены —
   `POST /scheduling/bookings/{booking_id}/cancel`.

Отчёты по расписанию находятся в общей группе «Расписание», отчёты по
абонементам — в отдельной группе «Отчёты по абонементам». Для запуска и
наполнения используйте README.
"""

OPENAPI_TAGS = [
    {
        "name": "Абонементы",
        "description": (
            "Клиенты, тарифы, покупка и оплата абонемента, вход и выход."
        ),
    },
    {
        "name": "Расписание",
        "description": (
            "Тренеры, занятия, залы, бронирование, отмена и отчёты расписания."
        ),
    },
    {
        "name": "Отчёты по абонементам",
        "description": "Аналитические отчёты Q1–Q4.",
    },
    {
        "name": "Служебные",
        "description": "Проверка доступности приложения и базы данных.",
    },
]

app = FastAPI(
    title="MAI Fitness DB",
    version="1.0.0",
    description=DESCRIPTION,
    openapi_tags=OPENAPI_TAGS,
)
app.include_router(memberships_router)
app.include_router(reports_router)
app.include_router(scheduling_router)

logger = logging.getLogger(__name__)

DB_ERRORS = {
    "22004": (422, "Не заполнено обязательное поле"),
    "23001": (409, "Операция нарушает связь с другой записью"),
    "23502": (422, "Не заполнено обязательное поле"),
    "23503": (409, "Операция нарушает связь с другой записью"),
    "23505": (409, "Запись с такими данными уже существует"),
    "23514": (422, "Данные не прошли проверку ограничения"),
    "P0001": (409, "Операция невозможна в текущем состоянии"),
    "P0002": (404, "Запись не найдена"),
    "P1001": (409, "Абонемент не найден"),
    "P1002": (409, "Абонемент неактивен"),
    "P1003": (409, "Дата вне срока действия абонемента"),
}


@app.exception_handler(psycopg.Error)
def handle_db_error(request: Request, exc: psycopg.Error):
    if exc.sqlstate in DB_ERRORS:
        status, message = DB_ERRORS[exc.sqlstate]
    elif exc.sqlstate is None and isinstance(exc, psycopg.OperationalError):
        status, message = 503, "База данных недоступна"
    else:
        logger.error("Ошибка базы данных при %s %s", request.method, request.url.path, exc_info=exc)
        status, message = 500, "Ошибка базы данных"
    return JSONResponse(status_code=status, content={"detail": message})


@app.get("/health", tags=["Служебные"])
def health():
    with connect() as connection:
        connection.execute("SELECT 1")
    return {"status": "ok"}
