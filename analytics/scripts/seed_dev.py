"""Seed Configuration and normalized TV1 fixtures into agripulse-dev-tv2 DynamoDB tables."""

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import boto3


def to_dynamo(value: Any) -> Any:
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, list):
        return [to_dynamo(v) for v in value]
    if isinstance(value, dict):
        return {k: to_dynamo(v) for k, v in value.items()}
    return value


def get_stack_outputs(cf_client: Any, stack_name: str) -> dict[str, str]:
    resp = cf_client.describe_stacks(StackName=stack_name)
    outputs = resp["Stacks"][0].get("Outputs", [])
    return {o["OutputKey"]: o["OutputValue"] for o in outputs}


def _iso_z(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def seed_config(config_table: Any, config_path: Path) -> int:
    data = json.loads(config_path.read_text(encoding="utf-8"))
    count = 0
    for item in data["regions"]:
        config_table.put_item(Item=to_dynamo(item))
        count += 1
    for rule in data["rules"]:
        config_table.put_item(Item=to_dynamo(rule))
        count += 1
    config_table.put_item(Item=to_dynamo(data["rulesetMeta"]))
    count += 1
    return count


def _shift_forecast_hourly(hourly: list[dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    base_hour = now.replace(minute=0, second=0, microsecond=0)
    shifted = []
    for idx, entry in enumerate(hourly[:72]):
        new_entry = dict(entry)
        new_entry["validTime"] = _iso_z(base_hour + timedelta(hours=idx))
        shifted.append(new_entry)
    return shifted


def seed_dev_source(source_table: Any, tv1_fixtures_dir: Path, ttl_days: int = 30) -> int:
    now = datetime.now(timezone.utc)
    ttl_epoch = int((now + timedelta(days=ttl_days)).timestamp())
    count = 0

    # 1. Current weather (shifted to FRESH)
    for file_path in sorted((tv1_fixtures_dir / "normalized" / "current").glob("*.json")):
        item = json.loads(file_path.read_text(encoding="utf-8"))
        item["isFixture"] = True
        item["fetchedAt"] = _iso_z(now - timedelta(minutes=5))
        item["validTime"] = _iso_z(now - timedelta(minutes=10))
        item["expiresAt"] = ttl_epoch
        source_table.put_item(Item=to_dynamo(item))
        count += 1

        # Also seed HEALTH record so tick step 1 can check HEALTH
        source_table.put_item(
            Item=to_dynamo(
                {
                    "PK": item["PK"],
                    "SK": "HEALTH",
                    "schemaVersion": 1,
                    "isFixture": True,
                    "source": item.get("source", "open-meteo"),
                    "status": "SUCCESS",
                    "lastAttemptAt": item["fetchedAt"],
                    "lastSuccessAt": item["fetchedAt"],
                    "lastError": None,
                }
            )
        )
        count += 1

    # 2. Forecast weather (shifted to FRESH starting today)
    for file_path in sorted((tv1_fixtures_dir / "normalized" / "forecast").glob("*.json")):
        item = json.loads(file_path.read_text(encoding="utf-8"))
        item["isFixture"] = True
        item["fetchedAt"] = _iso_z(now - timedelta(minutes=15))
        shifted_hourly = _shift_forecast_hourly(item.get("hourly") or [], now)
        item["hourly"] = shifted_hourly
        if shifted_hourly:
            item["validFrom"] = shifted_hourly[0]["validTime"]
            item["validTo"] = shifted_hourly[-1]["validTime"]
        item["expiresAt"] = ttl_epoch
        source_table.put_item(Item=to_dynamo(item))
        count += 1

    # 3. Historical reanalysis (last 14 consecutive days per region)
    for file_path in sorted((tv1_fixtures_dir / "normalized" / "historical").glob("*.json")):
        items = json.loads(file_path.read_text(encoding="utf-8"))
        recent = items[-14:]
        start_day = (now + timedelta(hours=7)).date() - timedelta(days=len(recent))
        with source_table.batch_writer() as batch:
            for offset, rec in enumerate(recent):
                d_iso = (start_day + timedelta(days=offset)).isoformat()
                rec["SK"] = f"DATE#{d_iso}"
                rec["validDate"] = d_iso
                rec["isFixture"] = True
                rec["fetchedAt"] = _iso_z(now - timedelta(hours=2))
                batch.put_item(Item=to_dynamo(rec))
                count += 1

    # 4. Verification pairs (35 days x 3 leads per region = 105 pairs/region)
    for file_path in sorted((tv1_fixtures_dir / "normalized" / "verification").glob("*.json")):
        items = json.loads(file_path.read_text(encoding="utf-8"))
        by_lead: dict[int, list[dict[str, Any]]] = {}
        for rec in items:
            by_lead.setdefault(int(rec.get("leadHours", 24)), []).append(rec)
        with source_table.batch_writer() as batch:
            for lead, lead_items in by_lead.items():
                for rec in lead_items[-35:]:
                    rec["isFixture"] = True
                    rec["fetchedAt"] = _iso_z(now - timedelta(hours=2))
                    batch.put_item(Item=to_dynamo(rec))
                    count += 1

    # 5. Coffee prices (8 days sample for all 4 market regions so SMA7 computes)
    price_file = tv1_fixtures_dir / "price" / "price_sample.json"
    if price_file.exists():
        base_prices = json.loads(price_file.read_text(encoding="utf-8"))
        today_vn = (now + timedelta(hours=7)).date()
        with source_table.batch_writer() as batch:
            for base_item in base_prices:
                base_val = int(base_item["priceVndPerKg"])
                for day_back in range(7, -1, -1):
                    d_iso = (today_vn - timedelta(days=day_back)).isoformat()
                    p_rec = dict(base_item)
                    p_rec["SK"] = f"DATE#{d_iso}"
                    p_rec["marketDate"] = d_iso
                    p_rec["priceVndPerKg"] = base_val + (7 - day_back) * 150
                    p_rec["fetchedAt"] = _iso_z(now - timedelta(minutes=20))
                    p_rec["isFixture"] = True
                    batch.put_item(Item=to_dynamo(p_rec))
                    count += 1

    return count


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed DEV stack for AgriPulse TV2")
    parser.add_argument("--stack-name", default="agripulse-dev-tv2")
    parser.add_argument("--region", default="ap-southeast-1")
    parser.add_argument("--profile", default=None)
    args = parser.parse_args()

    session = boto3.Session(profile_name=args.profile, region_name=args.region)
    cf = session.client("cloudformation")
    ddb = session.resource("dynamodb")

    outputs = get_stack_outputs(cf, args.stack_name)
    config_table_name = outputs["ConfigurationTableName"]
    source_table_name = outputs.get("DevSourceTableName")
    if not source_table_name:
        print("ERROR: DevSourceTableName output not found (is this a dev stack?)", file=sys.stderr)
        return 1

    analytics_dir = Path(__file__).resolve().parent.parent
    tv1_fixtures = analytics_dir.parent / "data-collection" / "fixtures"

    cfg_count = seed_config(ddb.Table(config_table_name), analytics_dir / "fixtures" / "config_seed.json")
    src_count = seed_dev_source(ddb.Table(source_table_name), tv1_fixtures)
    print(f"Seeded {cfg_count} config items into {config_table_name}")
    print(f"Seeded {src_count} source fixture items into {source_table_name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
