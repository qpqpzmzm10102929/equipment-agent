import tempfile
import unittest
from pathlib import Path

import database
from booking_service import create_reservation
from reservation_service import init_reservation_tables
from smart_scheduler import parse_requirements, recommend_bundle


class SmartSchedulerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_path = database.DB_PATH
        database.DB_PATH = Path(self.temp.name) / "equipment.db"
        init_reservation_tables()

    def tearDown(self):
        database.DB_PATH = self.old_path
        self.temp.cleanup()

    def test_nearest_end_boundary_and_no_database_writes(self):
        create_reservation(
            [f"EQ{number:03d}" for number in range(7, 17)],
            "2027-01-01 14:00", "2027-01-01 16:00",
        )
        with database.get_connection() as connection:
            before = connection.execute("SELECT COUNT(*) FROM reservations").fetchone()[0]

        result = recommend_bundle(
            [{"keyword": "篮球", "quantity": 2}],
            "2027-01-01 14:00", "2027-01-01 16:00",
        )

        self.assertFalse(result["requested_time_available"])
        self.assertEqual(result["suggestions"][0]["start_time"], "2027-01-01 16:00")
        self.assertEqual(len(set(result["suggestions"][0]["equipment_ids"])), 2)
        with database.get_connection() as connection:
            after = connection.execute("SELECT COUNT(*) FROM reservations").fetchone()[0]
        self.assertEqual(before, after)

    def test_overlapping_keywords_need_distinct_physical_items(self):
        create_reservation(
            [f"EQ{number:03d}" for number in range(8, 17)],
            "2027-01-01 14:00", "2027-01-01 16:00",
        )
        create_reservation(
            [f"EQ{number:03d}" for number in range(17, 27)],
            "2027-01-01 14:00", "2027-01-01 16:00",
        )
        result = recommend_bundle(
            [{"keyword": "球类", "quantity": 1}, {"keyword": "篮球", "quantity": 1}],
            "2027-01-01 14:00", "2027-01-01 16:00",
        )
        self.assertFalse(result["requested_time_available"])
        self.assertEqual(result["suggestions"][0]["start_time"], "2027-01-01 16:00")
        self.assertEqual(len(set(result["suggestions"][0]["equipment_ids"])), 2)

    def test_inventory_shortage_is_reported(self):
        result = recommend_bundle(
            [{"keyword": "篮球", "quantity": 10}, {"keyword": "篮球", "quantity": 1}],
            "2027-01-01 14:00", "2027-01-01 16:00",
        )
        self.assertFalse(result["inventory_sufficient"])
        self.assertEqual(result["suggestions"], [])

    def test_input_validation(self):
        self.assertEqual(parse_requirements("篮球*2，足球×1"), [
            {"keyword": "篮球", "quantity": 2},
            {"keyword": "足球", "quantity": 1},
        ])
        with self.assertRaises(ValueError):
            parse_requirements("篮球两个")
        with self.assertRaises(ValueError):
            recommend_bundle([{"keyword": "篮球", "quantity": 0}],
                             "2027-01-01 14:00", "2027-01-01 16:00")


if __name__ == "__main__":
    unittest.main()
