# MAI Fitness DB

Курсовой проект по базам данных: информационная система фитнес-клуба на
PostgreSQL и FastAPI. Swagger UI используется как основной интерфейс
демонстрации.

## Возможности

- клиенты, профили, тарифы и абонементы;
- покупка абонемента с оплатой в одной транзакции;
- вход и выход клиента с проверкой срока и лимита посещений;
- тренеры, виды занятий, залы и расписание;
- запись на занятие с защитой последнего места от конкурентной записи;
- отмена брони или всего занятия;
- аудит изменений абонементов и броней;
- SQL-запросы Q1–Q8, обычные и материализованные представления;
- генерация demo- и scale-наборов с фиксированным seed;
- замеры Q3, Q5 и Q7 через `EXPLAIN (ANALYZE, BUFFERS)`.

## Стек

- Python 3.12+
- FastAPI
- PostgreSQL 19 в Docker Compose
- Alembic
- psycopg 3
- Docker Compose

## Запуск с чистой копии

1. Создайте `.env` по образцу и заполните пустые пароли:

```powershell
Copy-Item .env.example .env
```

Пример переменных:

```dotenv
POSTGRES_DB=fitness
POSTGRES_USER=fitness_owner
POSTGRES_PASSWORD=owner_password
APP_DB_USER=fitness_app
APP_DB_PASSWORD=app_password
APP_PORT=8000
```

Пароли должны совпадать при первом создании тома базы данных. Не используйте
учебные пароли в публичном окружении.

2. Запустите приложение:

```powershell
docker compose up --build -d
```

3. Проверьте состояние:

```powershell
docker compose ps
Invoke-RestMethod http://127.0.0.1:8000/health
```

Ответ health-check:

```json
{"status":"ok"}
```

