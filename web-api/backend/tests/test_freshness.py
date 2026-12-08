from datetime import datetime, timezone
import sys
import unittest
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from src.services.freshness import apply_freshness


class FreshnessTest(unittest.TestCase):
    def test_expired_data_is_unavailable(self):
        result = apply_freshness(
            {
                "status": "FRESH",
                "generatedAt": "2026-12-08T10:00:00Z",
                "expiresAt": "2026-12-08T10:30:00Z",
                "weather": {"temperatureC": 25, "precipitationMm": 0}
            },
            datetime(2026, 12, 8, 11, 0, tzinfo=timezone.utc)
        )
        self.assertEqual(result["status"], "UNAVAILABLE")

    def test_weather_missing_is_unavailable(self):
        result = apply_freshness(
            {
                "status": "FRESH",
                "generatedAt": "2026-12-08T10:00:00Z",
                "expiresAt": "2026-12-09T10:00:00Z",
                "weather": {"temperatureC": None, "precipitationMm": None}
            },
            datetime(2026, 12, 8, 10, 5, tzinfo=timezone.utc)
        )
        self.assertEqual(result["status"], "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
