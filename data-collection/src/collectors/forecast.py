
import hashlib
import json

from datetime import date, datetime, timedelta

from ..utils.retry import get_json
from ..utils.schema import weather_pk, utc_now, SCHEMA_VERSION
from ..utils.normalization import (
    normalize_timestamp,
    normalize_weather_fields
)
from ..utils.validation import (
    ValidationError,
    validate_temperature,
    validate_humidity,
    validate_precipitation,
    validate_probability,
    validate_wind_speed,
    validate_et0,
    validate_coordinates,
    validate_series
)

API_URL = "https://api.open-meteo.com/v1/forecast"
MODEL = "gfs_seamless"

HOURLY_FIELDS = {
    "temperature_2m": ("°C", validate_temperature),
    "relative_humidity_2m": ("%", validate_humidity),
    "precipitation_probability": ("%", validate_probability),
    "precipitation": ("mm", validate_precipitation),
    "wind_speed_10m": ("km/h", validate_wind_speed),
    "weather_code": ("wmo code", None)
}

DAILY_FIELDS = {
    "temperature_2m_max": ("°C", validate_temperature),
    "temperature_2m_min": ("°C", validate_temperature),
    "precipitation_sum": ("mm", validate_precipitation),
    "et0_fao_evapotranspiration": ("mm", validate_et0)
}


def normalize_series(data, units, fields, count, hourly):
    times = validate_series(data["time"], count, "time")

    for field, (unit, validator) in fields.items():
        if units.get(field) != unit:
            raise ValidationError(f"Invalid unit: {field}")

        validate_series(data[field], count, field)

    records = []
    previous_time = None

    for index, value in enumerate(times):
        if hourly:
            timestamp = normalize_timestamp(
                value, assume_utc=True
            )
            current_time = datetime.fromisoformat(timestamp)
            step = timedelta(hours=1)
        else:
            timestamp = date.fromisoformat(value).isoformat()
            current_time = date.fromisoformat(timestamp)
            step = timedelta(days=1)

        if previous_time is not None:
            if current_time - previous_time != step:
                raise ValidationError("Invalid time sequence")

        previous_time = current_time
        row = {}

        for field, (_, validator) in fields.items():
            item = data[field][index]

            if validator is not None:
                validator(item)
            elif type(item) is not int or item not in {
                0, 1, 2, 3, 45, 48, 51, 53, 55,
                56, 57, 61, 63, 65, 66, 67, 71,
                73, 75, 77, 80, 81, 82, 85, 86,
                95, 96, 99
            }:
                raise ValidationError("Invalid weather code")

            row[field] = item

        if not hourly:
            if row["temperature_2m_min"] > row["temperature_2m_max"]:
                raise ValidationError("Invalid temperature range")

        record = normalize_weather_fields(row)
        record["validTime" if hourly else "date"] = timestamp
        records.append(record)

    return records


def collect_forecast(region):
    region_id = region["weatherRegionId"]

    validate_coordinates(
        region["latitude"],
        region["longitude"]
    )

    params = {
        "latitude": region["latitude"],
        "longitude": region["longitude"],
        "hourly": ",".join(HOURLY_FIELDS),
        "daily": ",".join(DAILY_FIELDS),
        "forecast_days": 7,
        "models": MODEL,
        "temperature_unit": "celsius",
        "wind_speed_unit": "kmh",
        "precipitation_unit": "mm",
        "timezone": "GMT"
    }

    data = get_json(API_URL, params=params)

    if data.get("utc_offset_seconds") != 0:
        raise ValidationError("Expected UTC timezone")

    hourly = normalize_series(
        data["hourly"],
        data["hourly_units"],
        HOURLY_FIELDS,
        168,
        hourly=True
    )

    daily = normalize_series(
        data["daily"],
        data["daily_units"],
        DAILY_FIELDS,
        7,
        hourly=False
    )

    if hourly[0]["validTime"][:10] != daily[0]["date"]:
        raise ValidationError("Forecast dates do not match")

    business_data = {
        "weatherRegionId": region_id,
        "model": MODEL,
        "hourly": hourly,
        "daily": daily
    }

    snapshot_id = hashlib.sha256(
        json.dumps(
            business_data,
            sort_keys=True
        ).encode("utf-8")
    ).hexdigest()

    return {
        "PK": weather_pk(region_id, "FORECAST"),
        "SK": "LATEST",
        "schemaVersion": SCHEMA_VERSION,
        "isFixture": False,
        "weatherRegionId": region_id,
        "marketRegionId": region["marketRegionId"],
        "dataType": "FORECAST",
        "source": "open-meteo",
        "model": MODEL,
        "snapshotId": snapshot_id,
        "fetchedAt": utc_now(),
        "modelRunAt": None,
        "validFrom": hourly[0]["validTime"],
        "validTo": hourly[-1]["validTime"],
        "requestedLocation": {
            "latitude": region["latitude"],
            "longitude": region["longitude"]
        },
        "returnedLocation": {
            "latitude": data["latitude"],
            "longitude": data["longitude"]
        },
        "hourly": hourly,
        "daily": daily
    }
