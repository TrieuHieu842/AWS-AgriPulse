
import pytest

from src.utils.schema import (
    price_pk,
    weather_pk,
    verification_pk,
    date_key,
    snapshot_sk,
    utc_now
)


def test_price_key():
    assert price_pk(
        "dak-lak", "robusta-domestic"
    ) == "PRICE#dak-lak#robusta-domestic"


def test_current_key():
    assert weather_pk(
        "dl-bmt", "CURRENT"
    ) == "WEATHER#dl-bmt#CURRENT"


def test_forecast_key():
    assert weather_pk(
        "dl-bmt", "FORECAST"
    ) == "WEATHER#dl-bmt#FORECAST"


def test_reanalysis_key():
    assert weather_pk(
        "dl-bmt", "REANALYSIS"
    ) == "WEATHER#dl-bmt#REANALYSIS"


def test_verification_key():
    assert verification_pk(
        "dl-bmt", "gfs_seamless", 24
    ) == "VERIFY#dl-bmt#gfs_seamless#24"


def test_date_key():
    assert date_key("2026-12-05") == "DATE#2026-12-05"


def test_snapshot_key():
    assert snapshot_sk("sample-01") == "SNAPSHOT#sample-01"


def test_invalid_weather_type():
    with pytest.raises(ValueError):
        weather_pk("dl-bmt", "UNKNOWN")


def test_invalid_lead():
    with pytest.raises(ValueError):
        verification_pk("dl-bmt", "gfs_seamless", 12)


def test_invalid_date():
    with pytest.raises(ValueError):
        date_key("2026-13-05")


def test_utc():
    assert utc_now().endswith("Z")
