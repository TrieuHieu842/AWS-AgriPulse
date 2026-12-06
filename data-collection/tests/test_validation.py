
import pytest

from src.utils.validation import (
    ValidationError,
    validate_price,
    validate_temperature,
    validate_humidity,
    validate_precipitation,
    validate_probability,
    validate_wind_speed,
    validate_et0,
    validate_coordinates,
    validate_timestamp,
    validate_required,
    validate_series
)


@pytest.mark.parametrize("validator,value", [
    (validate_price, 72800),
    (validate_temperature, 29.7),
    (validate_humidity, 63),
    (validate_precipitation, 0),
    (validate_probability, 80),
    (validate_wind_speed, 5.6),
    (validate_et0, 3.5),
])
def test_valid_values(validator, value):
    assert validator(value) == value


@pytest.mark.parametrize("validator,value", [
    (validate_price, -100),
    (validate_price, 72800.5),
    (validate_price, True),
    (validate_temperature, 100),
    (validate_temperature, float("nan")),
    (validate_temperature, float("inf")),
    (validate_humidity, 120),
    (validate_precipitation, -1),
    (validate_probability, 101),
    (validate_wind_speed, -5),
    (validate_et0, -2),
    (validate_temperature, None),
])
def test_invalid_values(validator, value):
    with pytest.raises(ValidationError):
        validator(value)


def test_valid_coordinates():
    validate_coordinates(12.67, 108.04)


def test_invalid_coordinates():
    with pytest.raises(ValidationError):
        validate_coordinates(100, 108.04)


def test_valid_timestamp():
    validate_timestamp("2026-12-06T08:00:00Z")


def test_invalid_timestamp():
    with pytest.raises(ValidationError):
        validate_timestamp("2026-12-06T08:00:00")


def test_required_fields():
    validate_required({"temperature": 29.7}, ["temperature"])


def test_missing_fields():
    with pytest.raises(ValidationError):
        validate_required({}, ["temperature"])


def test_valid_series():
    assert validate_series([1, 2, 3], 3, "rain") == [1, 2, 3]


def test_invalid_series():
    with pytest.raises(ValidationError):
        validate_series([1, 2], 3, "rain")
