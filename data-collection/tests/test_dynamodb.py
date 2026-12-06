
import copy

from datetime import datetime, timezone

import boto3
import pytest

from moto import mock_aws

from src.services.dynamodb import DynamoDBService
from src.utils.validation import ValidationError


REGION = "ap-southeast-1"
TABLE_NAME = "SourceDataTest"

TIME_1 = "2026-12-06T08:00:00Z"
TIME_2 = "2026-12-06T09:00:00Z"
TIME_3 = "2026-12-06T10:00:00Z"


# ==============================================
# TEST ENVIRONMENT
# ==============================================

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
            BillingMode="PAY_PER_REQUEST",
            StreamSpecification={
                "StreamEnabled": True,
                "StreamViewType": "NEW_IMAGE"
            }
        )

        yield DynamoDBService(
            table_name=TABLE_NAME,
            region_name=REGION
        )


@pytest.fixture
def price_record():
    return {
        "PK": "PRICE#dak-lak#robusta-domestic",
        "SK": "DATE#2026-12-05",
        "schemaVersion": 1,
        "isFixture": False,
        "dataType": "PRICE",
        "snapshotId": "price-v1",
        "fetchedAt": TIME_1,
        "marketRegionId": "dak-lak",
        "marketDate": "2026-12-05",
        "priceVndPerKg": 72800,
        "source": "chocaphe.vn"
    }


@pytest.fixture
def current_record():
    return {
        "PK": "WEATHER#dl-bmt#CURRENT",
        "SK": "LATEST",
        "schemaVersion": 1,
        "isFixture": False,
        "dataType": "CURRENT",
        "snapshotId": "weather-v1",
        "fetchedAt": TIME_1,
        "validTime": TIME_1,
        "modelRunAt": None,
        "weatherRegionId": "dl-bmt",
        "marketRegionId": "dak-lak",
        "weather": {
            "temperatureC": 29.7,
            "humidityPct": 63,
            "precipitationMm": 0
        }
    }


@pytest.fixture
def verification_record():
    return {
        "PK": "VERIFY#dl-bmt#gfs_seamless#24",
        "SK": "DATE#2026-11-29",
        "schemaVersion": 1,
        "isFixture": False,
        "dataType": "VERIFICATION",
        "snapshotId": "verify-v1",
        "fetchedAt": TIME_1,
        "status": "VALID",
        "pairedHours": 24,
        "forecast": {
            "temperatureMeanC": 27.0
        },
        "reference": {
            "temperatureMeanC": 26.0
        }
    }


# ==============================================
# PRICE TESTS
# ==============================================

def test_insert_price(service, price_record):
    result = service.save_price(price_record)

    assert result == "WRITTEN"

    saved = service.get_item(
        price_record["PK"],
        price_record["SK"]
    )

    assert saved["priceVndPerKg"] == 72800


def test_duplicate_price(service, price_record):
    service.save_price(price_record)

    duplicate = dict(price_record)
    duplicate["fetchedAt"] = TIME_2

    assert (
        service.save_price(duplicate)
        == "UNCHANGED"
    )


def test_changed_price(service, price_record):
    service.save_price(price_record)

    updated = dict(price_record)

    updated.update({
        "snapshotId": "price-v2",
        "fetchedAt": TIME_2,
        "priceVndPerKg": 73000
    })

    assert service.save_price(updated) == "WRITTEN"

    saved = service.get_item(
        updated["PK"],
        updated["SK"]
    )

    assert saved["priceVndPerKg"] == 73000


def test_stale_price(service, price_record):
    service.save_price(price_record)

    stale = dict(price_record)

    stale.update({
        "snapshotId": "price-old",
        "fetchedAt": "2026-12-06T07:00:00Z",
        "priceVndPerKg": 70000
    })

    assert service.save_price(stale) == "STALE"


def test_price_has_no_ttl(service, price_record):
    price_record["expiresAt"] = 123456789

    service.save_price(price_record)

    saved = service.get_item(
        price_record["PK"],
        price_record["SK"]
    )

    assert "expiresAt" not in saved


# ==============================================
# WEATHER TESTS
# ==============================================

