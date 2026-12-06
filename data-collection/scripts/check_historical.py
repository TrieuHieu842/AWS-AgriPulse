
import json
import requests

from pathlib import Path
from datetime import datetime, timedelta, timezone

BASE_DIR = Path(__file__).resolve().parent.parent
OUTPUT = BASE_DIR / "fixtures/historical"

API_URL = "https://archive-api.open-meteo.com/v1/archive"

FIELDS = [
    "precipitation_sum",
    "et0_fao_evapotranspiration",
    "temperature_2m_max",
    "temperature_2m_min"
]


def main():
    regions = json.loads(
        (BASE_DIR / "src/config/regions.json")
        .read_text(encoding="utf-8-sig")
    )

    end_date = datetime.now(timezone.utc).date() - timedelta(days=7)
    start_date = end_date - timedelta(days=59)

    OUTPUT.mkdir(parents=True, exist_ok=True)

    success = 0

    for region in regions:
        region_id = region["weatherRegionId"]

        print(f"\n=== {region['name']} ===")

        params = {
            "latitude": region["latitude"],
            "longitude": region["longitude"],
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "daily": ",".join(FIELDS),
            "models": "era5",
            "timezone": "GMT"
        }

        try:
            response = requests.get(
                API_URL, params=params, timeout=30
            )

            response.raise_for_status()
            data = response.json()

            daily = data["daily"]
            count = len(daily["time"])

            print("HTTP Status:", response.status_code)
            print("Records:", count)

            if count != 60:
                raise ValueError("Expected 60 daily records")

            for field in FIELDS:
                values = daily[field]

                if len(values) != count:
                    raise ValueError(f"Invalid length: {field}")

                missing = sum(v is None for v in values)

                print(f"{field}: missing={missing}")

                if missing:
                    raise ValueError(f"Missing data: {field}")

            result = {
                "isFixture": True,
                "weatherRegionId": region_id,
                "source": "open-meteo",
                "model": "era5",
                "fetchedAt": datetime.now(
                    timezone.utc
                ).isoformat(),
                "data": data
            }

            file = OUTPUT / f"{region_id}.json"

            file.write_text(
                json.dumps(result, indent=4, ensure_ascii=False),
                encoding="utf-8"
            )

            success += 1
            print("Validation: PASSED")
            print("Saved:", file.name)

        except (
            requests.RequestException,
            ValueError,
            KeyError
        ) as error:
            print("FAILED:", error)

    print("\n=== SUMMARY ===")
    print("Successful:", success)
    print("Failed:", len(regions) - success)

    if success != len(regions):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
