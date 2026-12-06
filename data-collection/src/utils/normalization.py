
import math

from decimal import Decimal
from datetime import datetime, timezone


WEATHER_FIELD_MAP = {
    "temperature_2m": "temperatureC",
    "relative_humidity_2m": "humidityPct",
    "precipitation": "precipitationMm",
    "precipitation_sum": "precipitationMm",
    "precipitation_probability": "rainProbabilityPct",
    "wind_speed_10m": "windSpeedKmh",
    "weather_code": "weatherCode",
    "et0_fao_evapotranspiration": "et0Mm",
    "temperature_2m_max": "temperatureMaxC",
    "temperature_2m_min": "temperatureMinC"
}


def normalize_timestamp(value, assume_utc=False):
    timestamp = datetime.fromisoformat(value)

    if timestamp.tzinfo is None:
        if not assume_utc:
            raise ValueError("Missing timezone")

        timestamp = timestamp.replace(
            tzinfo=timezone.utc
        )

    return timestamp.astimezone(
        timezone.utc
    ).isoformat().replace("+00:00", "Z")


def normalize_weather_fields(data):
    result = {}

    for source, target in WEATHER_FIELD_MAP.items():
        if source in data:
            if target in result:
                raise ValueError(
                    f"Duplicate target field: {target}"
                )

            result[target] = data[source]

    return result


def to_dynamodb(value):
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("Non-finite number")

        return Decimal(str(value))

    if isinstance(value, dict):
        return {
            key: to_dynamodb(item)
            for key, item in value.items()
        }

    if isinstance(value, list):
        return [
            to_dynamodb(item)
            for item in value
        ]

    return value
