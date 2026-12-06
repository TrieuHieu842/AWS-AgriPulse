
import math
from datetime import datetime, timedelta


class ValidationError(ValueError):
    pass


def validate_number(value, field, minimum=None, maximum=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"{field}: invalid number")

    if not math.isfinite(value):
        raise ValidationError(f"{field}: non-finite number")

    if minimum is not None and value < minimum:
        raise ValidationError(f"{field}: below minimum")

    if maximum is not None and value > maximum:
        raise ValidationError(f"{field}: above maximum")

    return value


def validate_price(value):
    validate_number(value, "priceVndPerKg", 1)

    if not isinstance(value, int):
        raise ValidationError("Price must be an integer")

    return value


def validate_temperature(value):
    return validate_number(value, "temperature", -50, 60)


def validate_humidity(value):
    return validate_number(value, "humidity", 0, 100)


def validate_precipitation(value):
    return validate_number(value, "precipitation", 0)


def validate_probability(value):
    return validate_number(value, "probability", 0, 100)


def validate_wind_speed(value):
    return validate_number(value, "windSpeed", 0)


def validate_et0(value):
    return validate_number(value, "et0", 0)


def validate_coordinates(latitude, longitude):
    validate_number(latitude, "latitude", -90, 90)
    validate_number(longitude, "longitude", -180, 180)


def validate_timestamp(value):
    try:
        timestamp = datetime.fromisoformat(value)
    except (ValueError, TypeError):
        raise ValidationError("Invalid timestamp")

    if timestamp.utcoffset() != timedelta(0):
        raise ValidationError("Timestamp must be UTC")

    return timestamp


def validate_required(data, fields):
    for field in fields:
        if field not in data or data[field] is None:
            raise ValidationError(f"Missing field: {field}")


def validate_series(values, expected_count, field):
    if not isinstance(values, list):
        raise ValidationError(f"{field}: expected list")

    if len(values) != expected_count:
        raise ValidationError(f"{field}: invalid length")

    return values
