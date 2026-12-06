
import copy
import pytest

from datetime import datetime, timedelta

from src.collectors.forecast import collect_forecast
from src.utils.validation import ValidationError


REGION = {
    "weatherRegionId": "dl-bmt",
    "marketRegionId": "dak-lak",
    "name": "Buon Ma Thuot",
    "latitude": 12.67,
    "longitude": 108.04
}


@pytest.fixture
def api_data():
    start = datetime(2026, 12, 6)

    return {
        "latitude": 12.688928,
        "longitude": 108.01631,
        "utc_offset_seconds": 0,

        "hourly_units": {
            "temperature_2m": "°C",
            "relative_humidity_2m": "%",
            "precipitation_probability": "%",
            "precipitation": "mm",
            "wind_speed_10m": "km/h",
            "weather_code": "wmo code"
        },

        "hourly": {
            "time": [
                (start + timedelta(hours=i)).isoformat()
                for i in range(168)
            ],
            "temperature_2m": [28.5] * 168,
            "relative_humidity_2m": [70] * 168,
            "precipitation_probability": [30] * 168,
            "precipitation": [0.2] * 168,
            "wind_speed_10m": [5.5] * 168,
            "weather_code": [2] * 168
        },

        "daily_units": {
            "temperature_2m_max": "°C",
            "temperature_2m_min": "°C",
            "precipitation_sum": "mm",
            "et0_fao_evapotranspiration": "mm"
        },

        "daily": {
            "time": [
                (start + timedelta(days=i))
                .date().isoformat()
                for i in range(7)
            ],
            "temperature_2m_max": [30.0] * 7,
            "temperature_2m_min": [20.0] * 7,
            "precipitation_sum": [4.8] * 7,
            "et0_fao_evapotranspiration": [3.5] * 7
        }
    }


def mock_api(monkeypatch, data):
    monkeypatch.setattr(
        "src.collectors.forecast.get_json",
        lambda *args, **kwargs: copy.deepcopy(data)
    )


def test_collect_success(monkeypatch, api_data):
    mock_api(monkeypatch, api_data)
    result = collect_forecast(REGION)

    assert result["PK"] == "WEATHER#dl-bmt#FORECAST"
    assert result["SK"] == "LATEST"
    assert result["model"] == "gfs_seamless"
    assert len(result["hourly"]) == 168
    assert len(result["daily"]) == 7
    assert result["modelRunAt"] is None


def test_normalized_fields(monkeypatch, api_data):
    mock_api(monkeypatch, api_data)
    result = collect_forecast(REGION)

    assert result["hourly"][0]["temperatureC"] == 28.5
    assert result["hourly"][0]["rainProbabilityPct"] == 30
    assert result["daily"][0]["et0Mm"] == 3.5


def test_same_snapshot(monkeypatch, api_data):
    mock_api(monkeypatch, api_data)

    first = collect_forecast(REGION)
    second = collect_forecast(REGION)

    assert first["snapshotId"] == second["snapshotId"]


def test_changed_snapshot(monkeypatch, api_data):
    mock_api(monkeypatch, api_data)
    first = collect_forecast(REGION)

    api_data["hourly"]["temperature_2m"][0] = 29.0

    second = collect_forecast(REGION)

    assert first["snapshotId"] != second["snapshotId"]


@pytest.mark.parametrize("field,value", [
    ("temperature_2m", None),
    ("relative_humidity_2m", 110),
    ("precipitation_probability", 101),
    ("precipitation", -1),
    ("wind_speed_10m", -5),
    ("weather_code", 999)
])
def test_invalid_hourly(
    monkeypatch, api_data, field, value
):
    api_data["hourly"][field][0] = value
    mock_api(monkeypatch, api_data)

    with pytest.raises(ValidationError):
        collect_forecast(REGION)


def test_invalid_length(monkeypatch, api_data):
    api_data["hourly"]["temperature_2m"].pop()
    mock_api(monkeypatch, api_data)

    with pytest.raises(ValidationError):
        collect_forecast(REGION)


def test_invalid_daily_temperature(monkeypatch, api_data):
    api_data["daily"]["temperature_2m_min"][0] = 40
    mock_api(monkeypatch, api_data)

    with pytest.raises(ValidationError):
        collect_forecast(REGION)


def test_invalid_timezone(monkeypatch, api_data):
    api_data["utc_offset_seconds"] = 25200
    mock_api(monkeypatch, api_data)

    with pytest.raises(ValidationError):
        collect_forecast(REGION)


def test_invalid_unit(monkeypatch, api_data):
    api_data["hourly_units"]["temperature_2m"] = "F"
    mock_api(monkeypatch, api_data)

    with pytest.raises(ValidationError):
        collect_forecast(REGION)


def test_invalid_time_sequence(monkeypatch, api_data):
    api_data["hourly"]["time"][1] = (
        api_data["hourly"]["time"][0]
    )
    mock_api(monkeypatch, api_data)

    with pytest.raises(ValidationError):
        collect_forecast(REGION)
