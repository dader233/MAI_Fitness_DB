import os

import psycopg
from psycopg import sql


def main() -> None:
    database = os.environ["TEST_POSTGRES_DB"]
    owner = os.environ["TEST_POSTGRES_USER"]
    app_user = os.environ["TEST_APP_DB_USER"]
    roles = {
        owner: os.environ["TEST_POSTGRES_PASSWORD"],
        app_user: os.environ["TEST_APP_DB_PASSWORD"],
    }
    if not database.endswith("_test") or database == os.environ["POSTGRES_DB"]:
        raise ValueError("Укажи отдельную БД с именем, оканчивающимся на _test")
    if len(roles) != 2 or roles.keys() & {os.environ["POSTGRES_USER"], os.environ["APP_DB_USER"]}:
        raise ValueError("Укажи две отдельные роли для тестовой БД")
    if any(not name or len(name.encode()) > 63 for name in (database, owner, app_user)) or not all(roles.values()):
        raise ValueError("Заполни имена и пароли тестовой БД в .env")

    with psycopg.connect(
        host=os.environ["DB_HOST"],
        dbname="postgres",
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        autocommit=True,
    ) as connection:
        existing = connection.execute("""
            SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname = %s
        """, (database,)).fetchone()
        if existing is not None and existing[0] != owner:
            raise ValueError("У тестовой БД другой владелец. Укажи новое имя тестовой БД")

        for role, password in roles.items():
            exists = connection.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
            if exists is None:
                connection.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(role), sql.Literal(password),
                ))

        database_name = sql.Identifier(database)
        if existing is None:
            connection.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(database_name, sql.Identifier(owner)))
        connection.execute(sql.SQL("REVOKE CONNECT, TEMPORARY ON DATABASE {} FROM PUBLIC").format(database_name))
        connection.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
            database_name, sql.Identifier(app_user),
        ))


if __name__ == "__main__":
    main()
