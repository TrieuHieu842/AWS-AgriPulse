
import copy
import pytest

from src.collectors.current import collect_current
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
    return {
        "latitude": 12.688928,
        "longitude": 108.01631,
        "utc_offset_seconds": 0,
        "current_units": {
            "temperature_2m": "\u00b0C",
            "relative_humidity_2m": "%",
            "precipitation": "mm",
            "weather_code": "wmo code",
            "wind_speed_10m": "km/h"
        },
        "current": {
            "time": "2026-12-06T09:15",
            "interval": 900,
            "temperature_2m": 29.1,
            "relative_humidity_2m": 66,
            "precipitation": 0.0,
            "weather_code": 0,
            "wind_speed_10m": 4.0
        }
    }


def mock_api(monkeypatch, data):
    monkeypatch.setattr(
        "src.collectors.current.get_json",
        lambda *args, **kwargs: copy.deepcopy(data)
    )


def test_collect_success(monkeypatch, api_data):
    mock_api(monkeypatch, api_data)

    result = collect_current(REGION)

    assert result["PK"] == "WEATHER#dl-bmt#CURRENT"
    assert result["SK"] == "LATEST"
    assert result["weather"]["temperatureC"] == 29.1
    assert result["weather"]["humidityPct"] == 66
    assert result["validTime"] == "2026-12-06T09:15:00Z"
    assert result["modelRunAt"] is None


def test_same_snapshot(monkeypatch, api_data):
    mock_api(monkeypatch, api_data)

    first = collect_current(REGION)
    second = collect_current(REGION)

    assert first["snapshotId"] == second["snapshotId"]


def test_changed_snapshot(monkeypatch, api_data):
    mock_api(monkeypatch, api_data)
    first = collect_current(REGION)

    api_data["current"]["temperature_2m"] = 30.0

    second = collect_current(REGION)

    assert first["snapshotId"] != second["snapshotId"]


@pytest.mark.parametrize("field,value", [
    ("temperature_2m", None),
    ("relative_humidity_2m", 120),
    ("precipitation", -1),
    ("wind_speed_10m", -5),
    ("weather_code", 999)
])
def test_invalid_weather(
    monkeypatch, api_data, field, value
):
    api_data["current"][field] = value
    mock_api(monkeypatch, api_data)

    with pytest.raises(ValidationError):
        collect_current(REGION)


def test_invalid_timezone(monkeypatch, api_data):
    api_data["utc_offset_seconds"] = 25200
    mock_api(monkeypatch, api_data)

    with pytest.raises(ValidationError):
        collect_current(REGION)


def test_invalid_unit(monkeypatch, api_data):
    api_data["current_units"]["temperature_2m"] = "F"
    mock_api(monkeypatch, api_data)

    with pytest.raises(ValidationError):
        collect_current(REGION)


def test_missing_field(monkeypatch, api_data):
    del api_data["current"]["temperature_2m"]
    mock_api(monkeypatch, api_data)

    with pytest.raises(ValidationError):
        collect_current(REGION)
