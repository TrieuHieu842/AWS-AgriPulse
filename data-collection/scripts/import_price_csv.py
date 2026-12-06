
import csv
import json
from pathlib import Path
from datetime import date, datetime, timezone

BASE_DIR = Path(__file__).resolve().parent.parent

INPUT = BASE_DIR / "fixtures/price/price_sample.csv"
OUTPUT = BASE_DIR / "fixtures/price/price_sample.json"

VALID_REGIONS = {
    "dak-lak",
    "lam-dong",
    "gia-lai",
    "dak-nong"
}


def main():
    records = []
    seen = set()

    with INPUT.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            region = row["marketRegionId"].strip()
            market_date = date.fromisoformat(
                row["marketDate"]
            ).isoformat()
            price = int(row["priceVndPerKg"])
            source = row["source"].strip()

            if region not in VALID_REGIONS:
                raise ValueError(f"Invalid region: {region}")

            if price <= 0:
                raise ValueError(f"Invalid price: {price}")

            if not source:
                raise ValueError("Missing source")

            pk = f"PRICE#{region}#robusta-domestic"
            sk = f"DATE#{market_date}"

            if (pk, sk) in seen:
                raise ValueError(f"Duplicate: {pk} {sk}")

            seen.add((pk, sk))

            records.append({
                "PK": pk,
                "SK": sk,
                "schemaVersion": 1,
                "isFixture": True,
                "marketRegionId": region,
                "seriesId": "robusta-domestic",
                "marketDate": market_date,
                "priceVndPerKg": price,
                "currency": "VND",
                "unit": "kg",
                "source": source,
                "fetchedAt": datetime.now(
                    timezone.utc
                ).isoformat()
            })

            print(f"PASSED: {region} - {price}")

    if not records:
        raise ValueError("CSV is empty")

    OUTPUT.write_text(
        json.dumps(records, indent=4, ensure_ascii=False),
        encoding="utf-8"
    )

    print(f"\nTotal records: {len(records)}")
    print(f"Saved: {OUTPUT.name}")
    print("IMPORT SUCCESS")


if __name__ == "__main__":
    main()
