import json
from pathlib import Path
from unicodedata import name


import requests

URL = "https://api.open-meteo.com/v1/forecast"

PARAMS = {
    "latitude": 12.67,
    "longitude": 108.04,
    "current": (
    "temperature_2m,"
    "relative_humidity_2m,"
    "precipitation,"
    "weather_code,"
    "wind_speed_10m"
    ),
    "hourly": (
    "temperature_2m,"
    "precipitation_probability,"
    "precipitation,"
    "wind_speed_10m"
    ),
    "daily": (
    "precipitation_sum,"
    "et0_fao_evapotranspiration"
    ),
    "forecast_days": 7,
    "timezone": "GMT"
}

def main():
    try:
        response = requests.get(
        URL,
        params=PARAMS,
        timeout=20
        )

        response.raise_for_status()
        data = response.json()

        print("HTTP Status:", response.status_code)
        print("Latitude:", data.get("latitude"))
        print("Longitude:", data.get("longitude"))
        print("Timezone:", data.get("timezone"))

        print("\n=== CURRENT WEATHER ===")
        print(json.dumps(
        data.get("current"),
        indent=4,
        ensure_ascii=False
        ))

        print("\n=== CURRENT UNITS ===")
        print(json.dumps(
        data.get("current_units"),
        indent=4
        ))

        print("\n=== FORECAST ===")
        print(
        "Hourly records:",
        len(data.get("hourly", {}).get("time", []))
        )
        print(
        "Daily records:",
        len(data.get("daily", {}).get("time", []))
        )

        output = (Path(__file__).resolve().parent.parent
        / "fixtures"
        / "weather_sample.json"
        )

        output.parent.mkdir(
        parents=True,
        exist_ok=True
        )

        output.write_text(
        json.dumps(
        data,
        indent=4,
        ensure_ascii=False
        ),
        encoding="utf-8"
        )

        print("\nSaved:", output)
        print("SUCCESS")

    except (requests.RequestException, ValueError) as error:
        print("ERROR:", error)
        raise SystemExit(1)

if __name__ == "__main__":
    main()