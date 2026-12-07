import argparse
import json
import os
from pathlib import Path

import psycopg
from psycopg import sql

from app.memberships.fixture_tables import TABLE_COLUMNS


def load(dataset: Path) -> dict[str, int]:
    expected_counts = json.loads((dataset / "counts.json").read_text(encoding="utf-8"))
    if not isinstance(expected_counts, dict) or expected_counts.keys() != TABLE_COLUMNS.keys():
        raise ValueError("В counts.json нужны количества для всех шести таблиц")
    if any(type(count) is not int or count < 1 for count in expected_counts.values()):
        raise ValueError("Количество строк каждой таблицы должно быть положительным целым числом")

    loaded_counts = {}
    with psycopg.connect(
        host=os.environ["DB_HOST"],
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
    ) as connection, connection.cursor() as cursor:
        for table, columns in TABLE_COLUMNS.items():
            command = sql.SQL("COPY {} ({}) FROM STDIN WITH (FORMAT CSV, HEADER MATCH, ENCODING 'UTF8')").format(
                sql.Identifier("public", table),
                sql.SQL(", ").join(map(sql.Identifier, columns)),
            )
            with (dataset / f"{table}.csv").open("rb") as stream, cursor.copy(command) as copy:
                while block := stream.read(64 * 1024):
                    copy.write(block)

            count = cursor.rowcount
            if count != expected_counts[table]:
                raise ValueError(f"{table}: ожидалось {expected_counts[table]}, PostgreSQL принял {count}")
            loaded_counts[table] = count

    return loaded_counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Пакетная загрузка CSV в PostgreSQL")
    parser.add_argument("dataset", type=Path)
    args = parser.parse_args()
    try:
        counts = load(args.dataset)
    except (OSError, ValueError, psycopg.Error) as error:
        parser.exit(1, f"Ошибка загрузки: {error}\n")
    for table, count in counts.items():
        print(f"{table}: {count}")
    print(f"Всего загружено: {sum(counts.values())}")


if __name__ == "__main__":
    main()
