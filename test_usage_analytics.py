import tempfile
import unittest
from pathlib import Path

import database
from booking_service import create_reservation
from cancellation_service import cancel_reservation
from reservation_service import init_reservation_tables
from usage_analytics import usage_report


class UsageAnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_path = database.DB_PATH
        database.DB_PATH = Path(self.temp.name) / "equipment.db"
        init_reservation_tables()

    def tearDown(self):
        database.DB_PATH = self.old_path
        self.temp.cleanup()

    def test_daily_boundary_cancelled_excluded_and_read_only(self):
        create_reservation(["EQ001"], "2027-01-01 10:00", "2027-01-01 12:00")
        create_reservation(["EQ002"], "2027-01-01 23:00", "2027-01-02 01:00")
        cancelled = create_reservation(["EQ003"], "2027-01-01 08:00", "2027-01-01 18:00")
        cancel_reservation(cancelled["reservation_id"])
        with database.get_connection() as connection:
            before = connection.execute("SELECT COUNT(*) FROM reservations").fetchone()[0]

        report = usage_report("2027-01-01", 2)

        self.assertEqual(report["equipment_count"], 26)
        self.assertEqual(report["active_reservation_count"], 2)
        self.assertEqual(report["booked_hours"], 4)
        self.assertEqual([row["booked_hours"] for row in report["daily"]], [3, 1])
        self.assertEqual([row["id"] for row in report["top_equipment"]], ["EQ001", "EQ002"])
        with database.get_connection() as connection:
            after = connection.execute("SELECT COUNT(*) FROM reservations").fetchone()[0]
        self.assertEqual(before, after)

    def test_overlapping_records_are_counted_once_per_item(self):
        create_reservation(["EQ001"], "2027-01-01 10:00", "2027-01-01 12:00")
        with database.get_connection() as connection:
            connection.execute("""
                INSERT INTO reservations(id, user_id, start_time, end_time, status)
                VALUES ('legacy-overlap', 'demo-user', '2027-01-01 11:00', '2027-01-01 13:00', 'active')
            """)
            connection.execute("""
                INSERT INTO reservation_items(reservation_id, equipment_id)
                VALUES ('legacy-overlap', 'EQ001')
            """)

        report = usage_report("2027-01-01", 1)
        self.assertEqual(report["booked_hours"], 3)
        self.assertEqual(report["active_reservation_count"], 2)

    def test_invalid_window(self):
        for start, days in [("2027-02-30", 7), ("2027-01-01", 0), ("2027-01-01", 15)]:
            with self.assertRaises(ValueError):
                usage_report(start, days)


if __name__ == "__main__":
    unittest.main()
