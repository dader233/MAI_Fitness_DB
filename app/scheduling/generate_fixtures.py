import argparse
import csv
import json
from contextlib import ExitStack
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from random import Random

from app.scheduling.fixture_tables import TABLE_COLUMNS


FIRST_NAMES = (
    "Анна", "Борис", "Вера", "Глеб", "Дарья", "Егор", "Жанна", "Илья",
)
LAST_NAMES = (
    "Иванова", "Петров", "Соколова", "Козлов", "Волкова", "Орлов",
)
ACTIVITIES = (
    "Йога", "Пилатес", "Растяжка", "Силовая тренировка", "Кроссфит",
    "Танцы", "Функциональная тренировка", "Велосипед", "Бокс", "Аквааэробика",
)
HALL_CAPACITIES = (12, 16, 18, 20, 24, 26, 28, 30, 14, 22)


def read_membership_ids(path: Path) -> list[int]:
    with path.open("r", encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if "membership_id" not in (reader.fieldnames or ()):
            raise ValueError("В memberships.csv нет колонки membership_id")
        membership_ids = sorted({
            int(row["membership_id"])
            for row in reader
            if row.get("membership_id")
        })
    if not membership_ids:
        raise ValueError("memberships.csv не содержит абонементов")
    return membership_ids


def generate(
        kind: str,
        seed: int,
        anchor: date,
        membership_csv: Path,
        output: Path,
        session_count: int,
) -> dict[str, int]:
    random = Random(seed)
    membership_ids = read_membership_ids(membership_csv)
    output.mkdir(parents=True, exist_ok=True)
    base_id = (3 if kind == "demo" else 4) * 1_000_000_000
    timezone_offset = timezone(timedelta(hours=3))
    counts = dict.fromkeys(TABLE_COLUMNS, 0)
    metadata = {
        "kind": kind,
        "seed": seed,
        "anchor_date": anchor.isoformat(),
        "membership_source": membership_csv.as_posix(),
        "membership_count": len(membership_ids),
        "full_sessions": 0,
        "cancelled_sessions": 0,
        "cancelled_bookings": 0,
    }

    with ExitStack() as files:
        writers = {}
        for table, columns in TABLE_COLUMNS.items():
            stream = files.enter_context(
                (output / f"{table}.csv").open(
                    "w",
                    encoding="utf-8",
                    newline="",
                )
            )
            writers[table] = csv.writer(stream, lineterminator="\n")
            writers[table].writerow(columns)

        def write(table: str, *values: object) -> None:
            writers[table].writerow(values)
            counts[table] += 1

        trainer_count = max(10, min(100, session_count // 200))
        trainer_activities = {}
        for number in range(1, trainer_count + 1):
            trainer_id = base_id + number
            first_name = FIRST_NAMES[(number - 1) % len(FIRST_NAMES)]
            last_name = LAST_NAMES[(number - 1) % len(LAST_NAMES)]
            phone = f"+7{base_id // 1_000_000_000}{number:08d}"
            hire_date = anchor - timedelta(days=365 + number % 1000)
            write(
                "trainers",
                trainer_id,
                first_name,
                last_name,
                phone,
                hire_date,
                f"Тренер набора {kind}",
                True,
            )
            activity_ids = (
                base_id + (number - 1) % len(ACTIVITIES) + 1,
                base_id + number % len(ACTIVITIES) + 1,
            )
            trainer_activities[trainer_id] = activity_ids
            for activity_type_id in activity_ids:
                write(
                    "trainer_activity_types",
                    trainer_id,
                    activity_type_id,
                )

        for number, name in enumerate(ACTIVITIES, start=1):
            write(
                "activity_types",
                base_id + number,
                f"{name} {kind}",
                None,
                ("beginner", "intermediate", "advanced")[(number - 1) % 3],
            )

        for number, capacity in enumerate(HALL_CAPACITIES, start=1):
            write(
                "halls",
                base_id + number,
                f"Зал {number} {kind}",
                capacity,
                None,
                True,
            )

        window_minutes = 730 * 24 * 60
        window_start = datetime.combine(
            anchor - timedelta(days=365),
            time(hour=7),
            tzinfo=timezone_offset,
        )
        trainer_ids = list(trainer_activities)
        for number in range(1, session_count + 1):
            session_id = base_id + number
            trainer_id = trainer_ids[(number - 1) % len(trainer_ids)]
            activity_type_id = trainer_activities[trainer_id][number % 2]
            hall_number = (number - 1) % len(HALL_CAPACITIES) + 1
            hall_id = base_id + hall_number
            capacity = HALL_CAPACITIES[hall_number - 1]
            start_time = window_start + timedelta(
                minutes=(number * 97 + random.randrange(1440)) % window_minutes
            )
            if number % 37 == 0:
                status = "cancelled"
                metadata["cancelled_sessions"] += 1
            elif number % 53 == 0:
                status = "completed"
            else:
                status = "scheduled"
            write(
                "sessions",
                session_id,
                trainer_id,
                activity_type_id,
                hall_id,
                start_time.isoformat(),
                (start_time + timedelta(hours=1)).isoformat(),
                capacity,
                status,
            )

            full_session = number % 7 == 0 and status != "cancelled"
            booking_count = capacity if full_session else random.randint(0, capacity)
            membership_start = (number * 37) % len(membership_ids)
            confirmed_for_session = 0
            for booking_number in range(booking_count):
                membership_id = membership_ids[
                    (membership_start + booking_number) % len(membership_ids)
                ]
                if status == "cancelled":
                    booking_status = "cancelled"
                elif full_session:
                    booking_status = "confirmed"
                elif (number + booking_number) % 17 == 0:
                    booking_status = "cancelled"
                else:
                    booking_status = "confirmed"
                if booking_status == "cancelled":
                    metadata["cancelled_bookings"] += 1
                else:
                    confirmed_for_session += 1
                booked_at = start_time - timedelta(
                    days=random.randint(1, 30),
                    minutes=random.randint(0, 1439),
                )
                write(
                    "bookings",
                    base_id + counts["bookings"] + 1,
                    membership_id,
                    session_id,
                    booked_at.isoformat(),
                    booking_status,
                )
            if (
                status != "cancelled"
                and confirmed_for_session == capacity
            ):
                metadata["full_sessions"] += 1

    metadata["counts"] = counts
    (output / "scheduling_counts.json").write_text(
        json.dumps(counts, indent=2) + "\n",
        encoding="utf-8",
    )
    (output / "scheduling_metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n",
        encoding="utf-8",
    )
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Генерация расписания и броней на основе общего набора абонементов"
    )
    parser.add_argument("kind", choices=("demo", "scale"))
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--anchor-date", type=date.fromisoformat, required=True)
    parser.add_argument("--memberships-csv", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sessions", type=int)
    args = parser.parse_args()
    session_count = args.sessions or (800 if args.kind == "demo" else 20_000)
    if session_count < 1:
        parser.error("--sessions должно быть положительным")
    try:
        counts = generate(
            args.kind,
            args.seed,
            args.anchor_date,
            args.memberships_csv,
            args.output,
            session_count,
        )
    except (OSError, ValueError) as error:
        parser.exit(1, f"Ошибка генерации: {error}\n")
    for table, count in counts.items():
        print(f"{table}: {count}")
    print(f"Всего расписание: {sum(counts.values())}")


if __name__ == "__main__":
    main()
