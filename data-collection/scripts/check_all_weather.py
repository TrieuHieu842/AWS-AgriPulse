
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import requests


# ==============================
# 1. Configuration
# ==============================

BASE_DIR = Path(__file__).resolve().parent.parent

REGIONS_FILE = BASE_DIR / "src/config/regions.json"
OUTPUT_DIR = BASE_DIR / "fixtures/weather"

API_URL = "https://api.open-meteo.com/v1/forecast"

CURRENT_FIELDS = [
    "temperature_2m",
    "relative_humidity_2m",
    "precipitation",
    "weather_code",
    "wind_speed_10m"
]

HOURLY_FIELDS = [
    "temperature_2m",
    "relative_humidity_2m",
    "precipitation_probability",
    "precipitation",
    "weather_code",
    "wind_speed_10m"
]

DAILY_FIELDS = [
    "temperature_2m_max",
    "temperature_2m_min",
    "precipitation_sum",
    "et0_fao_evapotranspiration"
]


# ==============================
# 2. Load region configuration
# ==============================

def load_regions():
    with REGIONS_FILE.open(
        "r", encoding="utf-8"
    ) as file:
        return json.load(file)


# ==============================
# 3. Fetch weather data
# ==============================

def fetch_weather(region):
    params = {
        "latitude": region["latitude"],
        "longitude": region["longitude"],
        "current": ",".join(CURRENT_FIELDS),
        "hourly": ",".join(HOURLY_FIELDS),
        "daily": ",".join(DAILY_FIELDS),
        "forecast_days": 7,
        "temperature_unit": "celsius",
        "wind_speed_unit": "kmh",
        "precipitation_unit": "mm",
        "timezone": "GMT"
    }

    response = requests.get(
        API_URL,
        params=params,
        timeout=20
    )

    response.raise_for_status()

    return response.json()


# ==============================
# 4. Validate response
# ==============================

def validate_weather(data):
    errors = []

    required_sections = [
        "current",
        "current_units",
        "hourly",
        "hourly_units",
        "daily",
        "daily_units"
    ]

    for section in required_sections:
        if not isinstance(data.get(section), dict):
            errors.append(
                f"Missing or invalid section: {section}"
            )

    if errors:
        return errors

    current = data["current"]
    hourly = data["hourly"]
    daily = data["daily"]

    if not current.get("time"):
        errors.append("Missing current time")

    for field in CURRENT_FIELDS:
        if current.get(field) is None:
            errors.append(
                f"Missing current field: {field}"
            )

    hourly_count = len(hourly.get("time", []))
    daily_count = len(daily.get("time", []))

    if hourly_count != 168:
        errors.append(
            f"Expected 168 hourly records, "
            f"received {hourly_count}"
        )

    if daily_count != 7:
        errors.append(
            f"Expected 7 daily records, "
            f"received {daily_count}"
        )

    for field in HOURLY_FIELDS:
        values = hourly.get(field)

        if not isinstance(values, list):
            errors.append(
                f"Missing hourly field: {field}"
            )
        elif len(values) != hourly_count:
            errors.append(
                f"Invalid hourly length: {field}"
            )
        elif any(value is None for value in values):
            errors.append(
                f"Null values in hourly field: {field}"
            )

    for field in DAILY_FIELDS:
        values = daily.get(field)

        if not isinstance(values, list):
            errors.append(
                f"Missing daily field: {field}"
            )
        elif len(values) != daily_count:
            errors.append(
                f"Invalid daily length: {field}"
            )
        elif any(value is None for value in values):
            errors.append(
                f"Null values in daily field: {field}"
            )

    expected_units = {
        "current_units": {
            "temperature_2m": "°C",
            "relative_humidity_2m": "%",
            "precipitation": "mm",
            "wind_speed_10m": "km/h"
        },
        "hourly_units": {
            "temperature_2m": "°C",
            "relative_humidity_2m": "%",
            "precipitation_probability": "%",
            "precipitation": "mm",
            "wind_speed_10m": "km/h"
        },
        "daily_units": {
            "temperature_2m_max": "°C",
            "temperature_2m_min": "°C",
            "precipitation_sum": "mm",
            "et0_fao_evapotranspiration": "mm"
        }
    }

    for section, fields in expected_units.items():
        for field, expected in fields.items():
            actual = data[section].get(field)

            if actual != expected:
                errors.append(
                    f"Invalid unit: {section}.{field} "
                    f"({actual}, expected {expected})"
                )

    if data.get("utc_offset_seconds") != 0:
        errors.append("Expected UTC timezone")

    return errors


# ==============================
# 5. Save API response
# ==============================

def save_weather(region, data):
    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    region_id = region["weatherRegionId"]

    output_file = OUTPUT_DIR / f"{region_id}.json"

    result = {
        "source": "open-meteo",
        "isFixture": True,
        "weatherRegionId": region_id,
        "regionName": region["name"],
        "fetchedAt": datetime.now(
            timezone.utc
        ).isoformat(),
        "requestedLocation": {
            "latitude": region["latitude"],
            "longitude": region["longitude"]
        },
        "returnedLocation": {
            "latitude": data.get("latitude"),
            "longitude": data.get("longitude")
        },
        "data": data
    }

    output_file.write_text(
        json.dumps(
            result,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    return output_file


# ==============================
# 6. Main program
# ==============================

def main():
    regions = load_regions()

    success_count = 0
    failed_count = 0

    print("=" * 50)
    print("AGRIPULSE - WEATHER SOURCE CHECK")
    print("=" * 50)
    print(f"Total regions: {len(regions)}")

    for index, region in enumerate(regions, 1):

        print("\n" + "-" * 50)
        print(
            f"[{index}/{len(regions)}] "
            f"{region['name']}"
        )

        try:
            data = fetch_weather(region)

            errors = validate_weather(data)

            if errors:
                print("VALIDATION FAILED")

                for error in errors:
                    print(" -", error)

                failed_count += 1
                continue

            output = save_weather(region, data)

            current = data["current"]

            print("HTTP Status: 200")
            print("Temperature:",
                  current["temperature_2m"], "C")
            print("Humidity:",
                  current["relative_humidity_2m"], "%")
            print("Rain:",
                  current["precipitation"], "mm")
            print("Wind:",
                  current["wind_speed_10m"], "km/h")

            print("Hourly records:",
                  len(data["hourly"]["time"]))

            print("Daily records:",
                  len(data["daily"]["time"]))

            print("Validation: PASSED")
            print("Saved:", output.name)

            success_count += 1

        except (
            requests.RequestException,
            ValueError,
            TypeError,
            KeyError,
            OSError
        ) as error:
            print("FAILED:", error)
            failed_count += 1

        finally:
            if index < len(regions):
                time.sleep(1)

    print("\n" + "=" * 50)
    print("COLLECTION SUMMARY")
    print("=" * 50)
    print("Total regions:", len(regions))
    print("Successful:", success_count)
    print("Failed:", failed_count)

    if failed_count == 0:
        print("ALL REGIONS PASSED")
    else:
        print("SOME REGIONS FAILED")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
