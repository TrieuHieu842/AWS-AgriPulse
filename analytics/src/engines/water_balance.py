"""TV2.04: Water balance (ET0 - precipitation) over consecutive 7 and 14 calendar days."""

from datetime import date, datetime, timedelta
from typing import Any, Optional

from ..config.thresholds import WATER_BALANCE_WINDOWS
from ..utils.time_utils import vn_today


def _extract_reanalysis_day(item: dict[str, Any]) -> Optional[tuple[date, float, float]]:
    raw_date = item.get("validDate")
    if not raw_date or not isinstance(raw_date, str):
        return None
    try:
        parsed_date = date.fromisoformat(raw_date.strip())
    except ValueError:
        return None

    weather = item.get("weather") or {}
    et0 = weather.get("et0Mm")
    rain = weather.get("precipitationMm")
    if et0 is None or rain is None or isinstance(et0, bool) or isinstance(rain, bool):
        return None

    return parsed_date, float(et0), float(rain)


def _compute_window(
    by_date: dict[date, tuple[float, float]],
    end_date: Optional[date],
    window_days: int,
    ref_today: date,
) -> dict[str, Any]:
    if end_date is None:
        return {
            "windowDays": window_days,
            "status": "INSUFFICIENT_DATA",
            "missingReason": "NO_REANALYSIS_RECORDS",
            "startDate": None,
            "endDate": None,
            "n": 0,
            "lagDays": None,
            "totalEt0Mm": None,
            "totalRainMm": None,
            "differenceMm": None,
            "note": "Thiếu dữ liệu khí tượng tái phân tích để tổng hợp ET₀.",
        }

    expected_dates = [
        end_date - timedelta(days=offset) for offset in range(window_days - 1, -1, -1)
    ]
    missing_dates = [d.isoformat() for d in expected_dates if d not in by_date]
    if missing_dates:
        return {
            "windowDays": window_days,
            "status": "INSUFFICIENT_DATA",
            "missingReason": f"NON_CONSECUTIVE_DAYS (missing {len(missing_dates)} day(s), e.g. {missing_dates[0]})",
            "startDate": expected_dates[0].isoformat(),
            "endDate": end_date.isoformat(),
            "n": window_days - len(missing_dates),
            "lagDays": max(0, (ref_today - end_date).days),
            "totalEt0Mm": None,
            "totalRainMm": None,
            "differenceMm": None,
            "note": "Không tự ghép các ngày rời rạc khi thiếu ngày lịch liên tiếp.",
        }

    total_et0 = round(sum(by_date[d][0] for d in expected_dates), 2)
    total_rain = round(sum(by_date[d][1] for d in expected_dates), 2)
    diff = round(total_et0 - total_rain, 2)
    lag_days = max(0, (ref_today - end_date).days)

    if diff > 0:
        summary_note = (
            f"Trong {window_days} ngày liên tiếp, ET₀ vượt lượng mưa {diff:.1f} mm; "
            "chỉ mang tính tham khảo khí tượng, cần kiểm tra độ ẩm đất thực tế tại vườn."
        )
    else:
        summary_note = (
            f"Trong {window_days} ngày liên tiếp, lượng mưa cao hơn hoặc bằng ET₀ ({abs(diff):.1f} mm); "
            "kiểm tra thoát nước thực tế tại vườn."
        )

    return {
        "windowDays": window_days,
        "status": "VALID",
        "missingReason": None,
        "startDate": expected_dates[0].isoformat(),
        "endDate": end_date.isoformat(),
        "n": window_days,
        "lagDays": lag_days,
        "totalEt0Mm": total_et0,
        "totalRainMm": total_rain,
        "differenceMm": diff,
        "source": "open-meteo-historical (ERA5 reanalysis)",
        "note": summary_note,
    }


def compute_water_balance(
    reanalysis_records: list[dict[str, Any]],
    *,
    now: Optional[datetime] = None,
    windows: tuple[int, ...] = WATER_BALANCE_WINDOWS,
) -> dict[str, Any]:
    """Compute ET0 - rainfall balance over consecutive 7 and 14 calendar days."""
    by_date: dict[date, tuple[float, float]] = {}
    for item in reanalysis_records:
        extracted = _extract_reanalysis_day(item)
        if extracted is not None:
            d, et0, rain = extracted
            by_date[d] = (et0, rain)

    ref_today = vn_today(now)
    latest_date = max(by_date.keys()) if by_date else None

    result: dict[str, Any] = {
        "latestReferenceDate": latest_date.isoformat() if latest_date else None,
        "referenceType": "REANALYSIS",
        "windows": {},
    }
    for w in windows:
        result["windows"][str(w)] = _compute_window(by_date, latest_date, w, ref_today)

    return result
