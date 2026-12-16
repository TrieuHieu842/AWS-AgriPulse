"""Tests for TV2.04 ET0 water balance (7/14 consecutive calendar days, T14)."""

from datetime import datetime, timezone

from src.engines.water_balance import compute_water_balance


def _make_reanalysis_days(dates: list[str], et0: float = 4.0, rain: float = 1.0):
    return [
        {
            "validDate": d,
            "weather": {"et0Mm": et0, "precipitationMm": rain},
        }
        for d in dates
    ]


def test_7_and_14_consecutive_days_valid():
    dates = [f"2026-11-{d:02d}" for d in range(15, 29)]  # 14 consecutive days Nov 15..28
    records = _make_reanalysis_days(dates, et0=4.5, rain=1.5)
    now = datetime(2026, 11, 30, 2, 0, tzinfo=timezone.utc)

    res = compute_water_balance(records, now=now)
    w7 = res["windows"]["7"]
    w14 = res["windows"]["14"]

    assert w7["status"] == "VALID"
    assert w7["startDate"] == "2026-11-22"
    assert w7["endDate"] == "2026-11-28"
    assert w7["lagDays"] == 2
    assert w7["differenceMm"] == 21.0

    assert w14["status"] == "VALID"
    assert w14["startDate"] == "2026-11-15"
    assert w14["differenceMm"] == 42.0


def test_non_consecutive_days_rejected_t14():
    # Missing Nov 25 -> 7-day window ending Nov 28 has a gap; must NOT stitch non-adjacent days
    dates = [f"2026-11-{d:02d}" for d in range(20, 29) if d != 25]
    records = _make_reanalysis_days(dates)
    now = datetime(2026, 11, 29, 2, 0, tzinfo=timezone.utc)

    res = compute_water_balance(records, now=now)
    assert res["windows"]["7"]["status"] == "INSUFFICIENT_DATA"
    assert res["windows"]["7"]["differenceMm"] is None
    assert "NON_CONSECUTIVE_DAYS" in res["windows"]["7"]["missingReason"]
