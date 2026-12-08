"""Seed regions and approved rules into INT Configuration table."""

import argparse
import json
from pathlib import Path
from typing import Any

import boto3
from seed_dev import get_stack_outputs, seed_config


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed Configuration table for INT stack")
    parser.add_argument("--stack-name", default="agripulse-int-analytics")
    parser.add_argument("--region", default="ap-southeast-1")
    parser.add_argument("--profile", default=None)
    args = parser.parse_args()

    session = boto3.Session(profile_name=args.profile, region_name=args.region)
    cf = session.client("cloudformation")
    ddb = session.resource("dynamodb")

    outputs = get_stack_outputs(cf, args.stack_name)
    config_table_name = outputs["ConfigurationTableName"]
    analytics_dir = Path(__file__).resolve().parent.parent
    count = seed_config(ddb.Table(config_table_name), analytics_dir / "fixtures" / "config_seed.json")
    print(f"Seeded {count} config items into {config_table_name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
