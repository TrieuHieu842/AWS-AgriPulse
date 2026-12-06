
import json
import logging

from pathlib import Path

from src.collectors.price import (
    collect_all_prices,
    CHO_CAPHE_URLS
)


BASE_DIR = Path(__file__).resolve().parent.parent

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s: %(message)s"
)


def main():
    records, errors = collect_all_prices()

    for region in CHO_CAPHE_URLS:
        print(f"\n=== {region} ===")

        group = [
            record for record in records
            if record["marketRegionId"] == region
        ]

        if region in errors:
            print("FAILED:", errors[region])
            continue

        for record in group:
            print(
                record["marketDate"],
                "|",
                f'{record["priceVndPerKg"]:,}',
                "VND/kg"
            )

        print("Total records:", len(group))
        print("SUCCESS")

    output = BASE_DIR / "local_data/price"
    output.mkdir(parents=True, exist_ok=True)

    file = output / "price_records.json"

    # Do not overwrite the last complete result
    # when one or more regions fail.
    if not errors:
        file.write_text(
            json.dumps(
                records,
                indent=4,
                ensure_ascii=False
            ),
            encoding="utf-8"
        )

    else:
        partial_file = output / "price_partial.json"

        partial_file.write_text(
            json.dumps(
                {
                    "records": records,
                    "errors": errors
                },
                indent=4,
                ensure_ascii=False
            ),
            encoding="utf-8"
        )

    print("\n=== SUMMARY ===")
    print("Successful regions:", 4 - len(errors))
    print("Failed regions:", len(errors))
    print("Total records:", len(records))
    print("Source: chocaphe.vn")

    if errors:
        print("PARTIAL COLLECTION")
        raise SystemExit(1)

    print("Output:", file)
    print("COLLECTION SUCCESS")


if __name__ == "__main__":
    main()
