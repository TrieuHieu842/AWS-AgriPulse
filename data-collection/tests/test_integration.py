
import copy

import boto3
import pytest

from moto import mock_aws

from src import app
from src.services.dynamodb import DynamoDBService


REGION = "ap-southeast-1"
TABLE_NAME = "AgriPulseIntegrationTest"


@pytest.fixture
def service():
    with mock_aws():
        resource = boto3.resource(
            "dynamodb",
            region_name=REGION
        )

        resource.create_table(
            TableName=TABLE_NAME,
            KeySchema=[
                {
                    "AttributeName": "PK",
                    "KeyType": "HASH"
                },
                {
                    "AttributeName": "SK",
                    "KeyType": "RANGE"
                }
            ],
            AttributeDefinitions=[
                {
                    "AttributeName": "PK",
                    "AttributeType": "S"
                },
                {
                    "AttributeName": "SK",
                    "AttributeType": "S"
                }
            ],
            BillingMode="PAY_PER_REQUEST"
        )

        yield DynamoDBService(
            table_name=TABLE_NAME,
            region_name=REGION
        )


@pytest.fixture
def region():
    return {
        "weatherRegionId": "dl-bmt",
        "marketRegionId": "dak-lak",
        "latitude": 12.67,
        "longitude": 108.04
    }


@pytest.fixture
def current_record():
    return {
        "PK": "WEATHER#dl-bmt#CURRENT",
        "SK": "LATEST",
        "schemaVersion": 1,
        "isFixture": False,
        "dataType": "CURRENT",
        "snapshotId": "integration-v1",
        "fetchedAt": "2026-12-06T08:05:00Z",
        "validTime": "2026-12-06T08:00:00Z",
        "modelRunAt": None,
        "weatherRegionId": "dl-bmt",
        "marketRegionId": "dak-lak",
        "source": "open-meteo",
        "weather": {
            "temperatureC": 29.7,
            "humidityPct": 63,
            "precipitationMm": 0
        }
    }


@pytest.fixture
def setup_collector(
    monkeypatch,
    region,
    current_record
):
    monkeypatch.setattr(
        app,
        "load_regions",
        lambda: [region]
    )

    monkeypatch.setattr(
        app,
        "collect_current",
        lambda region: copy.deepcopy(
            current_record
        )
    )


def test_full_pipeline(
    service,
    setup_collector
):
    result = app.execute_job(
        {"job": "current"},
        service
    )

    assert result["status"] == "SUCCESS"
    assert result["WRITTEN"] == 1

    pk = "WEATHER#dl-bmt#CURRENT"

    latest = service.get_item(
        pk,
        "LATEST"
    )

    snapshot = service.get_item(
        pk,
        "SNAPSHOT#integration-v1"
    )

    health = service.get_item(
        pk,
        "HEALTH"
    )

    assert latest is not None
    assert snapshot is not None
    assert health["status"] == "SUCCESS"
    assert "expiresAt" in snapshot
    assert "expiresAt" not in latest


def test_pipeline_idempotency(
    service,
    setup_collector
):
    first = app.execute_job(
        {"job": "current"},
        service
    )

    second = app.execute_job(
        {"job": "current"},
        service
    )

    assert first["WRITTEN"] == 1
    assert second["WRITTEN"] == 0
    assert second["UNCHANGED"] == 1

    items = service.table.scan()["Items"]

    assert len(items) == 3


def test_pipeline_preserves_good_data(
    service,
    setup_collector,
    monkeypatch
):
    app.execute_job(
        {"job": "current"},
        service
    )

    def failing_collector(region):
        raise RuntimeError("API timeout")

    monkeypatch.setattr(
        app,
        "collect_current",
        failing_collector
    )

    result = app.execute_job(
        {"job": "current"},
        service
    )

    assert result["status"] == "FAILED"

    pk = "WEATHER#dl-bmt#CURRENT"

    latest = service.get_item(
        pk,
        "LATEST"
    )

    health = service.get_item(
        pk,
        "HEALTH"
    )

    assert latest["snapshotId"] == "integration-v1"
    assert health["status"] == "FAILED"
    assert "lastSuccessAt" in health


def test_pipeline_recovery(
    service,
    setup_collector,
    current_record,
    monkeypatch
):
    def failing_collector(region):
        raise RuntimeError("API unavailable")

    monkeypatch.setattr(
        app,
        "collect_current",
        failing_collector
    )

    first = app.execute_job(
        {"job": "current"},
        service
    )

    assert first["status"] == "FAILED"

    monkeypatch.setattr(
        app,
        "collect_current",
        lambda region: copy.deepcopy(
            current_record
        )
    )

    second = app.execute_job(
        {"job": "current"},
        service
    )

    assert second["status"] == "SUCCESS"

    health = service.get_item(
        "WEATHER#dl-bmt#CURRENT",
        "HEALTH"
    )

    assert health["status"] == "SUCCESS"
    assert health["lastError"] is None
