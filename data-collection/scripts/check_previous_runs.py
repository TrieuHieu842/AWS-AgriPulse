
import json
import requests

from pathlib import Path
from datetime import datetime, timezone

BASE_DIR = Path(__file__).resolve().parent.parent
OUTPUT = BASE_DIR / "fixtures/previous_runs"

API_URL = (
    "https://previous-runs-api.open-meteo.com/v1/forecast"
)

MODEL = "gfs_seamless"

FIELDS = [
    f"{variable}_previous_day{day}"
    for variable in ["temperature_2m", "precipitation"]
    for day in [1, 2, 3]
]


def main():
    regions = json.loads(
        (BASE_DIR / "src/config/regions.json")
        .read_text(encoding="utf-8-sig")
    )

    OUTPUT.mkdir(parents=True, exist_ok=True)

    success = 0

    for region in regions:
        region_id = region["weatherRegionId"]

        print(f"\n=== {region['name']} ===")

        # Use the same dates as the ERA5 fixture
        historical = json.loads(
            (BASE_DIR / "fixtures/historical"
             / f"{region_id}.json")
            .read_text(encoding="utf-8")
        )

        dates = historical["data"]["daily"]["time"]

        params = {
            "latitude": region["latitude"],
            "longitude": region["longitude"],
            "start_date": dates[0],
            "end_date": dates[-1],
            "hourly": ",".join(FIELDS),
            "models": MODEL,
            "timezone": "GMT"
        }

        try:
            response = requests.get(
                API_URL, params=params, timeout=30
            )

            response.raise_for_status()
            data = response.json()

            hourly = data["hourly"]
            count = len(hourly["time"])

            print("HTTP Status:", response.status_code)
            print("Hourly records:", count)

            if count != len(dates) * 24:
                raise ValueError("Invalid hourly count")

            if data.get("utc_offset_seconds") != 0:
                raise ValueError("Expected UTC timezone")

            valid = True

            for field in FIELDS:
                values = hourly[field]

                if len(values) != count:
                    raise ValueError(f"Invalid length: {field}")

                missing = sum(v is None for v in values)
                available = count - missing

                print(
                    f"{field}: "
                    f"available={available}, "
                    f"missing={missing}"
                )

                if available == 0:
                    valid = False

            result = {
                "isFixture": True,
                "weatherRegionId": region_id,
                "source": "open-meteo-previous-runs",
                "model": MODEL,
                "fetchedAt": datetime.now(
                    timezone.utc
                ).isoformat(),
                "data": data
            }

            file = OUTPUT / f"{region_id}.json"

            file.write_text(
                json.dumps(
                    result, indent=4, ensure_ascii=False
                ),
                encoding="utf-8"
            )

            if valid:
                success += 1
                print("Coverage check: PASSED")
            else:
                print("Coverage check: FAILED")

            print("Saved:", file.name)

        except (
            requests.RequestException,
            ValueError,
            KeyError,
            OSError
        ) as error:
            print("FAILED:", error)

    print("\n=== SUMMARY ===")
    print("Successful:", success)
    print("Failed:", len(regions) - success)

    if success != len(regions):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
