
import pytest

from datetime import datetime, timedelta

from src.collectors.verification import (
    build_index,
    build_daily_pair,
    collect_verification
)
from src.utils.validation import ValidationError


REGION = {
    "weatherRegionId": "dl-bmt",
    "marketRegionId": "dak-lak",
    "latitude": 12.67,
    "longitude": 108.04
}

DAY = "2026-11-29"


@pytest.fixture
def api_data():
    start = datetime.fromisoformat(DAY)

    times = [
        (start + timedelta(hours=i)).isoformat()
        for i in range(24)
    ]

    previous = {
        "utc_offset_seconds": 0,
        "hourly_units": {},
        "hourly": {"time": times.copy()}
    }

    reference = {
        "utc_offset_seconds": 0,
        "hourly_units": {
            "temperature_2m": "°C",
            "precipitation": "mm"
        },
        "hourly": {
            "time": times.copy(),
            "temperature_2m": [26.0] * 24,
            "precipitation": [0.1] * 24
        }
    }

    for lead in (1, 2, 3):
        temp = f"temperature_2m_previous_day{lead}"
        rain = f"precipitation_previous_day{lead}"

        previous["hourly_units"][temp] = "°C"
        previous["hourly_units"][rain] = "mm"

        previous["hourly"][temp] = [27.0] * 24
        previous["hourly"][rain] = [0.2] * 24

    return previous, reference


def mock_api(monkeypatch, api_data):
    previous, reference = api_data

    monkeypatch.setattr(
        "src.collectors.verification.get_date_range",
        lambda days: (DAY, DAY)
    )

    monkeypatch.setattr(
        "src.collectors.verification.fetch_previous",
        lambda *args: previous
    )

    monkeypatch.setattr(
        "src.collectors.verification.fetch_reference",
        lambda *args: reference
    )


def test_collect_success(monkeypatch, api_data):
    mock_api(monkeypatch, api_data)

    records = collect_verification(REGION, days=1)

    assert len(records) == 3
    assert all(r["status"] == "VALID" for r in records)
    assert all(r["pairedHours"] == 24 for r in records)


@pytest.mark.parametrize("lead", [24, 48, 72])
def test_verification_keys(monkeypatch, api_data, lead):
    mock_api(monkeypatch, api_data)

    records = collect_verification(REGION, days=1)

    record = next(
        r for r in records if r["leadHours"] == lead
    )

    assert record["PK"] == (
        f"VERIFY#dl-bmt#gfs_seamless#{lead}"
    )

    assert record["SK"] == f"DATE#{DAY}"


def test_daily_aggregation(monkeypatch, api_data):
    mock_api(monkeypatch, api_data)

    record = collect_verification(REGION, days=1)[0]

    assert record["forecast"]["temperatureMeanC"] == 27.0
    assert record["reference"]["temperatureMeanC"] == 26.0

    assert record["forecast"]["precipitationMm"] == 4.8
    assert record["reference"]["precipitationMm"] == 2.4


def test_missing_value(monkeypatch, api_data):
    previous, _ = api_data

    previous["hourly"][
        "temperature_2m_previous_day1"
    ][0] = None

    mock_api(monkeypatch, api_data)

    record = collect_verification(REGION, days=1)[0]

    assert record["status"] == "INSUFFICIENT_DATA"
    assert record["pairedHours"] == 23
    assert record["forecast"] is None
    assert record["reference"] is None


def test_invalid_precipitation(monkeypatch, api_data):
    previous, _ = api_data

    previous["hourly"][
        "precipitation_previous_day1"
    ][0] = -1

    mock_api(monkeypatch, api_data)

    record = collect_verification(REGION, days=1)[0]

    assert record["status"] == "INSUFFICIENT_DATA"


def test_missing_timestamp():
    result = build_daily_pair(DAY, 24, {}, {})

    assert result["pairedHours"] == 0
    assert result["status"] == "INSUFFICIENT_DATA"


def test_duplicate_timestamp(api_data):
    _, reference = api_data

    reference["hourly"]["time"][1] = (
        reference["hourly"]["time"][0]
    )

    with pytest.raises(ValidationError):
        build_index(
            reference,
            ["temperature_2m", "precipitation"]
        )


def test_invalid_timezone(api_data):
    _, reference = api_data
    reference["utc_offset_seconds"] = 25200

    with pytest.raises(ValidationError):
        build_index(reference, ["temperature_2m"])


def test_invalid_unit(api_data):
    _, reference = api_data
    reference["hourly_units"]["temperature_2m"] = "F"

    with pytest.raises(ValidationError):
        build_index(reference, ["temperature_2m"])


def test_invalid_length(api_data):
    _, reference = api_data
    reference["hourly"]["temperature_2m"].pop()

    with pytest.raises(ValidationError):
        build_index(reference, ["temperature_2m"])


def test_same_snapshot(monkeypatch, api_data):
    mock_api(monkeypatch, api_data)

    first = collect_verification(REGION, days=1)
    second = collect_verification(REGION, days=1)

    assert first[0]["snapshotId"] == second[0]["snapshotId"]


def test_changed_snapshot(monkeypatch, api_data):
    mock_api(monkeypatch, api_data)

    first = collect_verification(REGION, days=1)

    previous, _ = api_data
    previous["hourly"][
        "temperature_2m_previous_day1"
    ][0] = 30.0

    second = collect_verification(REGION, days=1)

    assert first[0]["snapshotId"] != second[0]["snapshotId"]
