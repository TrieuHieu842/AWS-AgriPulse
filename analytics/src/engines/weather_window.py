"""TV2.04: Sliding Window calculation on hourly weather forecasts."""

from datetime import datetime, timedelta
from typing import Any, Optional

from ..config.thresholds import (
    DAYTIME_END_HOUR_VN,
    DAYTIME_START_HOUR_VN,
    WEATHER_WINDOW_MAX_PRECIP_MM,
    WEATHER_WINDOW_MAX_RAIN_PROB,
    WEATHER_WINDOW_MIN_HOURS,
)
from ..utils.time_utils import parse_iso_utc, to_iso_utc, to_vn_datetime


def _is_suitable_hour(
    entry: dict[str, Any],
    *,
    max_rain_prob: float,
    max_precip_mm: float,
    start_hour_vn: int,
    end_hour_vn: int,
) -> Optional[datetime]:
    """Return parsed UTC datetime if hour meets daytime and meteorological thresholds."""
    dt = parse_iso_utc(entry.get("validTime"))
    if dt is None:
        return None

    rain_prob = entry.get("rainProbabilityPct")
    precip = entry.get("precipitationMm")
    if rain_prob is None or precip is None:
        return None

    vn_dt = to_vn_datetime(dt)
    if not (start_hour_vn <= vn_dt.hour <= end_hour_vn):
        return None

    if float(rain_prob) > max_rain_prob or float(precip) > max_precip_mm:
        return None

    return dt


def find_weather_windows(
    forecast_record: Optional[dict[str, Any]],
    *,
    min_hours: int = WEATHER_WINDOW_MIN_HOURS,
    max_rain_prob: float = WEATHER_WINDOW_MAX_RAIN_PROB,
    max_precip_mm: float = WEATHER_WINDOW_MAX_PRECIP_MM,
    start_hour_vn: int = DAYTIME_START_HOUR_VN,
    end_hour_vn: int = DAYTIME_END_HOUR_VN,
) -> dict[str, Any]:
    """Identify contiguous daytime hourly blocks suitable for dry-weather farm work.

    Strictly checks 1-hour continuity (`next_dt - prev_dt == 3600s`) so missing
    forecast hours never get bridged into a fake continuous window.
    """
    if not forecast_record or not isinstance(forecast_record.get("hourly"), list):
        return {
            "status": "INSUFFICIENT_DATA",
            "missingReason": "FORECAST_HOURLY_MISSING",
            "windows": [],
            "updatedAt": forecast_record.get("fetchedAt") if forecast_record else None,
            "criteria": {
                "minHours": min_hours,
                "maxRainProbabilityPct": max_rain_prob,
                "maxPrecipitationMm": max_precip_mm,
                "daytimeHoursVn": f"{start_hour_vn:02d}:00-{end_hour_vn:02d}:59",
            },
        }

    parsed_entries: list[tuple[datetime, dict[str, Any]]] = []
    for raw in forecast_record["hourly"]:
        dt = parse_iso_utc(raw.get("validTime"))
        if dt is not None:
            parsed_entries.append((dt, raw))

    parsed_entries.sort(key=lambda pair: pair[0])

    if not parsed_entries:
        return {
            "status": "INSUFFICIENT_DATA",
            "missingReason": "NO_VALID_HOURLY_TIMESTAMPS",
            "windows": [],
            "updatedAt": forecast_record.get("fetchedAt"),
            "criteria": {
                "minHours": min_hours,
                "maxRainProbabilityPct": max_rain_prob,
                "maxPrecipitationMm": max_precip_mm,
                "daytimeHoursVn": f"{start_hour_vn:02d}:00-{end_hour_vn:02d}:59",
            },
        }

    runs: list[list[tuple[datetime, dict[str, Any]]]] = []
    current_run: list[tuple[datetime, dict[str, Any]]] = []

    for dt, entry in parsed_entries:
        ok_dt = _is_suitable_hour(
            entry,
            max_rain_prob=max_rain_prob,
            max_precip_mm=max_precip_mm,
            start_hour_vn=start_hour_vn,
            end_hour_vn=end_hour_vn,
        )
        if ok_dt is None:
            if len(current_run) >= min_hours:
                runs.append(current_run)
            current_run = []
            continue

        if not current_run or (ok_dt - current_run[-1][0]) == timedelta(hours=1):
            current_run.append((ok_dt, entry))
        else:
            if len(current_run) >= min_hours:
                runs.append(current_run)
            current_run = [(ok_dt, entry)]

    if len(current_run) >= min_hours:
        runs.append(current_run)

    windows = []
    for run in runs:
        start_dt = run[0][0]
        end_dt = run[-1][0] + timedelta(hours=1)
        max_prob = max(float(item[1]["rainProbabilityPct"]) for item in run)
        total_precip = round(sum(float(item[1]["precipitationMm"]) for item in run), 2)
        windows.append(
            {
                "startTime": to_iso_utc(start_dt),
                "endTime": to_iso_utc(end_dt),
                "startTimeVn": to_vn_datetime(start_dt).isoformat(),
                "endTimeVn": to_vn_datetime(end_dt).isoformat(),
                "durationHours": len(run),
                "maxRainProbabilityPct": max_prob,
                "totalPrecipitationMm": total_precip,
                "note": "Khung tham khảo kỹ thuật (ban ngày, xác suất mưa thấp, liên tục).",
            }
        )

    return {
        "status": "VALID",
        "missingReason": None,
        "windows": windows,
        "updatedAt": forecast_record.get("fetchedAt"),
        "criteria": {
            "minHours": min_hours,
            "maxRainProbabilityPct": max_rain_prob,
            "maxPrecipitationMm": max_precip_mm,
            "daytimeHoursVn": f"{start_hour_vn:02d}:00-{end_hour_vn:02d}:59",
        },
    }
