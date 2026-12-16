"""Tests for TV2.06/07 Rule Engine, Reliability Gate, modelFreshness, CONFLICT, CORRECTION (T03-T08)."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.engines.reliability import apply_reliability_gate
from src.engines.rule_engine import evaluate_rules
from src.engines.weather_window import find_weather_windows

CONFIG_SEED = json.loads(
    (Path(__file__).resolve().parent.parent / "fixtures" / "config_seed.json").read_text(encoding="utf-8")
)
APPROVED_RULES = CONFIG_SEED["rules"]


def _fresh_forecast(now: datetime, rain_prob: int = 10, precip: float = 0.0):
    base = now.replace(minute=0, second=0, microsecond=0)
    return {
        "fetchedAt": (now - timedelta(minutes=10)).isoformat().replace("+00:00", "Z"),
        "modelRunAt": None,
        "hourly": [
            {
                "validTime": (base + timedelta(hours=h)).isoformat().replace("+00:00", "Z"),
                "rainProbabilityPct": rain_prob,
                "precipitationMm": precip,
            }
            for h in range(24)
        ],
    }


def test_stale_current_gates_rain_sensitive_advice_and_unknown_model_t03_t04_t08():
    # 01:00 UTC == 08:00 VN (daytime)
    now = datetime(2026, 12, 8, 1, 0, tzinfo=timezone.utc)
    stale_current = {
        "validTime": (now - timedelta(minutes=75)).isoformat().replace("+00:00", "Z"),
        "fetchedAt": (now - timedelta(minutes=75)).isoformat().replace("+00:00", "Z"),
        "modelRunAt": None,
        "weather": {"precipitationMm": 0.0, "weatherCode": 0},
    }
    forecast = _fresh_forecast(now, rain_prob=10, precip=0.0)
    windows = find_weather_windows(forecast)
    raw_advice = evaluate_rules(
        APPROVED_RULES,
        current_record=stale_current,
        forecast_record=forecast,
        weather_windows_result=windows,
        water_balance_result={"windows": {}},
        now=now,
    )
    assert any(r["ruleId"] == "RULE_DRY_WINDOW_CARE" for r in raw_advice)

    rel = apply_reliability_gate(
        current_record=stale_current,
        current_health=None,
        forecast_record=forecast,
        forecast_health=None,
        secondary_current=None,
        raw_advice=raw_advice,
        weather_windows=windows,
        previous_insight=None,
        now=now,
    )
    assert rel["status"] == "STALE"
    assert rel["modelFreshness"] == "UNKNOWN"  # T04: never substitute fetchedAt
    assert "RULE_DRY_WINDOW_CARE" in rel["suppressedRuleIds"]
    assert rel["weatherWindows"]["status"] == "RESTRICTED"
    assert rel["weatherWindows"]["windows"] == []


def test_conflict_primary_sunny_secondary_rain_triggers_precaution_t05():
    now = datetime(2026, 12, 8, 1, 0, tzinfo=timezone.utc)
    primary_current = {
        "validTime": (now - timedelta(minutes=10)).isoformat().replace("+00:00", "Z"),
        "fetchedAt": (now - timedelta(minutes=10)).isoformat().replace("+00:00", "Z"),
        "modelRunAt": None,
        "weather": {"precipitationMm": 0.0, "weatherCode": 0},
    }
    secondary_current = {
        "source": "weatherapi",
        "weather": {"precipitationMm": 3.5},
    }
    forecast = _fresh_forecast(now, rain_prob=10, precip=0.0)
    windows = find_weather_windows(forecast)
    raw_advice = evaluate_rules(
        APPROVED_RULES,
        current_record=primary_current,
        forecast_record=forecast,
        weather_windows_result=windows,
        water_balance_result={"windows": {}},
        now=now,
    )
    rel = apply_reliability_gate(
        current_record=primary_current,
        current_health=None,
        forecast_record=forecast,
        forecast_health=None,
        secondary_current=secondary_current,
        raw_advice=raw_advice,
        weather_windows=windows,
        previous_insight=None,
        now=now,
    )
    assert rel["status"] == "CONFLICT"
    assert rel["advice"][0]["ruleId"] == "SAFETY_CONFLICT_PRECAUTION"
    assert rel["weatherWindows"]["windows"] == []


def test_sunny_to_rain_change_triggers_correction_t07():
    now = datetime(2026, 12, 8, 1, 0, tzinfo=timezone.utc)
    rain_current = {
        "validTime": (now - timedelta(minutes=10)).isoformat().replace("+00:00", "Z"),
        "fetchedAt": (now - timedelta(minutes=10)).isoformat().replace("+00:00", "Z"),
        "modelRunAt": None,
        "weather": {"precipitationMm": 4.2, "weatherCode": 61},
    }
    rain_forecast = _fresh_forecast(now, rain_prob=80, precip=2.5)
    windows = find_weather_windows(rain_forecast)
    raw_advice = evaluate_rules(
        APPROVED_RULES,
        current_record=rain_current,
        forecast_record=rain_forecast,
        weather_windows_result=windows,
        water_balance_result={"windows": {}},
        now=now,
    )
    prev_insight = {
        "status": "FRESH",
        "weatherWindows": {"windows": [{"durationHours": 4}]},
        "advice": [{"ruleId": "RULE_DRY_WINDOW_CARE"}],
    }
    rel = apply_reliability_gate(
        current_record=rain_current,
        current_health=None,
        forecast_record=rain_forecast,
        forecast_health=None,
        secondary_current=None,
        raw_advice=raw_advice,
        weather_windows=windows,
        previous_insight=prev_insight,
        now=now,
    )
    assert rel["correctionNeeded"] is True
    assert rel["correctionReason"] in {"RAIN_UPDATE", "WINDOW_REVOKED"}
