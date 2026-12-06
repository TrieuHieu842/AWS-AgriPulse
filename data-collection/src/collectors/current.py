
import hashlib
import json

from ..utils.retry import get_json
from ..utils.schema import weather_pk, utc_now, SCHEMA_VERSION
from ..utils.normalization import (
    normalize_timestamp,
    normalize_weather_fields
)
from ..utils.validation import (
    ValidationError,
    validate_required,
    validate_temperature,
    validate_humidity,
    validate_precipitation,
    validate_wind_speed,
    validate_coordinates
)

API_URL = "https://api.open-meteo.com/v1/forecast"

EXPECTED_UNITS = {
    "temperature_2m": "°C",
    "relative_humidity_2m": "%",
    "precipitation": "mm",
    "weather_code": "wmo code",
    "wind_speed_10m": "km/h"
}


def collect_current(region):
    region_id = region["weatherRegionId"]

    validate_coordinates(
        region["latitude"],
        region["longitude"]
    )

    params = {
        "latitude": region["latitude"],
        "longitude": region["longitude"],
        "current": ",".join(EXPECTED_UNITS),
        "temperature_unit": "celsius",
        "wind_speed_unit": "kmh",
        "precipitation_unit": "mm",
        "timezone": "GMT"
    }

    data = get_json(API_URL, params=params)

    if data.get("utc_offset_seconds") != 0:
        raise ValidationError("Expected UTC timezone")

    current = data["current"]
    units = data["current_units"]

    validate_required(
        current,
        ["time", "interval", *EXPECTED_UNITS]
    )

    for field, unit in EXPECTED_UNITS.items():
        if units.get(field) != unit:
            raise ValidationError(
                f"Invalid unit: {field}"
            )

    validate_temperature(current["temperature_2m"])
    validate_humidity(current["relative_humidity_2m"])
    validate_precipitation(current["precipitation"])
    validate_wind_speed(current["wind_speed_10m"])

    weather_code = current["weather_code"]

    if type(weather_code) is not int or weather_code not in {
        0, 1, 2, 3, 45, 48, 51, 53, 55,
        56, 57, 61, 63, 65, 66, 67, 71,
        73, 75, 77, 80, 81, 82, 85, 86,
        95, 96, 99
    }:
        raise ValidationError("Invalid weather code")

    valid_time = normalize_timestamp(
        current["time"], assume_utc=True
    )

    weather = normalize_weather_fields(current)

    business_data = {
        "weatherRegionId": region_id,
        "validTime": valid_time,
        "intervalSeconds": current["interval"],
        "weather": weather
    }

    snapshot_id = hashlib.sha256(
        json.dumps(
            business_data,
            sort_keys=True
        ).encode("utf-8")
    ).hexdigest()

    return {
        "PK": weather_pk(region_id, "CURRENT"),
        "SK": "LATEST",
        "schemaVersion": SCHEMA_VERSION,
        "isFixture": False,
        "weatherRegionId": region_id,
        "marketRegionId": region["marketRegionId"],
        "dataType": "CURRENT",
        "source": "open-meteo",
        "snapshotId": snapshot_id,
        "fetchedAt": utc_now(),
        "validTime": valid_time,
        "modelRunAt": None,
        "intervalSeconds": current["interval"],
        "requestedLocation": {
            "latitude": region["latitude"],
            "longitude": region["longitude"]
        },
        "returnedLocation": {
            "latitude": data["latitude"],
            "longitude": data["longitude"]
        },
        "weather": weather
    }
