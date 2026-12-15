"""End-to-end regional analysis pipeline orchestrator for TV2."""

from datetime import datetime, timedelta
from typing import Any, Optional

from ..config.thresholds import (
    CORRECTION_TTL_HOURS,
    DEFAULT_PRICE_SERIES_ID,
    EVENT_TTL_HOURS,
)
from ..engines.price_analytics import analyze_prices
from ..engines.reliability import apply_reliability_gate
from ..engines.rule_engine import evaluate_rules
from ..engines.verification import evaluate_verification
from ..engines.water_balance import compute_water_balance
from ..engines.weather_window import find_weather_windows
from ..utils.logging_utils import get_logger, log_event
from ..utils.time_utils import to_iso_utc, utc_now, vn_today_iso
from .dynamo_repo import AnalyticsRepository
from .outbox import OutboxService

logger = get_logger(__name__)


def run_region_analysis(
    repo: AnalyticsRepository,
    outbox: Optional[OutboxService],
    *,
    region_meta: dict[str, Any],
    trigger_price_date: Optional[str] = None,
    suppress_price_events: bool = False,
    now: Optional[datetime] = None,
    correlation_id: Optional[str] = None,
) -> dict[str, Any]:
    """Recompute complete RegionalInsights for one weather region and dispatch events."""
    ref_now = now or utc_now()
    weather_region_id = region_meta["weatherRegionId"]
    market_region_id = region_meta["marketRegionId"]
    series_id = region_meta.get("seriesId") or DEFAULT_PRICE_SERIES_ID
    model_name = region_meta.get("forecastModel") or "gfs_seamless"

    # 1. Read authoritative source & config records
    current_rec = repo.get_source_item(f"WEATHER#{weather_region_id}#CURRENT", "LATEST")
    current_health = repo.get_source_item(f"WEATHER#{weather_region_id}#CURRENT", "HEALTH")
    forecast_rec = repo.get_source_item(f"WEATHER#{weather_region_id}#FORECAST", "LATEST")
    forecast_health = repo.get_source_item(f"WEATHER#{weather_region_id}#FORECAST", "HEALTH")
    secondary_rec = repo.get_source_item(
        f"WEATHER#{weather_region_id}#CURRENT_SECONDARY", "LATEST"
    )

    price_records = repo.query_price_history(market_region_id, series_id=series_id)
    reanalysis_records = repo.query_reanalysis(weather_region_id)
    verification_records = repo.query_verification_pairs(weather_region_id, model=model_name)

    approved_rules = repo.list_approved_rules()
    previous_insight = repo.get_latest_insight(weather_region_id)

    # 2. Run domain engines
    price_result = analyze_prices(
        price_records,
        market_region_id=market_region_id,
        series_id=series_id,
        trigger_market_date=trigger_price_date,
        suppress_events=suppress_price_events,
    )
    weather_windows = find_weather_windows(forecast_rec)
    water_balance = compute_water_balance(reanalysis_records, now=ref_now)
    verification = evaluate_verification(verification_records)

    raw_advice = evaluate_rules(
        approved_rules,
        current_record=current_rec,
        forecast_record=forecast_rec,
        weather_windows_result=weather_windows,
        water_balance_result=water_balance,
        now=ref_now,
    )

    reliability = apply_reliability_gate(
        current_record=current_rec,
        current_health=current_health,
        forecast_record=forecast_rec,
        forecast_health=forecast_health,
        secondary_current=secondary_rec,
        raw_advice=raw_advice,
        weather_windows=weather_windows,
        previous_insight=previous_insight,
        now=ref_now,
    )

    is_fixture = any(
        bool((rec or {}).get("isFixture"))
        for rec in (current_rec, forecast_rec, *(price_records[:1]), *(reanalysis_records[:1]))
    )

    insight_payload = {
        "weatherRegionId": weather_region_id,
        "marketRegionId": market_region_id,
        "regionName": region_meta.get("name"),
        "isFixture": is_fixture,
        "status": reliability["status"],
        "modelFreshness": reliability["modelFreshness"],
        "freshnessDetail": {
            "current": reliability["current"],
            "forecast": reliability["forecast"],
            "conflict": reliability["conflict"],
            "suppressedRuleIds": reliability["suppressedRuleIds"],
        },
        "price": {k: v for k, v in price_result.items() if k != "priceChangeCandidate"},
        "weather": {
            "current": (current_rec or {}).get("weather"),
            "currentValidTime": (current_rec or {}).get("validTime"),
            "currentSource": (current_rec or {}).get("source"),
            "forecastModel": (forecast_rec or {}).get("model"),
            "forecastValidFrom": (forecast_rec or {}).get("validFrom"),
            "forecastValidTo": (forecast_rec or {}).get("validTo"),
            "forecastHourly": ((forecast_rec or {}).get("hourly") or [])[:48],
        },
        "weatherWindows": reliability["weatherWindows"],
        "waterBalance": water_balance,
        "verification": verification,
        "advice": reliability["advice"],
    }

    # 3. Decide outbox event (CORRECTION > PRICE_CHANGE; never emit duplicate)
    outbox_event = None
    vn_date_str = vn_today_iso(ref_now)
    next_version = (int(previous_insight.get("version", 0)) if previous_insight else 0) + 1

    if reliability["correctionNeeded"] and not suppress_price_events:
        digest_id = f"{weather_region_id}:DIGEST:{vn_date_str}"
        existing_digest = repo.get_alert_item(weather_region_id, digest_id)
        if existing_digest is not None:
            outbox_event = {
                "eventId": f"{weather_region_id}:CORRECTION:{next_version}",
                "type": "CORRECTION",
                "isFixture": is_fixture,
                "expiresAt": to_iso_utc(ref_now + timedelta(hours=CORRECTION_TTL_HOURS)),
                "supersedesEventId": digest_id,
                "payload": {
                    "reason": reliability["correctionReason"],
                    "status": reliability["status"],
                    "advice": reliability["advice"],
                    "message": (
                        reliability["advice"][0]["message"]
                        if reliability["advice"]
                        else "Cập nhật thay đổi điều kiện thời tiết và khuyến nghị khu vực."
                    ),
                },
            }

    if outbox_event is None and price_result.get("priceChangeCandidate") is not None:
        pc = price_result["priceChangeCandidate"]
        outbox_event = {
            "eventId": f"{weather_region_id}:PRICE_CHANGE:{pc['seriesId']}:{pc['currentDate']}",
            "type": "PRICE_CHANGE",
            "isFixture": is_fixture,
            "expiresAt": to_iso_utc(ref_now + timedelta(hours=EVENT_TTL_HOURS)),
            "supersedesEventId": None,
            "payload": pc,
        }

    # Skip creating duplicate outbox if eventId already exists
    if outbox_event is not None:
        if repo.get_alert_item(weather_region_id, outbox_event["eventId"]) is not None:
            outbox_event = None

    save_result = repo.save_insight_and_outbox(
        region_id=weather_region_id,
        insight_payload=insight_payload,
        previous_insight=previous_insight,
        outbox_event=outbox_event,
        now=ref_now,
    )

    dispatch_status = None
    if save_result.get("outboxItem") is not None and outbox is not None:
        dispatch_status = outbox.dispatch_event(
            save_result["outboxItem"],
            now=ref_now,
            correlation_id=correlation_id,
        )

    log_event(
        logger,
        "INFO",
        "region_analysis",
        save_result["outcome"],
        correlation_id=correlation_id,
        region_id=weather_region_id,
        details={
            "version": save_result["version"],
            "status": reliability["status"],
            "eventType": outbox_event["type"] if outbox_event else None,
            "dispatchStatus": dispatch_status,
        },
    )

    return {
        "regionId": weather_region_id,
        "outcome": save_result["outcome"],
        "version": save_result["version"],
        "status": reliability["status"],
        "eventType": outbox_event["type"] if outbox_event else None,
        "dispatchStatus": dispatch_status,
    }
