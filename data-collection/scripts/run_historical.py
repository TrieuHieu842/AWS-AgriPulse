
import json
import argparse

from pathlib import Path
from src.collectors.historical import collect_historical

BASE_DIR = Path(__file__).resolve().parent.parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=7)
    args = parser.parse_args()

    regions = json.loads(
        (BASE_DIR / "src/config/regions.json")
        .read_text(encoding="utf-8-sig")
    )

    output = BASE_DIR / "fixtures/normalized/historical"
    output.mkdir(parents=True, exist_ok=True)

    success = 0
    total_records = 0

    for region in regions:
        print(f"\n=== {region['name']} ===")

        try:
            records = collect_historical(
                region, days=args.days
            )

            for record in records:
                record["isFixture"] = True

            file = output / (
                region["weatherRegionId"] + ".json"
            )

            file.write_text(
                json.dumps(
                    records,
                    indent=4,
                    ensure_ascii=False
                ),
                encoding="utf-8"
            )

            print("PK:", records[0]["PK"])
            print("First SK:", records[0]["SK"])
            print("Last SK:", records[-1]["SK"])
            print("Model:", records[0]["model"])
            print("Records:", len(records))
            print("Sample:", records[-1]["weather"])
            print("SUCCESS")

            success += 1
            total_records += len(records)

        except Exception as error:
            print("FAILED:", error)

    print("\n=== SUMMARY ===")
    print("Successful:", success)
    print("Failed:", len(regions) - success)
    print("Total records:", total_records)

    if success != len(regions):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
