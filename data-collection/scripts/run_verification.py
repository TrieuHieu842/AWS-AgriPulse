
import json
import argparse

from pathlib import Path
from src.collectors.verification import collect_verification

BASE_DIR = Path(__file__).resolve().parent.parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=7)
    args = parser.parse_args()

    regions = json.loads(
        (BASE_DIR / "src/config/regions.json")
        .read_text(encoding="utf-8-sig")
    )

    output = BASE_DIR / "fixtures/normalized/verification"
    output.mkdir(parents=True, exist_ok=True)

    success = 0
    total_records = 0
    total_valid = 0
    sufficient_groups = 0

    for region in regions:
        print(f"\n=== {region['name']} ===")

        try:
            records = collect_verification(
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

            for lead in (24, 48, 72):
                group = [
                    r for r in records
                    if r["leadHours"] == lead
                ]

                valid = sum(
                    r["status"] == "VALID"
                    for r in group
                )

                total_valid += valid

                print(
                    f"Lead {lead}h: "
                    f"{valid}/{len(group)} valid days"
                )

                if valid >= 30:
                    print("Coverage: SUFFICIENT")
                    sufficient_groups += 1
                else:
                    print("Coverage: INSUFFICIENT")

            total_records += len(records)
            success += 1
            print("SUCCESS")

        except Exception as error:
            print("FAILED:", error)

    print("\n=== SUMMARY ===")
    print("Successful:", success)
    print("Failed:", len(regions) - success)
    print("Total records:", total_records)
    print("Valid daily pairs:", total_valid)
    print("Groups with >=30 pairs:", sufficient_groups, "/ 15")

    if success != len(regions):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
