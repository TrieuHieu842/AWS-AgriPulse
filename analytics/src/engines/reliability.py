"""TV2.07: Freshness, modelFreshness, CONFLICT gate, and CORRECTION detection."""

from datetime import datetime
from typing import Any, Optional

from ..config.thresholds import (
    CURRENT_STALE_MINUTES,
    CURRENT_UNAVAILABLE_MINUTES,
    FORECAST_STALE_MINUTES,
    FORECAST_UNAVAILABLE_MINUTES,
)
from ..utils.time_utils import age_minutes, utc_now


def _classify_stream_freshness(
    record: Optional[dict[str, Any]],
    health: Optional[dict[str, Any]],
    *,
    now: datetime,
    stale_minutes: int,
    unavailable_minutes: int,
) -> dict[str, Any]:
    if record is None:
        return {
            "status": "UNAVAILABLE",
            "reason": "DATA_MISSING",
            "validTime": None,
            "lastSuccessAt": health.get("lastSuccessAt") if health else None,
            "ageMinutes": None,
            "modelFreshness": "UNKNOWN",
        }

    ref_valid = record.get("validTime") or record.get("validFrom")
    ref_success = (health or {}).get("lastSuccessAt") or record.get("fetchedAt")

    success_age = age_minutes(ref_success, now)
    valid_age = age_minutes(record.get("validTime"), now) if record.get("validTime") else None

    effective_age = success_age
    if valid_age is not None and (effective_age is None or valid_age > effective_age):
        effective_age = valid_age

    if effective_age is None:
        status = "UNAVAILABLE"
        reason = "TIMESTAMP_MISSING"
    elif effective_age > unavailable_minutes:
        status = "UNAVAILABLE"
        reason = f"AGE_EXCEEDED_{unavailable_minutes}M"
    elif effective_age > stale_minutes:
        status = "STALE"
        reason = f"AGE_EXCEEDED_{stale_minutes}M"
    else:
        status = "FRESH"
        reason = None

    model_run_at = record.get("modelRunAt")
    if model_run_at:
        m_age = age_minutes(model_run_at, now)
        model_freshness = "KNOWN" if m_age is not None else "UNKNOWN"
    else:
        model_freshness = "UNKNOWN"

    return {
        "status": status,
        "reason": reason,
        "validTime": ref_valid,
        "lastSuccessAt": ref_success,
        "fetchedAt": record.get("fetchedAt"),
        "modelRunAt": model_run_at,
        "modelFreshness": model_freshness,
        "ageMinutes": round(effective_age, 1) if effective_age is not None else None,
    }


def _detect_conflict(
    current_record: Optional[dict[str, Any]],
    secondary_current: Optional[dict[str, Any]],
) -> Optional[dict[str, Any]]:
    if not current_record or not secondary_current:
        return None
    p_rain = float(((current_record.get("weather") or {}).get("precipitationMm")) or 0.0) >= 0.5
    s_rain = float(((secondary_current.get("weather") or {}).get("precipitationMm")) or 0.0) >= 0.5
    if p_rain != s_rain:
        return {
            "detected": True,
            "primaryRain": p_rain,
            "secondaryRain": s_rain,
            "secondarySource": secondary_current.get("source"),
            "note": "Nguồn phụ mâu thuẫn với nguồn chính; ưu tiên lưu ý phòng ngừa mưa.",
        }
    return None


