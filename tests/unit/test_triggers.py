"""Calendar semantics without a live clock."""

import unittest
from datetime import datetime, timezone

from fastapi import HTTPException

from server.triggers import next_slot


class ScheduleTests(unittest.TestCase):
    def check(self, after, cron, expected):
        slot = next_slot(cron, "Europe/Berlin", datetime.fromisoformat(after))
        self.assertEqual(slot, datetime.fromisoformat(expected))
        self.assertEqual(slot.tzinfo, timezone.utc)

    def test_weekdays_after_close(self):
        self.check(
            "2026-03-27T09:00:00+01:00", "0 9 * * 1-5", "2026-03-30T09:00:00+02:00"
        )

    def test_missing_local_time_moves_to_first_real_minute(self):
        self.check(
            "2026-03-29T01:00:00+01:00", "30 2 * * *", "2026-03-29T03:00:00+02:00"
        )

    def test_fixed_fall_time_is_not_repeated(self):
        self.check(
            "2026-10-25T02:30:00+02:00", "30 2 * * *", "2026-10-26T02:30:00+01:00"
        )

    def test_invalid(self):
        for cron, zone in [
            ("* * * * * *", "UTC"),
            ("0 10 31 2 *", "UTC"),
            ("61 * * * *", "UTC"),
            ("* * * * *", "Not/Here"),
            ("* * * * *", "/etc"),
        ]:
            with self.subTest(cron=cron, zone=zone), self.assertRaises(HTTPException):
                next_slot(cron, zone, datetime.now(timezone.utc))