Swagger UI: `http://127.0.0.1:8000/docs`  
OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`

Сервис `migrate` автоматически применяет `alembic upgrade head` до запуска API.
Остановка без удаления данных:

```powershell
docker compose down
```

Команда `docker compose down -v` удаляет том PostgreSQL. Используйте её только
для намеренного пересоздания учебной базы.

## Миграции

Текущая последовательность:

1. `001_create_tables`
2. `002_add_visit_checkout`
3. `003_create_scheduling_tables`
4. `004_add_membership_audit`
5. `005_add_membership_check`
6. `006_session_cancellation_audit`
7. `007_reports_and_views`
8. `008_add_membership_reports`
9. `009_scheduling_report_indexes`

Применить миграции вручную:

```powershell
docker compose run --rm migrate alembic upgrade head
```

Проверить текущую ревизию:

```powershell
docker compose run --rm migrate alembic current
```

## Три сценария в Swagger

### 1. Покупка абонемента с оплатой

1. `POST /clients` — создать клиента.
2. `POST /membership-plans` — создать тариф.
3. `POST /memberships/purchase` — купить абонемент.

Пример покупки:

```json
{
  "client_id": 1,
  "plan_id": 1,
  "payment_method": "card"
}
```

Ответ содержит `membership_id`. Абонемент и успешная оплата создаются в одной
транзакции. Если создание оплаты завершится ошибкой, абонемент также не
сохранится.

### 2. Вход и выход

1. `POST /visits/check-in`:

```json
{"membership_id": 1}
```

2. Запишите `visit_id` из ответа.
3. `POST /visits/check-out` с тем же `membership_id`.

Повторный вход при уже открытом посещении, истёкший абонемент и исчерпанный
лимит отклоняются.

### 3. Запись на занятие и отмена

Подготовьте данные:

1. `POST /scheduling/activity-types` — вид занятия.
2. `POST /scheduling/trainers` — тренер.
3. `POST /scheduling/halls` — зал с достаточной вместимостью.
4. `POST /scheduling/trainers/{trainer_id}/activity-types/{activity_type_id}`
   — специализация тренера.
5. `POST /scheduling/sessions` — занятие.

Пример занятия:

```json
{
  "trainer_id": 1,
  "activity_type_id": 1,
  "hall_id": 1,
  "start_time": "2026-12-10T18:00:00+03:00",
  "end_time": "2026-12-10T19:00:00+03:00",
  "max_participants": 15,
  "status": "scheduled"
}
```

Запишите клиента:

```http
POST /scheduling/bookings
```

```json
{
  "membership_id": 1,
  "session_id": 1
}
```

Отмените бронь:

```http
POST /scheduling/bookings/{booking_id}/cancel
```

Для одного занятия одновременно может пройти только столько записей, сколько
указано в `max_participants`. Конкурентные запросы за последнее место
обрабатываются последовательно блокировкой строки занятия.

## Наполнение данными

Генераторы создают файлы в `fixture-data/`, который исключён из Git.

### Demo-набор

```powershell
python -m app.memberships.generate_fixtures demo --seed 42 --anchor-date 2026-12-07 --output fixture-data/demo
python -m app.scheduling.generate_fixtures demo --seed 42 --anchor-date 2026-12-07 --memberships-csv fixture-data/demo/memberships.csv --output fixture-data/demo --sessions 800
```

### Scale-набор

```powershell
python -m app.memberships.generate_fixtures scale --seed 42 --anchor-date 2026-12-07 --clients 30000 --output fixture-data/scale
python -m app.scheduling.generate_fixtures scale --seed 42 --anchor-date 2026-12-07 --memberships-csv fixture-data/scale/memberships.csv --output fixture-data/scale --sessions 20000
```

Загрузка demo:

```powershell
docker compose run --rm --volume "$((Resolve-Path fixture-data/demo).Path):/fixtures:ro" migrate sh -ec 'alembic upgrade head && python -m app.memberships.load_fixtures /fixtures && python -m app.scheduling.load_fixtures /fixtures'
```

Загрузка scale:

```powershell
docker compose run --rm --volume "$((Resolve-Path fixture-data/scale).Path):/fixtures:ro" migrate sh -ec 'alembic upgrade head && python -m app.memberships.load_fixtures /fixtures && python -m app.scheduling.load_fixtures /fixtures'
```

Состав наборов:

| Набор | Абонементная зона | Расписание | Всего |
| --- | ---: | ---: | ---: |
| demo | 2 111 | 10 674 | 12 785 |
| scale | 199 472 | 259 749 | 459 221 |

## Тесты

Тесты запускаются внутри контейнера после применения миграций:

```powershell
docker compose run --rm migrate python -m unittest discover -s tests -v
```

Полная тестовая обвязка модуля абонементов изменяет и удаляет тестовые строки,
поэтому использует административную роль. Выполняйте её на отдельной тестовой
БД. Для проверки ограничений прав приложения отдельно запускаются тесты
расписания с `DB_USER` приложения.

Проверка только генератора без БД:

```powershell
python -m unittest tests.scheduling.test_fixture_generator -v
```

Запуск файла теста напрямую (`python tests/...py`) не добавляет корень проекта
в `sys.path`; используйте `python -m unittest`.

Интеграционная проверка B8 на запущенном API:

```powershell
docker compose exec -T api python -m scripts.b8_integration
```

Она проверяет реальную покупку абонемента, запись, отмену и повторную
активацию, конкурентную запись и полный откат транзакции.

Материалы B8:

- `reports/B8_individual_report.md`;
- `reports/B8_defense_scenario.md`.

## Производительность

Замеры на scale-наборе:

```powershell
docker compose run --rm migrate python -m performance.benchmark_reports --anchor-date 2026-12-07
```

Итоговая таблица: `performance/performance_comparison.md`  
Полные планы: `performance/plans/`

Скрипт временно удаляет индексы, снимает планы до и после их создания и
восстанавливает индексы. Запускайте его только на тестовом масштабируемом
наборе данных.

## Объекты PostgreSQL

Функции:

- `check_membership_for_session(bigint, timestamptz)` — проверяет статус и срок
  абонемента по московской дате, ошибки передаются через SQLSTATE;
- `cancel_session(bigint)` — атомарно отменяет занятие и подтверждённые брони;
- `audit_membership_changes()` — триггерная функция аудита абонементов;
- `log_booking_changes()` — триггерная функция аудита броней.

Представления:

- `membership_visit_balances` — остаток посещений по абонементу;
- `sessions_with_free_places` — свободные места занятий;
- `hall_weekly_load` — материализованная недельная загрузка залов.

Триггеры:

- `memberships_audit` — изменения `memberships`;
- `bookings_write_audit` — изменения `bookings`.

SQL-запросы Q5–Q8 находятся в `app/scheduling/sql_queries.py`, отчёты Q1–Q4
доступны через `GET /reports/*`.

## Структура проекта

```text
app/memberships/   клиенты, абонементы, оплаты, посещения и их отчёты
app/scheduling/    справочники, расписание, брони и их отчёты
migrations/        последовательные миграции Alembic
sql/               инициализация роли PostgreSQL
tests/             автоматические тесты обеих зон
performance/       benchmark и сохранённые планы
```

## Вклад участников

**Участник 1 (Владимир Рыбин):** схема клиентов и абонементов, покупка с оплатой, посещения,
проверка абонемента, отчёты Q1–Q4, аудит абонементов, генератор данных
абонементной зоны.

**Участник 2 (Даниил Палкин):** схема расписания и броней, CRUD расписания, запись и отмена,
конкурентный доступ, аудит броней, отчёты Q5–Q8, представления, генераторы
расписания, наборы данных, замеры производительности и Swagger-сценарии.
