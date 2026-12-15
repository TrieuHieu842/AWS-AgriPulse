"""Tests for Stream grouping, ignoring HEALTH/SNAPSHOT#, unchanged payload suppression, and partial batch failure (T13)."""

from datetime import datetime, timedelta, timezone

from src import app
from src.services.dynamo_repo import AnalyticsRepository
from src.utils.decimal_json import to_dynamodb


def _set_env(monkeypatch, moto_infra):
    monkeypatch.setenv("SOURCE_TABLE_NAME", moto_infra["source_table"].name)
    monkeypatch.setenv("CONFIG_TABLE_NAME", moto_infra["config_table"].name)
    monkeypatch.setenv("INSIGHTS_TABLE_NAME", moto_infra["insights_table"].name)
    monkeypatch.setenv("NOTIFICATION_QUEUE_URL", moto_infra["queue_url"])


def test_health_and_snapshot_records_do_not_trigger_analysis_t13(moto_infra, monkeypatch):
    _set_env(monkeypatch, moto_infra)

    stream_event = {
        "Records": [
            {
                "eventName": "MODIFY",
                "dynamodb": {
                    "SequenceNumber": "1001",
                    "NewImage": {
                        "PK": {"S": "WEATHER#dl-bmt#CURRENT"},
                        "SK": {"S": "HEALTH"},
                    },
                },
            },
            {
                "eventName": "INSERT",
                "dynamodb": {
                    "SequenceNumber": "1002",
                    "NewImage": {
                        "PK": {"S": "WEATHER#dl-bmt#CURRENT"},
                        "SK": {"S": "SNAPSHOT#abc"},
                    },
                },
            },
        ]
    }
    res = app.lambda_handler(stream_event)
    assert res["processedRegions"] == []
    assert res["batchItemFailures"] == []


def test_unchanged_payload_does_not_bump_version_t13(moto_infra, monkeypatch):
    _set_env(monkeypatch, moto_infra)
    now = datetime.now(timezone.utc)
    moto_infra["source_table"].put_item(
        Item=to_dynamodb(
            {
                "PK": "WEATHER#dl-bmt#CURRENT",
                "SK": "LATEST",
                "schemaVersion": 1,
                "isFixture": True,
                "validTime": (now - timedelta(minutes=5)).isoformat().replace("+00:00", "Z"),
                "fetchedAt": (now - timedelta(minutes=5)).isoformat().replace("+00:00", "Z"),
                "modelRunAt": None,
                "weather": {"temperatureC": 25.0, "precipitationMm": 0.0, "weatherCode": 0},
            }
        )
    )

    stream_event = {
        "Records": [
            {
                "eventName": "INSERT",
                "dynamodb": {
                    "SequenceNumber": "2001",
                    "NewImage": {
                        "PK": {"S": "WEATHER#dl-bmt#CURRENT"},
                        "SK": {"S": "LATEST"},
                    },
                },
            }
        ]
    }
    first = app.lambda_handler(stream_event)
    assert first["processedRegions"][0]["outcome"] == "WRITTEN"
    assert first["processedRegions"][0]["version"] == 1

    # Second stream invocation with identical payload -> UNCHANGED, version stays 1
    second = app.lambda_handler(stream_event)
    assert second["processedRegions"][0]["outcome"] == "UNCHANGED"
    assert second["processedRegions"][0]["version"] == 1


def test_partial_batch_failure_reports_sequence_number(moto_infra, monkeypatch):
    _set_env(monkeypatch, moto_infra)

    def boom(*args, **kwargs):
        if kwargs["region_meta"]["weatherRegionId"] == "dn-gn":
            raise RuntimeError("Simulated region error")
        return {"regionId": kwargs["region_meta"]["weatherRegionId"], "outcome": "WRITTEN", "version": 1}

    monkeypatch.setattr(app, "run_region_analysis", boom)

    stream_event = {
        "Records": [
            {
                "eventName": "INSERT",
                "dynamodb": {
                    "SequenceNumber": "3001",
                    "NewImage": {"PK": {"S": "WEATHER#dl-bmt#CURRENT"}, "SK": {"S": "LATEST"}},
                },
            },
            {
                "eventName": "INSERT",
                "dynamodb": {
                    "SequenceNumber": "3002",
                    "NewImage": {"PK": {"S": "WEATHER#dn-gn#CURRENT"}, "SK": {"S": "LATEST"}},
                },
            },
        ]
    }
    res = app.lambda_handler(stream_event)
    assert res["batchItemFailures"] == [{"itemIdentifier": "3002"}]
