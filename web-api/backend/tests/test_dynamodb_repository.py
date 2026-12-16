import sys
import unittest
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from src.repositories.dynamodb_repository import DynamoDBRepository


class FakeTable:
    def __init__(self, items):
        self.items = items
        self.requested_keys = []

    def get_item(self, Key):
        self.requested_keys.append(Key)
        return {"Item": self.items.get((Key["PK"], Key["SK"]))}


class DynamoDBRepositoryTest(unittest.TestCase):
    def setUp(self):
        self.repository = DynamoDBRepository.__new__(DynamoDBRepository)
        self.repository.configuration_table = FakeTable({
            ("REGIONS", "REGION#dl-bmt"): {
                "PK": "REGIONS",
                "SK": "REGION#dl-bmt",
                "weatherRegionId": "dl-bmt",
                "marketRegionId": "dak-lak",
            },
            ("REGIONS", "REGION#gl-pl"): {
                "PK": "REGIONS",
                "SK": "REGION#gl-pl",
                "weatherRegionId": "gl-pl",
                "marketRegionId": "gia-lai",
            },
            ("REGIONS", "REGION#dl-bh"): {
                "PK": "REGIONS",
                "SK": "REGION#dl-bh",
                "weatherRegionId": "dl-bh",
                "marketRegionId": "dak-lak",
            },
            ("REGIONS", "REGION#dn-gn"): {
                "PK": "REGIONS",
                "SK": "REGION#dn-gn",
                "weatherRegionId": "dn-gn",
                "marketRegionId": "dak-nong",
            },
            ("REGIONS", "REGION#ld-dl"): {
                "PK": "REGIONS",
                "SK": "REGION#ld-dl",
                "weatherRegionId": "ld-dl",
                "marketRegionId": "lam-dong",
            },
        })
        self.repository.insights_table = FakeTable({
            ("REGION#dl-bmt", "BRIEFING#LATEST"): {
                "PK": "REGION#dl-bmt",
                "SK": "BRIEFING#LATEST",
                "regionId": "dl-bmt",
                "weatherRegionId": "dl-bmt",
                "marketRegionId": "dak-lak",
                "version": 2,
                "status": "FRESH",
                "price": {
                    "latestPrice": 105000,
                    "previousPrice": 104000,
                    "deltaVndPerKg": 1000,
                    "deltaPct": 0.96,
                    "sma7": 104500,
                    "sma30": None,
                    "currency": "VND",
                    "unit": "kg",
                },
                "weather": {
                    "current": {
                        "temperatureC": 26,
                        "precipitationMm": 0,
                        "humidityPct": 75,
                        "windSpeedKmh": 8,
                        "weatherCode": 0,
                    },
                    "currentValidTime": "2026-12-12T14:00:00Z",
                    "currentSource": "Open-Meteo",
                    "forecastHourly": [{
                        "validTime": "2026-12-12T15:00:00Z",
                        "temperatureC": 25,
                        "precipitationMm": 0,
                        "humidityPct": 76,
                        "windSpeedKmh": 7,
                    }],
                },
                "weatherWindows": {
                    "status": "VALID",
                    "windows": [{
                        "startTime": "2026-12-12T00:00:00Z",
                        "startTimeVn": "2026-12-12T07:00:00+07:00",
                        "endTime": "2026-12-12T11:00:00Z",
                        "endTimeVn": "2026-12-12T18:00:00+07:00",
                        "durationHours": 11,
                        "totalPrecipitationMm": 0,
                        "maxRainProbabilityPct": 0,
                        "note": "Khung tham khảo kỹ thuật.",
                    }],
                },
                "advice": [{
                    "ruleId": "RULE-1",
                    "message": "Test advice",
                    "sensitiveToRain": True,
                }],
                "verification": {
                    "minSamples": 30,
                    "rainThresholdMm": 1,
                    "leads": {
                        "24": {
                            "leadHours": 24,
                            "model": "gfs_seamless",
                            "n": 35,
                            "accuracyPct": 82.5,
                            "recallPct": 70,
                            "maeTempC": 1.2,
                            "maeRainMm": 2.4,
                            "dateRange": {
                                "startDate": "2026-11-01",
                                "endDate": "2026-12-01",
                            },
                        },
                    },
                },
                "waterBalance": {
                    "latestReferenceDate": "2026-12-05",
                    "referenceType": "REANALYSIS",
                    "windows": {
                        "7": {
                            "startDate": "2026-11-29",
                            "endDate": "2026-12-05",
                            "windowDays": 7,
                            "n": 7,
                            "totalEt0Mm": 25,
                            "totalRainMm": 10,
                            "differenceMm": 15,
                            "lagDays": 7,
                        },
                        "14": {
                            "startDate": "2026-11-22",
                            "endDate": "2026-12-05",
                            "windowDays": 14,
                            "n": 14,
                            "totalEt0Mm": 50,
                            "totalRainMm": 25,
                            "differenceMm": 25,
                            "lagDays": 7,
                        },
                    },
                },
            },
        })

    def test_region_uses_representative_weather_station_key(self):
        region = self.repository.get_region("dak-lak")

        self.assertEqual(region["weatherRegionId"], "dl-bmt")
        self.assertEqual(
            self.repository.configuration_table.requested_keys,
            [{"PK": "REGIONS", "SK": "REGION#dl-bmt"}],
        )

    def test_all_five_weather_stations_use_station_partition_keys(self):
        expected = {
            "dl-bmt": ("REGION#dl-bmt", "dak-lak"),
            "dl-bh": ("REGION#dl-bh", "dak-lak"),
            "dn-gn": ("REGION#dn-gn", "dak-nong"),
            "ld-dl": ("REGION#ld-dl", "lam-dong"),
            "gl-pl": ("REGION#gl-pl", "gia-lai"),
        }

        for region_id, (sk, market_region_id) in expected.items():
            with self.subTest(region_id=region_id):
                region = self.repository.get_region(region_id)
                self.assertEqual(region["SK"], sk)
                self.assertEqual(region["marketRegionId"], market_region_id)

    def test_unknown_region_returns_none(self):
        self.assertIsNone(self.repository.get_region("unknown"))
        self.assertEqual(self.repository.configuration_table.requested_keys, [])

    def test_briefing_maps_int_schema_to_public_contract(self):
        briefing = self.repository.get_data("dak-lak", "briefing")

        self.assertEqual(briefing["regionId"], "dak-lak")
        self.assertEqual(briefing["price"]["currentPrice"], 105000)
        self.assertEqual(briefing["price"]["change"], 1000)
        self.assertEqual(briefing["weather"]["humidityPercent"], 75)
        self.assertEqual(
            briefing["weather"]["forecastHourly"][0]["validTime"],
            "2026-12-12T15:00:00Z",
        )
        self.assertTrue(briefing["advice"][0]["sensitive"])
        self.assertEqual(
            briefing["weatherWindows"]["windows"][0]["durationHours"],
            11,
        )
        self.assertEqual(briefing["verification"]["leads"][0]["leadHours"], 24)
        self.assertEqual(briefing["verification"]["leads"][0]["accuracy"], 82.5)
        self.assertEqual(briefing["waterBalance"]["windows"]["7"]["ET0"], 25)
        self.assertEqual(briefing["waterBalance"]["windows"]["14"]["rain"], 25)

    def test_missing_latest_briefing_returns_none(self):
        self.assertIsNone(self.repository.get_data("gia-lai", "briefing"))


if __name__ == "__main__":
    unittest.main()
