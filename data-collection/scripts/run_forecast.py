
import json

from pathlib import Path
from src.collectors.forecast import collect_forecast

BASE_DIR = Path(__file__).resolve().parent.parent


def main():
    regions = json.loads(
        (BASE_DIR / "src/config/regions.json")
        .read_text(encoding="utf-8-sig")
    )

    output = BASE_DIR / "fixtures/normalized/forecast"
    output.mkdir(parents=True, exist_ok=True)

    success = 0

    for region in regions:
        print(f"\n=== {region['name']} ===")

        try:
            record = collect_forecast(region)
            record["isFixture"] = True

            file = output / (
                region["weatherRegionId"] + ".json"
            )

            file.write_text(
                json.dumps(
                    record, indent=4, ensure_ascii=False
                ),
                encoding="utf-8"
            )

            print("PK:", record["PK"])
            print("SK:", record["SK"])
            print("Model:", record["model"])
            print("Valid from:", record["validFrom"])
            print("Valid to:", record["validTo"])
            print("Hourly records:", len(record["hourly"]))
            print("Daily records:", len(record["daily"]))
            print("File size:", file.stat().st_size, "bytes")
            print("SUCCESS")

            success += 1

        except Exception as error:
            print("FAILED:", error)

    print("\n=== SUMMARY ===")
    print("Successful:", success)
    print("Failed:", len(regions) - success)

    if success != len(regions):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
