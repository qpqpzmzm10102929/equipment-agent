import tempfile
import unittest
from pathlib import Path

import database
from booking_service import create_reservation
from cancellation_service import cancel_reservation
from category_availability import category_availability
from reservation_service import init_reservation_tables


class CategoryAvailabilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_path = database.DB_PATH
        database.DB_PATH = Path(self.temp.name) / "equipment.db"
        init_reservation_tables()

    def tearDown(self):
        database.DB_PATH = self.old_path
        self.temp.cleanup()

    def test_counts_only_matching_physical_items_and_is_read_only(self):
        create_reservation(["EQ007", "EQ008", "EQ017"],
                           "2027-01-01 14:00", "2027-01-01 16:00")
        with database.get_connection() as connection:
            before = connection.execute("SELECT COUNT(*) FROM reservations").fetchone()[0]
        result = category_availability("篮球", "2027-01-01 14:30", "2027-01-01 15:30")
        self.assertEqual((result["total_count"], result["busy_count"],
                          result["available_count"]), (10, 2, 8))
        self.assertEqual({item["id"] for item in result["busy_equipment"]},
                         {"EQ007", "EQ008"})
        with database.get_connection() as connection:
            after = connection.execute("SELECT COUNT(*) FROM reservations").fetchone()[0]
        self.assertEqual(before, after)

    def test_end_boundary_and_cancel_restore_remaining_count(self):
        booking = create_reservation(["EQ007"],
                                     "2027-01-01 14:00", "2027-01-01 16:00")
        at_end = category_availability("篮球", "2027-01-01 16:00", "2027-01-01 18:00")
        self.assertEqual(at_end["available_count"], 10)
        before_cancel = category_availability("篮球", "2027-01-01 14:00", "2027-01-01 16:00")
        self.assertEqual(before_cancel["available_count"], 9)
        cancel_reservation(booking["reservation_id"])
        after_cancel = category_availability("篮球", "2027-01-01 14:00", "2027-01-01 16:00")
        self.assertEqual(after_cancel["available_count"], 10)

    def test_category_keyword_and_invalid_inputs(self):
        result = category_availability("球类", "2027-01-01 14:00", "2027-01-01 16:00")
        self.assertEqual(result["total_count"], 20)
        for keyword, start, end in [
            ("", "2027-01-01 14:00", "2027-01-01 16:00"),
            ("不存在", "2027-01-01 14:00", "2027-01-01 16:00"),
            ("篮球", "错误时间", "2027-01-01 16:00"),
            ("篮球", "2027-01-01 16:00", "2027-01-01 14:00"),
        ]:
            with self.subTest(keyword=keyword, start=start, end=end):
                with self.assertRaises(ValueError):
                    category_availability(keyword, start, end)


if __name__ == "__main__":
    unittest.main()
