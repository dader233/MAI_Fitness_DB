import csv
import json
import tempfile
import unittest
from collections import Counter
from datetime import date
from pathlib import Path

from app.scheduling.fixture_tables import TABLE_COLUMNS
from app.scheduling.generate_fixtures import generate


class SchedulingFixtureGeneratorTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.memberships_path = self.root / "memberships.csv"
        with self.memberships_path.open(
            "w",
            encoding="utf-8",
            newline="",
        ) as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(("membership_id", "client_id"))
            for membership_id in range(10_001, 10_061):
                writer.writerow((membership_id, membership_id))

    def tearDown(self):
        self.temp_dir.cleanup()

    def read_csv(self, output: Path, table: str) -> list[dict[str, str]]:
        with (output / f"{table}.csv").open(
            "r",
            encoding="utf-8",
            newline="",
        ) as stream:
            return list(csv.DictReader(stream))

    def test_generator_is_reproducible_and_has_boundary_cases(self):
        first = self.root / "first"
        second = self.root / "second"
        first_counts = generate(
            "demo",
            42,
            date(2026, 12, 7),
            self.memberships_path,
            first,
            120,
        )
        second_counts = generate(
            "demo",
            42,
            date(2026, 12, 7),
            self.memberships_path,
            second,
            120,
        )

        self.assertEqual(first_counts, second_counts)
        for table in TABLE_COLUMNS:
            self.assertEqual(
                (first / f"{table}.csv").read_bytes(),
                (second / f"{table}.csv").read_bytes(),
            )
            self.assertEqual(
                len(self.read_csv(first, table)),
                first_counts[table],
            )

        metadata = json.loads(
            (first / "scheduling_metadata.json").read_text(encoding="utf-8")
        )
        self.assertGreater(metadata["full_sessions"], 0)
        self.assertGreater(metadata["cancelled_sessions"], 0)
        self.assertGreater(metadata["cancelled_bookings"], 0)

        halls = {
            row["hall_id"]: int(row["capacity"])
            for row in self.read_csv(first, "halls")
        }
        sessions = self.read_csv(first, "sessions")
        bookings = self.read_csv(first, "bookings")
        membership_ids = {
            str(membership_id)
            for membership_id in range(10_001, 10_061)
        }
        confirmed_by_session = Counter()
        pairs = set()
        for booking in bookings:
            self.assertIn(booking["membership_id"], membership_ids)
            pair = (booking["membership_id"], booking["session_id"])
            self.assertNotIn(pair, pairs)
            pairs.add(pair)
            if booking["status"] == "confirmed":
                confirmed_by_session[booking["session_id"]] += 1

        fully_booked = 0
        for session in sessions:
            self.assertLessEqual(
                int(session["max_participants"]),
                halls[session["hall_id"]],
            )
            if (
                session["status"] != "cancelled"
                and confirmed_by_session[session["session_id"]]
                == int(session["max_participants"])
            ):
                fully_booked += 1
        self.assertGreater(fully_booked, 0)


if __name__ == "__main__":
    unittest.main()
