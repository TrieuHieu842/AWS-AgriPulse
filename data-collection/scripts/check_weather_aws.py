import argparse
from datetime import datetime, timezone

import boto3


REGIONS = [
    "dl-bmt",
    "dl-bh",
    "dn-gn",
    "ld-dl",
    "gl-pl",
]


def age_minutes(value):
    timestamp = datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )

    if timestamp.utcoffset() is None:
        raise ValueError("Timestamp must include timezone")

    return (
        datetime.now(timezone.utc) - timestamp
    ).total_seconds() / 60


def get_item(table, pk, sk):
    response = table.get_item(
        Key={"PK": pk, "SK": sk},
        ConsistentRead=True,
    )

    return response.get("Item")


def check_weather(table, region, data_type):
    pk = f"WEATHER#{region}#{data_type}"

    latest = get_item(table, pk, "LATEST")
    health = get_item(table, pk, "HEALTH")

    if not latest:
        return False, "Missing LATEST"

    if latest.get("isFixture") is not False:
        return False, "Fixture or invalid fixture flag"

    if latest.get("schemaVersion") != 1:
        return False, "Invalid schemaVersion"

    if latest.get("weatherRegionId") != region:
        return False, "Invalid weatherRegionId"

    if latest.get("dataType") != data_type:
        return False, "Invalid dataType"

    if not health:
        return False, "Missing HEALTH"

    if not health.get("lastSuccessAt"):
        return False, "Missing lastSuccessAt"

    try:
        health_age = age_minutes(
            health["lastSuccessAt"]
        )

        fetched_age = age_minutes(
            latest["fetchedAt"]
        )

        if health_age < 0 or fetched_age < 0:
            return False, "Future timestamp"

        if data_type == "CURRENT":
            weather = latest.get("weather", {})

            required = [
                "temperatureC",
                "humidityPct",
                "precipitationMm",
                "windSpeedKmh",
                "weatherCode",
            ]

            if any(
                weather.get(field) is None
                for field in required
            ):
                return False, "Missing weather fields"

            data_age = age_minutes(
                latest["validTime"]
            )

            if not 0 <= data_age <= 60:
                return False, (
                    f"Invalid or stale weather: "
                    f"{data_age:.1f} min"
                )

            if health_age > 60:
                return False, "Stale HEALTH"

        elif data_type == "FORECAST":
            if len(latest.get("hourly", [])) != 168:
                return False, "Invalid hourly forecast"

            if len(latest.get("daily", [])) != 7:
                return False, "Invalid daily forecast"

            if latest.get("model") != "gfs_seamless":
                return False, "Unexpected forecast model"

            if age_minutes(latest["validTo"]) >= 0:
                return False, "Forecast expired"

            if health_age > 240:
                return False, "Stale HEALTH"

        return True, (
            f"health_age={health_age:.1f} min, "
            f"fetched_age={fetched_age:.1f} min"
        )

    except (KeyError, TypeError, ValueError) as exc:
        return False, str(exc)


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

    table_name = f"agripulse-{args.env}-source-data"

    table = session.resource("dynamodb").Table(
        table_name
    )

    passed = 0

    print("=" * 65)
    print("AGRIPULSE - WEATHER AWS CHECK")
    print(f"Table: {table_name}")
    print("=" * 65)

    for data_type in ["CURRENT", "FORECAST"]:
        print(f"\n{data_type}")

        for region in REGIONS:
            ok, detail = check_weather(
                table, region, data_type
            )

            if ok:
                passed += 1

            status = "PASS" if ok else "FAIL"

            print(
                f"{region:10} {status:5} | {detail}"
            )

    print("\n" + "=" * 65)
    print(f"Passed: {passed}/10")
    print("RESULT:", "PASS" if passed == 10 else "FAIL")

    return 0 if passed == 10 else 1


if __name__ == "__main__":
    raise SystemExit(main())