def test_weather_latest(service, current_record):
    assert (
        service.save_weather(current_record)
        == "WRITTEN"
    )

    latest = service.get_item(
        current_record["PK"],
        "LATEST"
    )

    assert latest["snapshotId"] == "weather-v1"


def test_weather_snapshot(service, current_record):
    service.save_weather(current_record)

    snapshot = service.get_item(
        current_record["PK"],
        "SNAPSHOT#weather-v1"
    )

    assert snapshot is not None
    assert "expiresAt" in snapshot


def test_snapshot_ttl(service, current_record):
    service.save_weather(current_record)

    snapshot = service.get_item(
        current_record["PK"],
        "SNAPSHOT#weather-v1"
    )

    now = int(
        datetime.now(timezone.utc).timestamp()
    )

    remaining = int(snapshot["expiresAt"]) - now

    assert 29 * 86400 <= remaining <= 30 * 86400


def test_latest_no_ttl(service, current_record):
    service.save_weather(current_record)

    latest = service.get_item(
        current_record["PK"],
        "LATEST"
    )

    assert "expiresAt" not in latest


def test_duplicate_weather(service, current_record):
    service.save_weather(current_record)

    duplicate = dict(current_record)
    duplicate["fetchedAt"] = TIME_2

    assert (
        service.save_weather(duplicate)
        == "UNCHANGED"
    )

    latest = service.get_item(
        current_record["PK"],
        "LATEST"
    )

    assert latest["fetchedAt"] == TIME_1


def test_changed_weather(service, current_record):
    service.save_weather(current_record)

    updated = copy.deepcopy(current_record)

    updated.update({
        "snapshotId": "weather-v2",
        "fetchedAt": TIME_2,
        "validTime": TIME_2
    })

    updated["weather"]["temperatureC"] = 30.0

    assert (
        service.save_weather(updated)
        == "WRITTEN"
    )

    latest = service.get_item(
        current_record["PK"],
        "LATEST"
    )

    assert latest["snapshotId"] == "weather-v2"

    assert service.get_item(
        current_record["PK"],
        "SNAPSHOT#weather-v1"
    ) is not None

    assert service.get_item(
        current_record["PK"],
        "SNAPSHOT#weather-v2"
    ) is not None


def test_stale_weather(service, current_record):
    service.save_weather(current_record)

    stale = copy.deepcopy(current_record)

    stale.update({
        "snapshotId": "weather-old",
        "fetchedAt": TIME_2,
        "validTime": "2026-12-06T07:00:00Z"
    })

    assert service.save_weather(stale) == "STALE"


# ==============================================
# FORECAST TESTS
# ==============================================

def test_stale_forecast_model_run(
    service,
    current_record
):
    forecast = dict(current_record)

    forecast.update({
        "PK": "WEATHER#dl-bmt#FORECAST",
        "dataType": "FORECAST",
        "validFrom": "2026-12-06T00:00:00Z",
        "validTo": "2026-12-12T23:00:00Z",
        "modelRunAt": "2026-12-06T06:00:00Z"
    })

    assert service.save_weather(forecast) == "WRITTEN"

    stale = dict(forecast)

    stale.update({
        "snapshotId": "forecast-old",
        "fetchedAt": TIME_2,
        "modelRunAt": "2026-12-06T00:00:00Z"
    })

    assert service.save_weather(stale) == "STALE"


# ==============================================
# VERIFICATION TESTS
# ==============================================

def test_valid_verification(
    service,
    verification_record
):
    assert (
        service.save_verification(verification_record)
        == "WRITTEN"
    )


def test_protect_valid_verification(
    service,
    verification_record
):
    service.save_verification(verification_record)

    invalid = dict(verification_record)

    invalid.update({
        "snapshotId": "verify-invalid",
        "fetchedAt": TIME_2,
        "status": "INSUFFICIENT_DATA",
        "pairedHours": 20,
        "forecast": None,
        "reference": None
    })

    assert (
        service.save_verification(invalid)
        == "INVALID_REPLACEMENT"
    )

    saved = service.get_item(
        verification_record["PK"],
        verification_record["SK"]
    )

    assert saved["status"] == "VALID"


