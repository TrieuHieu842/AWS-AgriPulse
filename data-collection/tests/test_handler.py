
import copy

import pytest

from src import app


REGIONS = [
    {
        "weatherRegionId": "dl-bmt",
        "marketRegionId": "dak-lak",
        "latitude": 12.67,
        "longitude": 108.04
    },
    {
        "weatherRegionId": "gl-pl",
        "marketRegionId": "gia-lai",
        "latitude": 13.98,
        "longitude": 108.00
    }
]


class FakeService:

    def __init__(self):
        self.records = []
        self.health = []
        self.fail_write = False

    def save_records(self, records):
        self.records.extend(records)

        count = len(records)

        return {
            "WRITTEN": (
                0 if self.fail_write else count
            ),
            "UNCHANGED": 0,
            "STALE": 0,
            "INVALID_REPLACEMENT": 0,
            "FIXTURE_CONFLICT": 0,
            "FAILED": (
                count if self.fail_write else 0
            ),
            "errors": []
        }

    def update_health(self, **kwargs):
        self.health.append(kwargs)

        return "UPDATED"


@pytest.fixture
def service():
    return FakeService()


@pytest.fixture(autouse=True)
def mock_regions(monkeypatch):
    monkeypatch.setattr(
        app,
        "load_regions",
        lambda: copy.deepcopy(REGIONS)
    )


def fake_current(region):
    return {
        "PK": (
            f"WEATHER#{region['weatherRegionId']}"
            "#CURRENT"
        ),
        "SK": "LATEST",
        "dataType": "CURRENT",
        "isFixture": False
    }


def fake_forecast(region):
    return {
        "PK": (
            f"WEATHER#{region['weatherRegionId']}"
            "#FORECAST"
        ),
        "SK": "LATEST",
        "dataType": "FORECAST",
        "isFixture": False
    }


def fake_historical(region, days):
    return [
        {
            "PK": (
                f"WEATHER#{region['weatherRegionId']}"
                "#REANALYSIS"
            ),
            "SK": "DATE#2026-11-29",
            "dataType": "REANALYSIS",
            "isFixture": False
        }
    ]


def fake_verification(region, days):
    return [
        {
            "PK": (
                f"VERIFY#{region['weatherRegionId']}"
                f"#gfs_seamless#{lead}"
            ),
            "SK": "DATE#2026-11-29",
            "dataType": "VERIFICATION",
            "isFixture": False
        }
        for lead in [24, 48, 72]
    ]


def fake_prices():
    records = [
        {
            "marketRegionId": region,
            "dataType": "PRICE",
            "isFixture": False
        }
        for region in app.CHO_CAPHE_URLS
    ]

    return records, {}


# ==============================================
# EVENT VALIDATION
# ==============================================

@pytest.mark.parametrize(
    "job",
    [
        "current",
        "forecast",
        "historical",
        "verification",
        "price"
    ]
)
def test_valid_jobs(job):
    result, days = app.validate_event({
        "job": job
    })

    assert result == job
    assert days == 7


@pytest.mark.parametrize(
    "event",
    [
        {},
        {"job": "unknown"},
        {"job": "historical", "days": 0},
        {"job": "historical", "days": 61},
        {"job": "historical", "days": True},
        {"job": "verification", "days": "7"},
        {"job": "current", "days": 7},
        None
    ]
)
def test_invalid_event(event):
    with pytest.raises(ValueError):
        app.validate_event(event)


# ==============================================
# COLLECTOR ROUTING
# ==============================================

def test_current_job(service, monkeypatch):
    monkeypatch.setattr(
        app,
        "collect_current",
        fake_current
    )

    result = app.execute_job(
        {"job": "current"},
        service
    )

    assert result["status"] == "SUCCESS"
    assert result["WRITTEN"] == 2
    assert result["successfulTargets"] == 2
    assert len(service.health) == 2


def test_forecast_job(service, monkeypatch):
    monkeypatch.setattr(
        app,
        "collect_forecast",
        fake_forecast
    )

    result = app.execute_job(
        {"job": "forecast"},
        service
    )

    assert result["status"] == "SUCCESS"
    assert result["WRITTEN"] == 2


