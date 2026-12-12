import argparse
from datetime import datetime, timedelta, timezone

import boto3
from boto3.dynamodb.conditions import Key


REGIONS = {
    "dak-lak": "Dak Lak",
    "dak-nong": "Dak Nong",
    "gia-lai": "Gia Lai",
    "lam-dong": "Lam Dong",
}


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--env",
        choices=["dev", "int"],
        default="dev",
    )

    args = parser.parse_args()

    session = boto3.Session(
        profile_name="agripulse",
        region_name="ap-southeast-1",
    )

    table = session.resource("dynamodb").Table(
        f"agripulse-{args.env}-source-data"
    )

    today = datetime.now(
        timezone(timedelta(hours=7))
    ).date()

    passed = 0

    print("=" * 65)
    print("AGRIPULSE - LATEST COFFEE PRICES")
    print("=" * 65)

    for region, name in REGIONS.items():
        pk = f"PRICE#{region}#robusta-domestic"

        params = {
            "KeyConditionExpression": (
                Key("PK").eq(pk)
                & Key("SK").begins_with("DATE#")
            ),
            "ScanIndexForward": False,
            "ConsistentRead": True,
        }

        latest = None

        while True:
            response = table.query(**params)

            latest = next(
                (
                    item
                    for item in response.get("Items", [])
                    if item.get("isFixture") is False
                ),
                None,
            )

            if latest:
                break

            last_key = response.get("LastEvaluatedKey")

            if not last_key:
                break

            params["ExclusiveStartKey"] = last_key

        if not latest:
            print(f"{name}: NO REAL DATA")
            continue

        try:
            market_date = datetime.strptime(
                latest["marketDate"],
                "%Y-%m-%d",
            ).date()

            price = latest["priceVndPerKg"]
            age = (today - market_date).days

            valid = (
                not isinstance(price, bool)
                and price > 0
                and price == int(price)
                and age >= 0
                and latest["SK"] == f"DATE#{market_date}"
                and latest.get("marketRegionId") == region
                and latest.get("seriesId") == "robusta-domestic"
                and bool(latest.get("source"))
            )

            if not valid:
                print(f"{name}: INVALID RECORD")
                continue

        except (KeyError, TypeError, ValueError):
            print(f"{name}: INVALID RECORD")
            continue

        print(
            f"{name:12} | "
            f"{int(price):,} VND/kg | "
            f"{market_date} | "
            f"Age: {age} day(s)"
        )

        print(
            f"  Source: {latest['source']}"
        )

        passed += 1

    print("=" * 65)
    print(f"Valid regions: {passed}/4")
    print("RESULT:", "PASS" if passed == 4 else "FAIL")

    return 0 if passed == 4 else 1


if __name__ == "__main__":
    raise SystemExit(main())
