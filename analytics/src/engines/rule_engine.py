"""TV2.06: Rule-based Robusta cultivation advisory engine (approved rules only)."""

from datetime import datetime
from typing import Any, Optional

from ..utils.time_utils import to_vn_datetime, utc_now


def _extract_forecast_metrics(forecast_record: Optional[dict[str, Any]]) -> dict[str, Any]:
    if not forecast_record or not isinstance(forecast_record.get("hourly"), list):
        return {
            "maxRainProb24h": None,
            "totalRain24hMm": None,
            "rainExpected24h": False,
        }

    hourly = forecast_record["hourly"][:24]
    if not hourly:
        return {
            "maxRainProb24h": None,
            "totalRain24hMm": None,
            "rainExpected24h": False,
        }

    max_prob = max(float(h.get("rainProbabilityPct") or 0.0) for h in hourly)
    total_rain = round(sum(float(h.get("precipitationMm") or 0.0) for h in hourly), 2)
    return {
        "maxRainProb24h": max_prob,
        "totalRain24hMm": total_rain,
        "rainExpected24h": total_rain >= 1.0 or max_prob >= 50.0,
    }


def _extract_current_rain(current_record: Optional[dict[str, Any]]) -> bool:
    if not current_record:
        return False
    weather = current_record.get("weather") or {}
    precip = float(weather.get("precipitationMm") or 0.0)
    code = int(weather.get("weatherCode") or 0)
    return precip >= 0.5 or code >= 51


def _rule_matches(
    rule: dict[str, Any],
    *,
    month_vn: int,
    rain_expected: bool,
    rain_now: bool,
    total_rain_24h: Optional[float],
    max_rain_prob_24h: Optional[float],
    has_dry_window: bool,
    water_diff_7d: Optional[float],
) -> bool:
    cond = rule.get("condition") or {}

    allowed_months = cond.get("months")
    if allowed_months and month_vn not in allowed_months:
        return False

    if cond.get("requiresRainNow") is True and not rain_now:
        return False

    if cond.get("requiresRainForecast") is True and not (rain_expected or rain_now):
        return False

    if cond.get("requiresDryWindow") is True and not has_dry_window:
        return False

    min_rain_24h = cond.get("minRain24hMm")
    if min_rain_24h is not None:
        if total_rain_24h is None or total_rain_24h < float(min_rain_24h):
            return False

    min_prob = cond.get("minRainProbPct")
    if min_prob is not None:
        if max_rain_prob_24h is None or max_rain_prob_24h < float(min_prob):
            return False

    min_et0_diff = cond.get("minWaterDeficit7dMm")
    if min_et0_diff is not None:
        if water_diff_7d is None or water_diff_7d < float(min_et0_diff):
            return False

    return True


def evaluate_rules(
    approved_rules: list[dict[str, Any]],
    *,
    current_record: Optional[dict[str, Any]],
    forecast_record: Optional[dict[str, Any]],
    weather_windows_result: dict[str, Any],
    water_balance_result: dict[str, Any],
    now: Optional[datetime] = None,
) -> list[dict[str, Any]]:
    """Evaluate APPROVED Robusta rules from Configuration without dosing/irrigation claims."""
    ref_now = now or utc_now()
    month_vn = to_vn_datetime(ref_now).month

    forecast_metrics = _extract_forecast_metrics(forecast_record)
    rain_now = _extract_current_rain(current_record)
    has_dry_window = len(weather_windows_result.get("windows") or []) > 0
    wb7 = ((water_balance_result.get("windows") or {}).get("7") or {})
    water_diff_7d = wb7.get("differenceMm") if wb7.get("status") == "VALID" else None

    matched: list[dict[str, Any]] = []
    sorted_rules = sorted(approved_rules, key=lambda r: (r.get("priority", 100), r.get("ruleId", "")))

    for rule in sorted_rules:
        if rule.get("reviewStatus") != "APPROVED":
            continue
        if _rule_matches(
            rule,
            month_vn=month_vn,
            rain_expected=forecast_metrics["rainExpected24h"],
            rain_now=rain_now,
            total_rain_24h=forecast_metrics["totalRain24hMm"],
            max_rain_prob_24h=forecast_metrics["maxRainProb24h"],
            has_dry_window=has_dry_window,
            water_diff_7d=water_diff_7d,
        ):
            matched.append(
                {
                    "ruleId": rule["ruleId"],
                    "version": int(rule.get("version", 1)),
                    "seasonContext": rule.get("seasonContext"),
                    "sensitiveToRain": bool(rule.get("sensitiveToRain", False)),
                    "message": rule["message"],
                    "sourceReference": rule.get("sourceReference"),
                    "thresholdType": rule.get("thresholdType", "MVP_TECHNICAL_RULE"),
                    "reviewStatus": rule["reviewStatus"],
                }
            )

    return matched
