import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone

import boto3
from boto3.dynamodb.conditions import Key


REGIONS = [
    "dl-bmt",
    "dl-bh",
    "dn-gn",
    "ld-dl",
    "gl-pl",
]

LEADS = [24, 48, 72]

MODEL = "gfs_seamless"

MIN_VALID_PAIRS = 30

EXPECTED_DAYS = 60

DATA_DELAY_DAYS = 7


def query_records(table, pk, start_date, end_date):
    records = []

    params = {
        "KeyConditionExpression": (
            Key("PK").eq(pk)
            & Key("SK").between(
                f"DATE#{start_date}",
                f"DATE#{end_date}",
            )
        ),
        "ConsistentRead": True,
    }

    while True:
        response = table.query(**params)

        records.extend(response.get("Items", []))

        last_key = response.get("LastEvaluatedKey")

        if not last_key:
            break

        params["ExclusiveStartKey"] = last_key

    return records


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--env",
        choices=["dev", "int"],
        default="dev",
    )

    parser.add_argument(
        "--end-date",
        default=None,
        help="Optional end date: YYYY-MM-DD",
    )

    args = parser.parse_args()

    if args.end_date:
        end_date = datetime.strptime(
            args.end_date, "%Y-%m-%d"
        ).date()
    else:
        end_date = (
            datetime.now(timezone.utc).date()
            - timedelta(days=DATA_DELAY_DAYS)
        )

    start_date = end_date - timedelta(
        days=EXPECTED_DAYS - 1
    )

    session = boto3.Session(
        profile_name="agripulse",
        region_name="ap-southeast-1",
    )

    dynamodb = session.resource("dynamodb")

    table_name = f"agripulse-{args.env}-source-data"

    table = dynamodb.Table(table_name)

    historical_total = 0
    verification_total = 0
    valid_total = 0
    passed_groups = 0
    historical_passed = 0

    print("=" * 65)
    print("AGRIPULSE - BACKFILL DATA CHECK")
    print(f"Table: {table_name}")
    print(f"Date range: {start_date} -> {end_date}")
    print("=" * 65)

    print("\n1. HISTORICAL WEATHER")

    for region in REGIONS:
        pk = f"WEATHER#{region}#REANALYSIS"

        records = query_records(
            table, pk, start_date, end_date
        )

        real_records = [
            record
            for record in records
            if record.get("isFixture") is False
            and record.get("model") == "era5"
        ]

        historical_total += len(real_records)

        passed = len(real_records) == EXPECTED_DAYS

        if passed:
            historical_passed += 1

        print(
            f"{region:10} "
            f"records={len(real_records):3} "
            f"{'PASS' if passed else 'FAIL'}"
        )

    print("\n2. FORECAST VERIFICATION")

    for region in REGIONS:
        for lead in LEADS:
            pk = f"VERIFY#{region}#{MODEL}#{lead}"

            records = query_records(
                table, pk, start_date, end_date
            )

            real_records = [
                record
                for record in records
                if record.get("isFixture") is False
                and record.get("referenceType")
                == "REANALYSIS"
            ]

            valid_records = [
                record
                for record in real_records
                if record.get("status") == "VALID"
                and record.get("pairedHours") == 24
                and record.get("expectedHours") == 24
                and isinstance(
                    record.get("forecast"), dict
                )
                and isinstance(
                    record.get("reference"), dict
                )
                and all(
                    record[side].get(field) is not None
                    for side in ["forecast", "reference"]
                    for field in [
                        "temperatureMeanC",
                        "precipitationMm",
                    ]
                )
            ]

            total = len(real_records)
            valid = len(valid_records)

            verification_total += total
            valid_total += valid

            passed = (
                total == EXPECTED_DAYS
                and valid >= MIN_VALID_PAIRS
            )

            if passed:
                passed_groups += 1

            print(
                f"{region:10} "
                f"lead={lead:2}h "
                f"total={total:3} "
                f"valid={valid:3} "
                f"{'PASS' if passed else 'FAIL'}"
            )

            if valid != total:
                reasons = Counter(
                    record.get("missingReason")
                    or "OTHER"
                    for record in real_records
                    if record.get("status") != "VALID"
                )

                print(f"  Missing reasons: {dict(reasons)}")

    print("\n" + "=" * 65)
    print("SUMMARY")
    print("=" * 65)

    print(
        f"Historical records: "
        f"{historical_total}/300"
    )

    print(
        f"Historical groups passed: "
        f"{historical_passed}/5"
    )

    print(
        f"Verification records: "
        f"{verification_total}/900"
    )

    print(
        f"Valid verification pairs: "
        f"{valid_total}/{verification_total}"
    )

    print(
        f"Verification groups passed: "
        f"{passed_groups}/15"
    )

    if verification_total:
        coverage = (
            valid_total / verification_total * 100
        )

        print(f"Valid pair coverage: {coverage:.2f}%")

    passed = (
        historical_passed == 5
        and passed_groups == 15
    )

    print(
        "\nRESULT:",
        "PASS" if passed else "FAIL"
    )

    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
