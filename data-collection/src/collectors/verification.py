
import hashlib
import json

from datetime import datetime, timedelta
from statistics import mean

from ..utils.retry import get_json
from ..utils.schema import (
    verification_pk,
    date_key,
    utc_now,
    SCHEMA_VERSION
)
from ..utils.normalization import normalize_timestamp
from ..utils.validation import (
    ValidationError,
    validate_coordinates,
    validate_temperature,
    validate_precipitation
)
from .historical import get_date_range


PREVIOUS_URL = (
    "https://previous-runs-api.open-meteo.com/v1/forecast"
)

HISTORICAL_URL = (
    "https://archive-api.open-meteo.com/v1/archive"
)

MODEL = "gfs_seamless"
REFERENCE_MODEL = "era5"
LEADS = (24, 48, 72)

VARIABLES = ("temperature_2m", "precipitation")


def fetch_previous(region, start, end):
    fields = [
        f"{variable}_previous_day{lead // 24}"
        for lead in LEADS
        for variable in VARIABLES
    ]

    return get_json(PREVIOUS_URL, params={
        "latitude": region["latitude"],
        "longitude": region["longitude"],
        "start_date": start,
        "end_date": end,
        "hourly": ",".join(fields),
        "models": MODEL,
        "temperature_unit": "celsius",
        "precipitation_unit": "mm",
        "timezone": "GMT"
    })


def fetch_reference(region, start, end):
    return get_json(HISTORICAL_URL, params={
        "latitude": region["latitude"],
        "longitude": region["longitude"],
        "start_date": start,
        "end_date": end,
        "hourly": ",".join(VARIABLES),
        "models": REFERENCE_MODEL,
        "temperature_unit": "celsius",
        "precipitation_unit": "mm",
        "timezone": "GMT"
    })


def build_index(data, fields):
    if data.get("utc_offset_seconds") != 0:
        raise ValidationError("Expected UTC timezone")

    hourly = data["hourly"]
    units = data["hourly_units"]
    times = hourly["time"]

    for field in fields:
        expected_unit = (
            "°C" if field.startswith("temperature")
            else "mm"
        )

        if units.get(field) != expected_unit:
            raise ValidationError(f"Invalid unit: {field}")

        if len(hourly[field]) != len(times):
            raise ValidationError(f"Invalid length: {field}")

    result = {}

    for index, value in enumerate(times):
        timestamp = normalize_timestamp(
            value, assume_utc=True
        )

        if timestamp in result:
            raise ValidationError("Duplicate timestamp")

        result[timestamp] = {
            field: hourly[field][index]
            for field in fields
        }

    return result


def build_daily_pair(
    day, lead, forecast_index, reference_index
):
    forecast_temp = []
    forecast_rain = []
    reference_temp = []
    reference_rain = []

    start = datetime.fromisoformat(day)

    temp_field = f"temperature_2m_previous_day{lead // 24}"
    rain_field = f"precipitation_previous_day{lead // 24}"

    for hour in range(24):
        timestamp = normalize_timestamp(
            (start + timedelta(hours=hour)).isoformat(),
            assume_utc=True
        )

        forecast = forecast_index.get(timestamp)
        reference = reference_index.get(timestamp)

        if forecast is None or reference is None:
            continue

        ft = forecast[temp_field]
        fr = forecast[rain_field]
        rt = reference["temperature_2m"]
        rr = reference["precipitation"]

        try:
            validate_temperature(ft)
            validate_temperature(rt)
            validate_precipitation(fr)
            validate_precipitation(rr)

        except ValidationError:
            continue

        forecast_temp.append(ft)
        forecast_rain.append(fr)
        reference_temp.append(rt)
        reference_rain.append(rr)

    paired_hours = len(forecast_temp)

    if paired_hours != 24:
        return {
            "status": "INSUFFICIENT_DATA",
            "pairedHours": paired_hours,
            "expectedHours": 24,
            "missingReason": "INCOMPLETE_HOURLY_PAIRS",
            "forecast": None,
            "reference": None
        }

    return {
        "status": "VALID",
        "pairedHours": 24,
        "expectedHours": 24,
        "missingReason": None,

        "forecast": {
            "temperatureMeanC": round(mean(forecast_temp), 3),
            "precipitationMm": round(sum(forecast_rain), 3)
        },

        "reference": {
            "temperatureMeanC": round(mean(reference_temp), 3),
            "precipitationMm": round(sum(reference_rain), 3)
        }
    }


def collect_verification(region, days=7):
    region_id = region["weatherRegionId"]

    validate_coordinates(
        region["latitude"],
        region["longitude"]
    )

    start, end = get_date_range(days)

    previous = fetch_previous(region, start, end)
    reference = fetch_reference(region, start, end)

    previous_fields = [
        f"{variable}_previous_day{lead // 24}"
        for lead in LEADS
        for variable in VARIABLES
    ]

    forecast_index = build_index(
        previous, previous_fields
    )

    reference_index = build_index(
        reference, VARIABLES
    )

    records = []
    fetched_at = utc_now()
    start_date = datetime.fromisoformat(start)

    for lead in LEADS:
        for offset in range(days):
            day = (
                start_date + timedelta(days=offset)
            ).date().isoformat()

            pair = build_daily_pair(
                day,
                lead,
                forecast_index,
                reference_index
            )

            business_data = {
                "weatherRegionId": region_id,
                "model": MODEL,
                "referenceModel": REFERENCE_MODEL,
                "leadHours": lead,
                "validDate": day,
                **pair
            }

            snapshot_id = hashlib.sha256(
                json.dumps(
                    business_data,
                    sort_keys=True
                ).encode("utf-8")
            ).hexdigest()

            records.append({
                "PK": verification_pk(
                    region_id, MODEL, lead
                ),
                "SK": date_key(day),
                "schemaVersion": SCHEMA_VERSION,
                "isFixture": False,
                "marketRegionId": region["marketRegionId"],
                "dataType": "VERIFICATION",
                "source": "open-meteo-previous-runs",
                "referenceSource": "open-meteo-historical",
                "referenceType": "REANALYSIS",
                "timezone": "UTC",
                "modelRunAt": None,
                "snapshotId": snapshot_id,
                "fetchedAt": fetched_at,
                **business_data
            })

    return records
