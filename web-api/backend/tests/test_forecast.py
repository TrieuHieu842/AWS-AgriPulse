from datetime import datetime, timezone
import sys
from pathlib import Path
import unittest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from src.services.forecast import select_upcoming_forecast


class SelectUpcomingForecastTest(unittest.TestCase):
    def test_selects_six_future_hours_and_excludes_past_or_current_hours(self):
        now = datetime(2026, 12, 19, 8, 30, tzinfo=timezone.utc)
        hours = [
            {"validTime": "2026-12-19T10:00:00Z"},
            {"validTime": "2026-12-19T08:00:00Z"},
            {"validTime": "2026-12-19T08:30:00Z"},
            {"validTime": "2026-12-19T09:00:00Z"},
            {"validTime": "2026-12-19T11:00:00Z"},
            {"validTime": "2026-12-19T12:00:00Z"},
            {"validTime": "2026-12-19T13:00:00Z"},
            {"validTime": "2026-12-19T14:00:00Z"},
            {"validTime": "2026-12-19T15:00:00Z"},
        ]

        result = select_upcoming_forecast(hours, now=now)

        self.assertEqual(
            [hour["validTime"] for hour in result],
            [
                "2026-12-19T09:00:00Z",
                "2026-12-19T10:00:00Z",
                "2026-12-19T11:00:00Z",
                "2026-12-19T12:00:00Z",
                "2026-12-19T13:00:00Z",
                "2026-12-19T14:00:00Z",
            ],
        )

    def test_sorts_future_hours_and_skips_invalid_timestamps(self):
        now = datetime(2026, 12, 19, 8, 0, tzinfo=timezone.utc)
        result = select_upcoming_forecast(
            [
                {"validTime": "2026-12-19T10:00:00Z"},
                {"validTime": "invalid"},
                {"validTime": "2026-12-19T09:00:00Z"},
            ],
            now=now,
        )

        self.assertEqual(
            [hour["validTime"] for hour in result],
            ["2026-12-19T09:00:00Z", "2026-12-19T10:00:00Z"],
        )

    def test_requires_timezone_aware_now(self):
        with self.assertRaises(ValueError):
            select_upcoming_forecast(
                [],
                now=datetime(2026, 12, 19, 8, 0),
            )


if __name__ == "__main__":
    unittest.main()
