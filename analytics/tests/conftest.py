"""Shared pytest + Moto fixtures for AgriPulse TV2 Analytics."""

import json
import sys
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

ANALYTICS_DIR = Path(__file__).resolve().parent.parent
if str(ANALYTICS_DIR) not in sys.path:
    sys.path.insert(0, str(ANALYTICS_DIR))

from src.utils.decimal_json import to_dynamodb  # noqa: E402


@pytest.fixture
def aws_env(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_SECURITY_TOKEN", "testing")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-southeast-1")
    monkeypatch.setenv("AWS_REGION", "ap-southeast-1")


@pytest.fixture
def moto_infra(aws_env):
    with mock_aws():
        ddb = boto3.resource("dynamodb", region_name="ap-southeast-1")
        sqs = boto3.client("sqs", region_name="ap-southeast-1")

        source_table = ddb.create_table(
            TableName="agripulse-dev-tv2-SourceData",
            KeySchema=[
                {"AttributeName": "PK", "KeyType": "HASH"},
                {"AttributeName": "SK", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "PK", "AttributeType": "S"},
                {"AttributeName": "SK", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
            StreamSpecification={"StreamEnabled": True, "StreamViewType": "NEW_IMAGE"},
        )

        config_table = ddb.create_table(
            TableName="agripulse-dev-tv2-Configuration",
            KeySchema=[
                {"AttributeName": "PK", "KeyType": "HASH"},
                {"AttributeName": "SK", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "PK", "AttributeType": "S"},
                {"AttributeName": "SK", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
            StreamSpecification={"StreamEnabled": True, "StreamViewType": "NEW_IMAGE"},
        )

        insights_table = ddb.create_table(
            TableName="agripulse-dev-tv2-RegionalInsights",
            KeySchema=[
                {"AttributeName": "PK", "KeyType": "HASH"},
                {"AttributeName": "SK", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "PK", "AttributeType": "S"},
                {"AttributeName": "SK", "AttributeType": "S"},
                {"AttributeName": "outboxPk", "AttributeType": "S"},
                {"AttributeName": "outboxSk", "AttributeType": "S"},
            ],
            GlobalSecondaryIndexes=[
                {
                    "IndexName": "OutboxIndex",
                    "KeySchema": [
                        {"AttributeName": "outboxPk", "KeyType": "HASH"},
                        {"AttributeName": "outboxSk", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
            BillingMode="PAY_PER_REQUEST",
        )

        queue_url = sqs.create_queue(QueueName="agripulse-dev-tv2-NotificationQueue")["QueueUrl"]

        # Seed standard regions and approved WASI rules into Configuration
        seed = json.loads((ANALYTICS_DIR / "fixtures" / "config_seed.json").read_text(encoding="utf-8"))
        for r in seed["regions"]:
            config_table.put_item(Item=to_dynamodb(r))
        for rule in seed["rules"]:
            config_table.put_item(Item=to_dynamodb(rule))
        config_table.put_item(Item=to_dynamodb(seed["rulesetMeta"]))

        yield {
            "source_table": source_table,
            "config_table": config_table,
            "insights_table": insights_table,
            "queue_url": queue_url,
            "sqs": sqs,
        }
