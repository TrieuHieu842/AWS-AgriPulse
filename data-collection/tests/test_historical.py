
import copy
import pytest

from datetime import date, timedelta

from src.collectors.historical import (
    collect_historical,
    get_date_range
)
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
    start, _ = get_date_range(7)
    start_date = date.fromisoformat(start)

    return {
        "latitude": 12.67,
        "longitude": 108.04,
        "utc_offset_seconds": 0,

        "daily_units": {
            "temperature_2m_max": "°C",
            "temperature_2m_min": "°C",
            "precipitation_sum": "mm",
            "et0_fao_evapotranspiration": "mm"
        },

        "daily": {
            "time": [
                (start_date + timedelta(days=i)).isoformat()
                for i in range(7)
            ],
            "temperature_2m_max": [30.0] * 7,
            "temperature_2m_min": [20.0] * 7,
            "precipitation_sum": [2.5] * 7,
            "et0_fao_evapotranspiration": [3.2] * 7
        }
    }


def mock_api(monkeypatch, data):
    monkeypatch.setattr(
        "src.collectors.historical.get_json",
        lambda *args, **kwargs: copy.deepcopy(data)
    )


def test_collect_success(monkeypatch, api_data):
    mock_api(monkeypatch, api_data)

    records = collect_historical(REGION, days=7)

    assert len(records) == 7
    assert records[0]["PK"] == "WEATHER#dl-bmt#REANALYSIS"
    assert records[0]["model"] == "era5"
    assert records[0]["dataType"] == "REANALYSIS"
    assert records[0]["modelRunAt"] is None


def test_date_keys(monkeypatch, api_data):
    mock_api(monkeypatch, api_data)

    records = collect_historical(REGION, days=7)

    for record in records:
        assert record["SK"] == f"DATE#{record['validDate']}"

    assert len({r["SK"] for r in records}) == 7


def test_normalized_fields(monkeypatch, api_data):
    mock_api(monkeypatch, api_data)

    records = collect_historical(REGION, days=7)
    weather = records[0]["weather"]

    assert weather["precipitationMm"] == 2.5
    assert weather["et0Mm"] == 3.2
    assert weather["temperatureMaxC"] == 30.0
    assert weather["temperatureMinC"] == 20.0


def test_same_snapshot(monkeypatch, api_data):
    mock_api(monkeypatch, api_data)

    first = collect_historical(REGION, days=7)
    second = collect_historical(REGION, days=7)

    assert first[0]["snapshotId"] == second[0]["snapshotId"]


def test_changed_snapshot(monkeypatch, api_data):
    mock_api(monkeypatch, api_data)

    first = collect_historical(REGION, days=7)

    api_data["daily"]["precipitation_sum"][0] = 5.0

    second = collect_historical(REGION, days=7)

    assert first[0]["snapshotId"] != second[0]["snapshotId"]
    assert first[1]["snapshotId"] == second[1]["snapshotId"]


@pytest.mark.parametrize("days", [1, 7, 60])
def test_date_range(days):
    start, end = get_date_range(days)

    difference = (
        date.fromisoformat(end) -
        date.fromisoformat(start)
    ).days

    assert difference + 1 == days


@pytest.mark.parametrize("days", [0, -1, 61, True])
def test_invalid_days(days):
    with pytest.raises(ValueError):
        get_date_range(days)


@pytest.mark.parametrize("field,value", [
    ("precipitation_sum", -1),
    ("et0_fao_evapotranspiration", -1),
    ("temperature_2m_max", None),
    ("temperature_2m_min", 100)
])
def test_invalid_values(
    monkeypatch, api_data, field, value
):
    api_data["daily"][field][0] = value
    mock_api(monkeypatch, api_data)

    with pytest.raises(ValidationError):
        collect_historical(REGION, days=7)


def test_invalid_length(monkeypatch, api_data):
    api_data["daily"]["precipitation_sum"].pop()
    mock_api(monkeypatch, api_data)

    with pytest.raises(ValidationError):
        collect_historical(REGION, days=7)


def test_invalid_timezone(monkeypatch, api_data):
    api_data["utc_offset_seconds"] = 25200
    mock_api(monkeypatch, api_data)

    with pytest.raises(ValidationError):
        collect_historical(REGION, days=7)


def test_invalid_unit(monkeypatch, api_data):
    api_data["daily_units"]["precipitation_sum"] = "inch"
    mock_api(monkeypatch, api_data)

    with pytest.raises(ValidationError):
        collect_historical(REGION, days=7)


def test_invalid_date_sequence(monkeypatch, api_data):
    api_data["daily"]["time"][1] = (
        api_data["daily"]["time"][0]
    )

    mock_api(monkeypatch, api_data)

    with pytest.raises(ValidationError):
        collect_historical(REGION, days=7)


def test_wrong_date_range(monkeypatch, api_data):
    api_data["daily"]["time"] = [
        (
            date.fromisoformat(value) - timedelta(days=1)
        ).isoformat()
        for value in api_data["daily"]["time"]
    ]

    mock_api(monkeypatch, api_data)

    with pytest.raises(ValidationError):
        collect_historical(REGION, days=7)
