
import pytest

from decimal import Decimal

from src.utils.normalization import (
    normalize_timestamp,
    normalize_weather_fields,
    to_dynamodb
)


def test_timestamp_utc():
    assert normalize_timestamp(
        "2026-12-06T08:00Z"
    ) == "2026-12-06T08:00:00Z"


def test_timestamp_timezone():
    assert normalize_timestamp(
        "2026-12-06T15:00:00+07:00"
    ) == "2026-12-06T08:00:00Z"


def test_timestamp_assume_utc():
    assert normalize_timestamp(
        "2026-12-06T08:00",
        assume_utc=True
    ) == "2026-12-06T08:00:00Z"


def test_timestamp_missing_timezone():
    with pytest.raises(ValueError):
        normalize_timestamp("2026-12-06T08:00")


def test_weather_fields():
    result = normalize_weather_fields({
        "temperature_2m": 29.7,
        "relative_humidity_2m": 63,
        "precipitation": 0
    })

    assert result == {
        "temperatureC": 29.7,
        "humidityPct": 63,
        "precipitationMm": 0
    }


def test_missing_value():
    result = normalize_weather_fields({
        "temperature_2m": None
    })

    assert result["temperatureC"] is None


def test_duplicate_fields():
    with pytest.raises(ValueError):
        normalize_weather_fields({
            "precipitation": 1,
            "precipitation_sum": 2
        })


def test_decimal():
    assert to_dynamodb(29.7) == Decimal("29.7")


def test_nested_data():
    result = to_dynamodb({
        "values": [29.7, 5.6, None]
    })

    assert result == {
        "values": [
            Decimal("29.7"),
            Decimal("5.6"),
            None
        ]
    }


def test_preserve_integer():
    assert type(to_dynamodb(72800)) is int


def test_invalid_number():
    with pytest.raises(ValueError):
        to_dynamodb(float("nan"))
