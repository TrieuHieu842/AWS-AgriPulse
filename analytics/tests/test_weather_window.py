"""Tests for TV2.04 Weather Window (Sliding Window without bridging missing hours)."""

from src.engines.weather_window import find_weather_windows


def test_contiguous_daytime_window_detected():
    # 07:00..10:00 VN = 00:00..03:00 UTC (4 hours dry daytime)
    forecast = {
        "fetchedAt": "2026-12-08T00:00:00Z",
        "hourly": [
            {"validTime": f"2026-12-08T0{h}:00:00Z", "rainProbabilityPct": 10, "precipitationMm": 0.0}
            for h in range(4)
        ],
    }
    res = find_weather_windows(forecast)
    assert res["status"] == "VALID"
    assert len(res["windows"]) == 1
    assert res["windows"][0]["durationHours"] == 4


def test_missing_hour_breaks_window_never_bridged():
    # 00:00, 01:00, (missing 02:00), 03:00, 04:00 UTC -> two 2h runs, neither >= 3h!
    forecast = {
        "fetchedAt": "2026-12-08T00:00:00Z",
        "hourly": [
            {"validTime": "2026-12-08T00:00:00Z", "rainProbabilityPct": 5, "precipitationMm": 0.0},
            {"validTime": "2026-12-08T01:00:00Z", "rainProbabilityPct": 5, "precipitationMm": 0.0},
            {"validTime": "2026-12-08T03:00:00Z", "rainProbabilityPct": 5, "precipitationMm": 0.0},
            {"validTime": "2026-12-08T04:00:00Z", "rainProbabilityPct": 5, "precipitationMm": 0.0},
        ],
    }
    res = find_weather_windows(forecast, min_hours=3)
    assert res["status"] == "VALID"
    assert res["windows"] == []
