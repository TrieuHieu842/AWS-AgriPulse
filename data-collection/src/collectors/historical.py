
import hashlib
import json

from datetime import date, datetime, timedelta, timezone

from ..utils.retry import get_json
from ..utils.schema import (
    weather_pk,
    date_key,
    utc_now,
    SCHEMA_VERSION
)
from ..utils.validation import (
    ValidationError,
    validate_coordinates
)
from .forecast import normalize_series, DAILY_FIELDS


API_URL = "https://archive-api.open-meteo.com/v1/archive"
MODEL = "era5"
DATA_DELAY_DAYS = 7


def get_date_range(days=7):
    if type(days) is not int or not 1 <= days <= 60:
        raise ValueError("Days must be between 1 and 60")

    today = datetime.now(timezone.utc).date()

    end_date = today - timedelta(days=DATA_DELAY_DAYS)
    start_date = end_date - timedelta(days=days - 1)

    return start_date.isoformat(), end_date.isoformat()


def collect_historical(region, days=7):
    region_id = region["weatherRegionId"]

    validate_coordinates(
        region["latitude"],
        region["longitude"]
    )

    start_date, end_date = get_date_range(days)

    params = {
        "latitude": region["latitude"],
        "longitude": region["longitude"],
        "start_date": start_date,
        "end_date": end_date,
        "daily": ",".join(DAILY_FIELDS),
        "models": MODEL,
        "temperature_unit": "celsius",
        "precipitation_unit": "mm",
        "timezone": "GMT"
    }

    data = get_json(API_URL, params=params)

    if data.get("utc_offset_seconds") != 0:
        raise ValidationError("Expected UTC timezone")

    daily = normalize_series(
        data["daily"],
        data["daily_units"],
        DAILY_FIELDS,
        days,
        hourly=False
    )

    if daily[0]["date"] != start_date:
        raise ValidationError("Invalid start date")

    if daily[-1]["date"] != end_date:
        raise ValidationError("Invalid end date")

    records = []
    fetched_at = utc_now()

    for item in daily:
        business_data = {
            "weatherRegionId": region_id,
            "model": MODEL,
            "date": item["date"],
            "weather": {
                key: value
                for key, value in item.items()
                if key != "date"
            }
        }

        snapshot_id = hashlib.sha256(
            json.dumps(
                business_data,
                sort_keys=True
            ).encode("utf-8")
        ).hexdigest()

        record = {
            "PK": weather_pk(region_id, "REANALYSIS"),
            "SK": date_key(item["date"]),
            "schemaVersion": SCHEMA_VERSION,
            "isFixture": False,
            "weatherRegionId": region_id,
            "marketRegionId": region["marketRegionId"],
            "dataType": "REANALYSIS",
            "source": "open-meteo",
            "model": MODEL,
            "snapshotId": snapshot_id,
            "fetchedAt": fetched_at,
            "validDate": item["date"],
            "modelRunAt": None,
            "timezone": "UTC",
            "requestedLocation": {
                "latitude": region["latitude"],
                "longitude": region["longitude"]
            },
            "returnedLocation": {
                "latitude": data["latitude"],
                "longitude": data["longitude"]
            },
            "weather": business_data["weather"]
        }

        records.append(record)

    return records