# ==============================================
# HISTORICAL TESTS
# ==============================================

def test_save_historical(service, current_record):
    record = dict(current_record)

    record.update({
        "PK": "WEATHER#dl-bmt#REANALYSIS",
        "SK": "DATE#2026-11-29",
        "dataType": "REANALYSIS"
    })

    assert service.save_historical(record) == "WRITTEN"

    saved = service.get_item(
        record["PK"],
        record["SK"]
    )

    assert saved["dataType"] == "REANALYSIS"


# ==============================================
# FIXTURE AND VALIDATION TESTS
# ==============================================

def test_reject_fixture(service, price_record):
    price_record["isFixture"] = True

    with pytest.raises(ValidationError):
        service.save_record(price_record)


def test_fixture_conflict(service, price_record):
    service.allow_fixtures = True

    fixture = dict(price_record)
    fixture["isFixture"] = True

    service.save_record(fixture)

    assert (
        service.save_record(price_record)
        == "FIXTURE_CONFLICT"
    )


def test_missing_key(service, price_record):
    del price_record["PK"]

    with pytest.raises(ValidationError):
        service.save_record(price_record)


def test_invalid_timestamp(service, price_record):
    price_record["fetchedAt"] = "invalid"

    with pytest.raises(ValidationError):
        service.save_record(price_record)


# ==============================================
# HEALTH TESTS
# ==============================================

def test_health_success(service, current_record):
    pk = current_record["PK"]

    service.update_health(
        pk,
        source="open-meteo",
        success=True,
        attempted_at=TIME_1
    )

    health = service.get_item(pk, "HEALTH")

    assert health["status"] == "SUCCESS"
    assert health["lastSuccessAt"] == TIME_1


def test_health_failure(service, current_record):
    pk = current_record["PK"]

    service.update_health(
        pk,
        source="open-meteo",
        success=True,
        attempted_at=TIME_1
    )

    service.update_health(
        pk,
        source="open-meteo",
        success=False,
        error="API timeout",
        attempted_at=TIME_2
    )

    health = service.get_item(pk, "HEALTH")

    assert health["status"] == "FAILED"
    assert health["lastSuccessAt"] == TIME_1
    assert health["lastAttemptAt"] == TIME_2
    assert health["lastError"] == "API timeout"


def test_health_recovery(service, current_record):
    pk = current_record["PK"]

    service.update_health(
        pk,
        source="open-meteo",
        success=False,
        error="Timeout",
        attempted_at=TIME_1
    )

    service.update_health(
        pk,
        source="open-meteo",
        success=True,
        attempted_at=TIME_2
    )

    health = service.get_item(pk, "HEALTH")

    assert health["status"] == "SUCCESS"
    assert health["lastSuccessAt"] == TIME_2
    assert health["lastError"] is None


def test_stale_health(service, current_record):
    pk = current_record["PK"]

    service.update_health(
        pk,
        source="open-meteo",
        success=True,
        attempted_at=TIME_3
    )

    result = service.update_health(
        pk,
        source="open-meteo",
        success=False,
        error="Old error",
        attempted_at=TIME_2
    )

    assert result == "SKIPPED"

    health = service.get_item(pk, "HEALTH")

    assert health["status"] == "SUCCESS"


# ==============================================
# BATCH TESTS
# ==============================================

def test_batch_save(
    service,
    price_record,
    current_record
):
    result = service.save_records([
        price_record,
        current_record
    ])

    assert result["WRITTEN"] == 2
    assert result["FAILED"] == 0


def test_batch_duplicate(service, price_record):
    result = service.save_records([
        price_record,
        price_record
    ])

    assert result["WRITTEN"] == 1
    assert result["UNCHANGED"] == 1


def test_batch_partial_failure(
    service,
    price_record
):
    invalid = dict(price_record)
    invalid["isFixture"] = True

    result = service.save_records([
        invalid,
        price_record
    ])

    assert result["WRITTEN"] == 1
    assert result["FAILED"] == 1
    assert len(result["errors"]) == 1
