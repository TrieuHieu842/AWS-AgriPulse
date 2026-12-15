"""TV2.03: Coffee price analytics (latest delta, SMA7/SMA30, PRICE_CHANGE candidates)."""

from datetime import date
from typing import Any, Optional

from ..config.thresholds import DEFAULT_PRICE_SERIES_ID, SMA_LONG_WINDOW, SMA_SHORT_WINDOW


def _extract_market_date(item: dict[str, Any]) -> Optional[str]:
    raw = item.get("marketDate") or item.get("priceDate")
    if not raw or not isinstance(raw, str):
        return None
    try:
        return date.fromisoformat(raw.strip()).isoformat()
    except ValueError:
        return None


def _extract_price(item: dict[str, Any]) -> Optional[int]:
    val = item.get("priceVndPerKg")
    if val is None or isinstance(val, bool):
        return None
    try:
        num = int(round(float(val)))
        return num if num > 0 else None
    except (TypeError, ValueError):
        return None


def _compute_sma(prices_desc: list[int], window: int) -> tuple[Optional[float], Optional[str]]:
    if len(prices_desc) < window:
        return None, f"INSUFFICIENT_SESSIONS ({len(prices_desc)}/{window})"
    return round(sum(prices_desc[:window]) / window, 2), None


def analyze_prices(
    price_records: list[dict[str, Any]],
    *,
    market_region_id: str,
    series_id: str = DEFAULT_PRICE_SERIES_ID,
    trigger_market_date: Optional[str] = None,
    suppress_events: bool = False,
) -> dict[str, Any]:
    """Compute price summary, SMA7/SMA30, and optional PRICE_CHANGE payload.

    Never interpolates missing trading days; never computes SMA when sessions < window.
    Emits PRICE_CHANGE only when two consecutive valid sessions exist for the same
    series and the trigger matches the latest session (not a backfill).
    """
    valid_by_date: dict[str, dict[str, Any]] = {}
    for rec in price_records:
        if rec.get("seriesId") and rec.get("seriesId") != series_id:
            continue
        m_date = _extract_market_date(rec)
        price = _extract_price(rec)
        if m_date is None or price is None:
            continue
        valid_by_date[m_date] = {
            "marketDate": m_date,
            "priceVndPerKg": price,
            "source": rec.get("source"),
            "fetchedAt": rec.get("fetchedAt"),
            "currency": rec.get("currency") or "VND",
            "unit": rec.get("unit") or "kg",
        }

    ordered_dates = sorted(valid_by_date.keys(), reverse=True)
    ordered_records = [valid_by_date[d] for d in ordered_dates]
    prices_desc = [r["priceVndPerKg"] for r in ordered_records]

    if not ordered_records:
        return {
            "status": "INSUFFICIENT_DATA",
            "marketRegionId": market_region_id,
            "seriesId": series_id,
            "latestPrice": None,
            "latestDate": None,
            "previousPrice": None,
            "previousDate": None,
            "deltaVndPerKg": None,
            "deltaPct": None,
            "sma7": None,
            "sma7MissingReason": f"INSUFFICIENT_SESSIONS (0/{SMA_SHORT_WINDOW})",
            "sma30": None,
            "sma30MissingReason": f"INSUFFICIENT_SESSIONS (0/{SMA_LONG_WINDOW})",
            "sessionCount": 0,
            "history": [],
            "priceChangeCandidate": None,
        }

    latest = ordered_records[0]
    previous = ordered_records[1] if len(ordered_records) >= 2 else None

    delta_vnd = (
        latest["priceVndPerKg"] - previous["priceVndPerKg"] if previous is not None else None
    )
    delta_pct = (
        round((delta_vnd / previous["priceVndPerKg"]) * 100.0, 2)
        if previous is not None and previous["priceVndPerKg"] > 0
        else None
    )

    sma7, sma7_reason = _compute_sma(prices_desc, SMA_SHORT_WINDOW)
    sma30, sma30_reason = _compute_sma(prices_desc, SMA_LONG_WINDOW)

    price_change_candidate = None
    if not suppress_events and previous is not None:
        is_latest_trigger = (
            trigger_market_date is None or trigger_market_date == latest["marketDate"]
        )
        if is_latest_trigger:
            price_change_candidate = {
                "seriesId": series_id,
                "previousPrice": previous["priceVndPerKg"],
                "currentPrice": latest["priceVndPerKg"],
                "previousDate": previous["marketDate"],
                "currentDate": latest["marketDate"],
                "currency": latest["currency"],
                "unit": latest["unit"],
            }

    return {
        "status": "VALID",
        "marketRegionId": market_region_id,
        "seriesId": series_id,
        "latestPrice": latest["priceVndPerKg"],
        "latestDate": latest["marketDate"],
        "source": latest["source"],
        "fetchedAt": latest["fetchedAt"],
        "currency": latest["currency"],
        "unit": latest["unit"],
        "previousPrice": previous["priceVndPerKg"] if previous else None,
        "previousDate": previous["marketDate"] if previous else None,
        "deltaVndPerKg": delta_vnd,
        "deltaPct": delta_pct,
        "sma7": sma7,
        "sma7MissingReason": sma7_reason,
        "sma30": sma30,
        "sma30MissingReason": sma30_reason,
        "sessionCount": len(ordered_records),
        "history": ordered_records[:30],
        "priceChangeCandidate": price_change_candidate,
    }