def apply_reliability_gate(
    *,
    current_record: Optional[dict[str, Any]],
    current_health: Optional[dict[str, Any]],
    forecast_record: Optional[dict[str, Any]],
    forecast_health: Optional[dict[str, Any]],
    secondary_current: Optional[dict[str, Any]],
    raw_advice: list[dict[str, Any]],
    weather_windows: dict[str, Any],
    previous_insight: Optional[dict[str, Any]],
    now: Optional[datetime] = None,
) -> dict[str, Any]:
    """Compute overall reliability status, gate rain-sensitive advice, and detect CORRECTION."""
    ref_now = now or utc_now()

    current_info = _classify_stream_freshness(
        current_record,
        current_health,
        now=ref_now,
        stale_minutes=CURRENT_STALE_MINUTES,
        unavailable_minutes=CURRENT_UNAVAILABLE_MINUTES,
    )
    forecast_info = _classify_stream_freshness(
        forecast_record,
        forecast_health,
        now=ref_now,
        stale_minutes=FORECAST_STALE_MINUTES,
        unavailable_minutes=FORECAST_UNAVAILABLE_MINUTES,
    )
    conflict_info = _detect_conflict(current_record, secondary_current)

    statuses = {current_info["status"], forecast_info["status"]}
    if conflict_info:
        overall_status = "CONFLICT"
    elif "UNAVAILABLE" in statuses:
        overall_status = "UNAVAILABLE"
    elif "STALE" in statuses:
        overall_status = "STALE"
    else:
        overall_status = "FRESH"

    suppress_rain_sensitive = overall_status in {"STALE", "UNAVAILABLE", "CONFLICT"}

    gated_advice: list[dict[str, Any]] = []
    suppressed_rule_ids: list[str] = []

    for item in raw_advice:
        if suppress_rain_sensitive and item.get("sensitiveToRain"):
            suppressed_rule_ids.append(item["ruleId"])
            continue
        gated_advice.append(item)

    if conflict_info:
        gated_advice.insert(
            0,
            {
                "ruleId": "SAFETY_CONFLICT_PRECAUTION",
                "version": 1,
                "seasonContext": "AN_TOAN_DU_LIEU",
                "sensitiveToRain": False,
                "message": (
                    "Các nguồn thời tiết đang có mâu thuẫn về khả năng mưa. "
                    "Tạm ẩn khung giờ phơi/phun an toàn; ưu tiên chuẩn bị che phủ và kiểm tra thực tế tại vườn."
                ),
                "sourceReference": "AgriPulse Reliability Gate",
                "thresholdType": "SAFETY_GATE",
                "reviewStatus": "APPROVED",
            },
        )
    elif overall_status in {"STALE", "UNAVAILABLE"}:
        gated_advice.insert(
            0,
            {
                "ruleId": f"SAFETY_{overall_status}_DATA",
                "version": 1,
                "seasonContext": "AN_TOAN_DU_LIEU",
                "sensitiveToRain": False,
                "message": (
                    "Dữ liệu thời tiết đang cũ hoặc tạm thiếu; tạm hạn chế các gợi ý nhạy cảm với mưa "
                    "(phơi cà phê, phun thuốc)."
                ),
                "sourceReference": "AgriPulse Reliability Gate",
                "thresholdType": "SAFETY_GATE",
                "reviewStatus": "APPROVED",
            },
        )

    gated_windows = dict(weather_windows)
    if suppress_rain_sensitive:
        gated_windows = {
            **weather_windows,
            "status": "RESTRICTED",
            "restrictedReason": overall_status,
            "windows": [],
            "note": "Ẩn khung giờ thời tiết chắc chắn vì dữ liệu không đủ tin cậy.",
        }

    # Detect whether a meaningful shift warrants a CORRECTION event
    correction_needed = False
    correction_reason = None
    if previous_insight:
        prev_status = previous_insight.get("status")
        prev_advice_ids = {a.get("ruleId") for a in (previous_insight.get("advice") or [])}
        curr_advice_ids = {a.get("ruleId") for a in gated_advice}

        # Meaningful shift: new rain warning appeared when previously dry/sunny,
        # or reliability degraded to CONFLICT/UNAVAILABLE after fresh digest
        became_rain_warning = (
            "RULE_HARVEST_RAIN_COVER" in curr_advice_ids
            and "RULE_HARVEST_RAIN_COVER" not in prev_advice_ids
        )
        lost_dry_window = (
            len((previous_insight.get("weatherWindows") or {}).get("windows") or []) > 0
            and len(gated_windows.get("windows") or []) == 0
        )
        reliability_degraded = prev_status == "FRESH" and overall_status in {"CONFLICT", "UNAVAILABLE"}

        if became_rain_warning or (lost_dry_window and overall_status == "FRESH") or reliability_degraded:
            correction_needed = True
            correction_reason = (
                "RAIN_UPDATE" if became_rain_warning else
                "RELIABILITY_DOWNGRADE" if reliability_degraded else
                "WINDOW_REVOKED"
            )

    return {
        "status": overall_status,
        "modelFreshness": (
            "UNKNOWN"
            if current_info["modelFreshness"] == "UNKNOWN"
            or forecast_info["modelFreshness"] == "UNKNOWN"
            else "KNOWN"
        ),
        "current": current_info,
        "forecast": forecast_info,
        "conflict": conflict_info,
        "suppressedRuleIds": suppressed_rule_ids,
        "advice": gated_advice,
        "weatherWindows": gated_windows,
        "correctionNeeded": correction_needed,
        "correctionReason": correction_reason,
    }
