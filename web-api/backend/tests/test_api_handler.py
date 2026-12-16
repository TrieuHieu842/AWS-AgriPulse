import sys
import unittest
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from src.handlers.api_handler import lambda_handler


def event(path="/regions/dak-lak/briefing"):
    return {
        "rawPath": path,
        "requestContext": {"http": {"method": "GET"}}
    }


class ApiHandlerTest(unittest.TestCase):
    def test_valid_briefing(self):
        result = lambda_handler(event(), None)
        self.assertEqual(result["statusCode"], 200)
        self.assertIn("Cache-Control", result["headers"])

    def test_all_five_weather_stations_are_available_in_fixture_mode(self):
        for region_id in ("dl-bmt", "dl-bh", "dn-gn", "ld-dl", "gl-pl"):
            with self.subTest(region_id=region_id):
                result = lambda_handler(
                    event(f"/regions/{region_id}/briefing"),
                    None,
                )
                self.assertEqual(result["statusCode"], 200)

    def test_invalid_region(self):
        result = lambda_handler(event("/regions/unknown/briefing"), None)
        self.assertEqual(result["statusCode"], 404)

    def test_invalid_route(self):
        result = lambda_handler(event("/regions/dak-lak/unknown"), None)
        self.assertEqual(result["statusCode"], 404)

    def test_method_not_allowed(self):
        result = {
            "rawPath": "/regions/dak-lak/briefing",
            "requestContext": {"http": {"method": "POST"}}
        }
        response = lambda_handler(result, None)
        self.assertEqual(response["statusCode"], 405)


if __name__ == "__main__":
    unittest.main()
