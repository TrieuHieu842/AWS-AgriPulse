import argparse
import json
import os
from pathlib import Path

from src.collectors.price import collect_price_csv
from src.services.dynamodb import DynamoDBService


def main():
    parser = argparse.ArgumentParser(
        description="Import verified coffee prices into DynamoDB"
    )

    parser.add_argument(
        "--file",
        required=True,
        help="Path to the CSV file",
    )

    parser.add_argument(
        "--env",
        choices=["dev", "int"],
        default="dev",
    )

    parser.add_argument(
        "--apply",
        action="store_true",
        help="Actually write records to DynamoDB",
    )

    args = parser.parse_args()

    file_path = Path(args.file)

    if not file_path.is_file():
        raise FileNotFoundError(file_path)

    records = collect_price_csv(
        file_path,
        is_fixture=False,
    )

    table_name = f"agripulse-{args.env}-source-data"

    print("=" * 60)
    print("AGRIPULSE - COFFEE PRICE IMPORT")
    print("=" * 60)
    print(f"Table: {table_name}")
    print(f"File: {file_path}")
    print(f"Records: {len(records)}")

    for record in records:
        print(
            record["marketRegionId"],
            record["marketDate"],
            record["priceVndPerKg"],
            record["source"],
        )

    if not args.apply:
        print("\nDRY RUN: No records written to AWS.")
        return 0

    confirmation = input(
        "\nConfirm verified data and authorized source "
        "(type YES): "
    )

    if confirmation != "YES":
        print("Import cancelled.")
        return 1

    os.environ["AWS_PROFILE"] = "agripulse"
    os.environ["AWS_DEFAULT_REGION"] = "ap-southeast-1"

    service = DynamoDBService(
        table_name=table_name,
        region_name="ap-southeast-1",
        allow_fixtures=False,
    )

    # Do not overwrite an existing different price
    # automatically when importing fallback data.
    pending = []
    conflicts = []

    for record in records:
        existing = service.get_item(
            record["PK"],
            record["SK"],
        )

        if existing and (
            existing.get("isFixture") is not False
            or existing.get("priceVndPerKg")
            != record["priceVndPerKg"]
        ):
            conflicts.append({
                "PK": record["PK"],
                "SK": record["SK"],
                "existingPrice": existing.get("priceVndPerKg"),
                "incomingPrice": record["priceVndPerKg"],
            })
            continue

        if existing:
            continue

        pending.append(record)

    if conflicts:
        print("\nConflicting records detected:")
        print(json.dumps(
            conflicts,
            indent=2,
            default=str,
        ))
        print("Import stopped. Review conflicts first.")
        return 1

    result = service.save_records(pending)

    print("\nIMPORT RESULT")
    print(json.dumps(
        result,
        indent=2,
        default=str,
    ))

    if result.get("FAILED", 0) > 0:
        return 1

    if result.get("FIXTURE_CONFLICT", 0) > 0:
        return 1

    if result.get("WRITTEN", 0) != len(pending):
        print("Unexpected write result. Review records.")
        return 1

    print("IMPORT SUCCESS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
