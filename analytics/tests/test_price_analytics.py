"""Tests for TV2.03 price analytics (SMA7/30, missing sessions, PRICE_CHANGE, backfill)."""

from src.engines.price_analytics import analyze_prices


def _make_prices(count: int, start_price: int = 70000, step: int = 100):
    items = []
    for i in range(count):
        day = f"2026-11-{i + 1:02d}"
        items.append(
            {
                "marketRegionId": "dak-lak",
                "seriesId": "robusta-domestic",
                "marketDate": day,
                "priceVndPerKg": start_price + i * step,
                "currency": "VND",
                "unit": "kg",
                "source": "chocaphe.vn",
            }
        )
    return items


def test_sma7_valid_and_sma30_missing_never_interpolated():
    records = _make_prices(10, start_price=70000, step=100)
    res = analyze_prices(records, market_region_id="dak-lak", trigger_market_date="2026-11-10")

    assert res["status"] == "VALID"
    assert res["latestPrice"] == 70900
    assert res["previousPrice"] == 70800
    assert res["deltaVndPerKg"] == 100
    assert res["sma7"] == 70600.0
    assert res["sma30"] is None
    assert "INSUFFICIENT_SESSIONS (10/30)" in res["sma30MissingReason"]
    assert res["priceChangeCandidate"] is not None
    assert res["priceChangeCandidate"]["currentDate"] == "2026-11-10"
    assert res["priceChangeCandidate"]["previousDate"] == "2026-11-09"


def test_sma30_valid_with_30_sessions():
    records = _make_prices(30, start_price=68000, step=100)
    res = analyze_prices(records, market_region_id="dak-lak")

    assert res["sma30"] == 69450.0
    assert res["sma30MissingReason"] is None


def test_backfill_or_old_date_suppresses_price_change_t15():
    records = _make_prices(8)
    # Triggered by an older historical record -> no PRICE_CHANGE alert
    res_old = analyze_prices(records, market_region_id="dak-lak", trigger_market_date="2026-11-03")
    assert res_old["priceChangeCandidate"] is None

    # Explicitly suppressed during rebuild/backfill -> no PRICE_CHANGE alert
    res_suppressed = analyze_prices(
        records, market_region_id="dak-lak", trigger_market_date="2026-11-08", suppress_events=True
    )
    assert res_suppressed["priceChangeCandidate"] is None


def test_single_session_produces_no_price_change():
    records = _make_prices(1)
    res = analyze_prices(records, market_region_id="dak-lak")
    assert res["status"] == "VALID"
    assert res["previousPrice"] is None
    assert res["priceChangeCandidate"] is None
