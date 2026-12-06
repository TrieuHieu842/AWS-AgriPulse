
from datetime import datetime, timezone, date

SCHEMA_VERSION = 1


def utc_now():
    return datetime.now(timezone.utc).isoformat().replace(
        "+00:00", "Z"
    )


def date_key(value):
    return f"DATE#{date.fromisoformat(value).isoformat()}"


def price_pk(market_region_id, series_id):
    return f"PRICE#{market_region_id}#{series_id}"


def weather_pk(weather_region_id, data_type):
    if data_type not in {
        "CURRENT", "FORECAST", "REANALYSIS"
    }:
        raise ValueError(f"Invalid data type: {data_type}")

    return f"WEATHER#{weather_region_id}#{data_type}"


def verification_pk(weather_region_id, model, lead_hours):
    if lead_hours not in {24, 48, 72}:
        raise ValueError(f"Invalid lead hours: {lead_hours}")

    return f"VERIFY#{weather_region_id}#{model}#{lead_hours}"


def snapshot_sk(snapshot_id):
    return f"SNAPSHOT#{snapshot_id}"