def test_historical_job(service, monkeypatch):
    monkeypatch.setattr(
        app,
        "collect_historical",
        fake_historical
    )

    result = app.execute_job(
        {
            "job": "historical",
            "days": 60
        },
        service
    )

    assert result["status"] == "SUCCESS"
    assert result["WRITTEN"] == 2


def test_verification_job(service, monkeypatch):
    monkeypatch.setattr(
        app,
        "collect_verification",
        fake_verification
    )

    result = app.execute_job(
        {"job": "verification"},
        service
    )

    assert result["status"] == "SUCCESS"
    assert result["WRITTEN"] == 6
    assert len(service.health) == 6


def test_price_job(service, monkeypatch):
    monkeypatch.setenv(
        "PRICE_COLLECTION_ENABLED",
        "true"
    )

    monkeypatch.setattr(
        app,
        "collect_all_prices",
        fake_prices
    )

    result = app.execute_job(
        {"job": "price"},
        service
    )

    assert result["status"] == "SUCCESS"
    assert result["WRITTEN"] == 4
    assert result["successfulTargets"] == 4


def test_price_disabled(service, monkeypatch):
    monkeypatch.setenv(
        "PRICE_COLLECTION_ENABLED",
        "false"
    )

    def unexpected_call():
        pytest.fail("Price source must not be called")

    monkeypatch.setattr(
        app,
        "collect_all_prices",
        unexpected_call
    )

    result = app.execute_job(
        {"job": "price"},
        service
    )

    assert result["status"] == "FAILED"
    assert result["WRITTEN"] == 0


# ==============================================
# FAILURE HANDLING
# ==============================================

def test_partial_failure(service, monkeypatch):

    def collector(region):
        if region["weatherRegionId"] == "dl-bmt":
            raise RuntimeError("API timeout")

        return fake_current(region)

    monkeypatch.setattr(
        app,
        "collect_current",
        collector
    )

    result = app.execute_job(
        {"job": "current"},
        service
    )

    assert result["status"] == "PARTIAL_FAILURE"
    assert result["successfulTargets"] == 1
    assert result["failedTargets"] == 1
    assert result["WRITTEN"] == 1


def test_total_failure(service, monkeypatch):

    def collector(region):
        raise RuntimeError("Source unavailable")

    monkeypatch.setattr(
        app,
        "collect_current",
        collector
    )

    result = app.execute_job(
        {"job": "current"},
        service
    )

    assert result["status"] == "FAILED"
    assert result["failedTargets"] == 2
    assert result["WRITTEN"] == 0


def test_persistence_failure(service, monkeypatch):
    service.fail_write = True

    monkeypatch.setattr(
        app,
        "collect_current",
        fake_current
    )

    result = app.execute_job(
        {"job": "current"},
        service
    )

    assert result["status"] == "FAILED"
    assert result["FAILED"] == 2

    assert all(
        item["success"] is False
        for item in service.health
    )


def test_empty_collection(service, monkeypatch):
    monkeypatch.setattr(
        app,
        "collect_historical",
        lambda region, days: []
    )

    result = app.execute_job(
        {"job": "historical"},
        service
    )

    assert result["status"] == "FAILED"
    assert result["failedTargets"] == 2


# ==============================================
# LAMBDA ENTRY POINT
# ==============================================

def test_lambda_success(service, monkeypatch):
    monkeypatch.setattr(
        app,
        "DynamoDBService",
        lambda **kwargs: service
    )

    monkeypatch.setattr(
        app,
        "collect_current",
        fake_current
    )

    result = app.lambda_handler(
        {"job": "current"},
        None
    )

    assert result["status"] == "SUCCESS"


def test_lambda_failure(service, monkeypatch):
    monkeypatch.setattr(
        app,
        "DynamoDBService",
        lambda **kwargs: service
    )

    def collector(region):
        raise RuntimeError("API unavailable")

    monkeypatch.setattr(
        app,
        "collect_current",
        collector
    )

    with pytest.raises(RuntimeError):
        app.lambda_handler(
            {"job": "current"},
            None
        )
