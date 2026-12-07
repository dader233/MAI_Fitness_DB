import argparse
import csv
import json
from contextlib import ExitStack
from datetime import date, timedelta
from pathlib import Path
from random import Random

from app.memberships.fixture_tables import TABLE_COLUMNS


PLANS = (
    ("6 посещений", 2400, 30, 6),
    ("Безлимит", 3900, 45, None),
    ("12 посещений", 6000, 60, 12),
)
NAMES = (
    ("Анна", "Иванова"), ("Илья", "Орлов"), ("Мария", "Соколова"), ("Павел", "Козлов"),
    ("Ольга", "Волкова"), ("Денис", "Петров"), ("Елена", "Смирнова"), ("Артём", "Фёдоров"),
)
DEMO_MEMBERSHIPS = {
    1: (0, 6, "succeeded", (0, 1, 6), True),
    2: (1, 6, "succeeded", (), False),
    4: (0, 30, "succeeded", (1, 2), False),
    5: (1, 5, "refunded", (), False),
    6: (2, 4, "succeeded", (1,), False),
    7: (0, 30, "succeeded", (), False),
}


def generate(kind: str, seed: int, anchor: date, client_count: int, output: Path) -> dict[str, int]:
    random = Random(seed)
    demo = kind == "demo"
    prefix = 1 if demo else 2
    base_id = prefix * 1_000_000_000
    label = "Демо" if demo else "Замеры"
    counts = dict.fromkeys(TABLE_COLUMNS, 0)
    output.mkdir(parents=True)

    with ExitStack() as files:
        writers = {}
        for table, columns in TABLE_COLUMNS.items():
            stream = files.enter_context((output / f"{table}.csv").open("w", encoding="utf-8", newline=""))
            writers[table] = csv.writer(stream, lineterminator="\n")
            writers[table].writerow(columns)

        def write(table: str, *values: object) -> None:
            writers[table].writerow(values)
            counts[table] += 1

        for plan_number, (name, price, duration, limit) in enumerate(PLANS, start=1):
            write("membership_plans", base_id + plan_number, f"{label} · {name}", None,
                  price, duration, limit, True)

        for number in range(1, client_count + 1):
            client_id = base_id + number
            first, last = NAMES[number - 1] if demo and number <= 7 else random.choice(NAMES)
            registered = anchor - timedelta(days=random.randint(750, 1100))
            birth = registered - timedelta(days=random.randint(18 * 365, 65 * 365))
            write("clients", client_id, first, last, birth, f"+700{prefix}{number:07}",
                  f"{kind}-{number}@example.test", f"{registered}T09:00:00+03:00")

            if number % 4:
                write("client_profiles", client_id, random.randint(150, 195), random.randint(50, 105),
                      random.choice(("Выносливость", "Сила", "Поддержание формы")),
                      random.choice(("beginner", "intermediate", "advanced")), f"{registered}T09:30:00+03:00")

            if demo and number <= 7:
                if number not in DEMO_MEMBERSHIPS:
                    continue
                plan, days_ago, payment_status, visit_days, open_visit = DEMO_MEMBERSHIPS[number]
                failed_attempt = number == 1
            else:
                if number % 10 == 0:
                    continue
                plan = number % len(PLANS)
                days_ago = random.randint(70, 365) if demo else random.randint(1, 730)
                payment_status = "succeeded"
                if number % 11 == 0:
                    payment_status = "refunded"
                elif number % 13 == 0:
                    payment_status = "failed"
                visit_count = min(number % 9, PLANS[plan][3] or 8, days_ago + 1)
                visit_days = tuple(range(visit_count)) if payment_status == "succeeded" else ()
                open_visit = False
                failed_attempt = payment_status == "succeeded" and number % 5 == 0

            _, price, duration, limit = PLANS[plan]
            start = anchor - timedelta(days=days_ago)
            end = start + timedelta(days=duration - 1)
            status = "active" if payment_status == "succeeded" else "cancelled"
            write("memberships", client_id, client_id, base_id + plan + 1, start, end, price, limit, status)

            method = random.choice(("card", "cash"))
            if failed_attempt:
                write("payments", base_id + counts["payments"] + 1, client_id, price,
                      f"{start}T09:00:00+03:00", "card", "failed")
            write("payments", base_id + counts["payments"] + 1, client_id, price,
                  f"{start}T10:00:00+03:00", method, payment_status)

            for index, day in enumerate(visit_days):
                visit_date = start + timedelta(days=day)
                check_out = f"{visit_date}T19:00:00+03:00"
                if open_visit and index == len(visit_days) - 1:
                    check_out = None
                write("visits", base_id + counts["visits"] + 1, client_id,
                      f"{visit_date}T18:00:00+03:00", check_out)

    (output / "counts.json").write_text(json.dumps(counts, indent=2) + "\n", encoding="utf-8", newline="\n")
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Генерация CSV для таблиц клиентов и абонементов")
    parser.add_argument("kind", choices=("demo", "scale"))
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--anchor-date", type=date.fromisoformat, required=True)
    parser.add_argument("--output", type=Path, required=True, help="Новый каталог для набора")
    parser.add_argument("--clients", type=int, help="Число клиентов для scale, по умолчанию 30000")
    args = parser.parse_args()
    if args.clients is not None and (args.kind == "demo" or args.clients < 25_000):
        parser.error("--clients доступен для scale, минимум 25000")
    client_count = 320 if args.kind == "demo" else args.clients or 30_000

    try:
        counts = generate(args.kind, args.seed, args.anchor_date, client_count, args.output)
    except (OSError, OverflowError) as error:
        parser.exit(1, f"Ошибка генерации: {error}\n")
    for table, count in counts.items():
        print(f"{table}: {count}")
    print(f"Всего: {sum(counts.values())}")


if __name__ == "__main__":
    main()
