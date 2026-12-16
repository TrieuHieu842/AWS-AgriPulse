"""TV2.07/08: 15-minute two-step Tick job (freshness check + outbox recovery)."""

from datetime import datetime
from typing import Any, Optional

from ..engines.reliability import _classify_stream_freshness
from ..config.thresholds import (
    CURRENT_STALE_MINUTES,
    CURRENT_UNAVAILABLE_MINUTES,
    FORECAST_STALE_MINUTES,
    FORECAST_UNAVAILABLE_MINUTES,
)
from ..utils.logging_utils import get_logger, log_event
from ..utils.time_utils import utc_now
from .dynamo_repo import AnalyticsRepository
from .outbox import OutboxService
from .pipeline import run_region_analysis

logger = get_logger(__name__)


def _compute_expected_freshness_status(
    repo: AnalyticsRepository,
    weather_region_id: str,
    now: datetime,
) -> str:
    current_rec = repo.get_source_item(f"WEATHER#{weather_region_id}#CURRENT", "LATEST")
    current_health = repo.get_source_item(f"WEATHER#{weather_region_id}#CURRENT", "HEALTH")
    forecast_rec = repo.get_source_item(f"WEATHER#{weather_region_id}#FORECAST", "LATEST")
    forecast_health = repo.get_source_item(f"WEATHER#{weather_region_id}#FORECAST", "HEALTH")

    c_info = _classify_stream_freshness(
        current_rec,
        current_health,
        now=now,
        stale_minutes=CURRENT_STALE_MINUTES,
        unavailable_minutes=CURRENT_UNAVAILABLE_MINUTES,
    )
    f_info = _classify_stream_freshness(
        forecast_rec,
        forecast_health,
        now=now,
        stale_minutes=FORECAST_STALE_MINUTES,
        unavailable_minutes=FORECAST_UNAVAILABLE_MINUTES,
    )
    statuses = {c_info["status"], f_info["status"]}
    if "UNAVAILABLE" in statuses:
        return "UNAVAILABLE"
    if "STALE" in statuses:
        return "STALE"
    return "FRESH"


def run_tick(
    repo: AnalyticsRepository,
    outbox: OutboxService,
    *,
    now: Optional[datetime] = None,
    correlation_id: Optional[str] = None,
    force_freshness_error: bool = False,
) -> dict[str, Any]:
    """Execute 2 fault-isolated steps every 15 minutes:
    1) Check HEALTH/freshness and recompute ONLY regions whose freshness status changed.
    2) Recover due PENDING outbox items via OutboxIndex (always runs even if Step 1 fails).
    """
    ref_now = now or utc_now()
    step1_result: dict[str, Any] = {"checked": 0, "recomputed": 0, "errors": []}
    step2_result: dict[str, Any] = {"checked": 0, "queued": 0, "expired": 0, "failed": 0, "retried": 0, "error": None}

    # Step 1: Freshness check (isolated)
    try:
        if force_freshness_error:
            raise RuntimeError("Simulated Step 1 freshness failure (T17)")

        for region_meta in repo.list_regions():
            rid = region_meta.get("weatherRegionId")
            if not rid:
                continue
            step1_result["checked"] += 1
            try:
                prev = repo.get_latest_insight(rid)
                prev_status = prev.get("status") if prev else None
                expected_status = _compute_expected_freshness_status(repo, rid, ref_now)

                # Recompute only if insight missing or status transitioned (FRESH<->STALE<->UNAVAILABLE)
                if prev is None or (prev_status != "CONFLICT" and expected_status != prev_status):
                    run_region_analysis(
                        repo,
                        outbox,
                        region_meta=region_meta,
                        suppress_price_events=True,
                        now=ref_now,
                        correlation_id=correlation_id,
                    )
                    step1_result["recomputed"] += 1
            except Exception as exc:
                step1_result["errors"].append({"regionId": rid, "error": str(exc)})
    except Exception as exc:
        step1_result["errors"].append({"step": "freshness_check", "error": str(exc)})
        log_event(
            logger,
            "ERROR",
            "tick_step1_freshness",
            "FAILED",
            correlation_id=correlation_id,
            details={"error": str(exc)},
        )

    # Step 2: Outbox recovery (always executes even if Step 1 failed)
    try:
        rec = outbox.recover_pending(now=ref_now, correlation_id=correlation_id)
        step2_result.update(rec)
    except Exception as exc:
        step2_result["error"] = str(exc)
        log_event(
            logger,
            "ERROR",
            "tick_step2_outbox_recovery",
            "FAILED",
            correlation_id=correlation_id,
            details={"error": str(exc)},
        )

    log_event(
        logger,
        "INFO",
        "tick_complete",
        "DONE",
        correlation_id=correlation_id,
        details={"step1": step1_result, "step2": step2_result},
    )

    return {"step1Freshness": step1_result, "step2Recovery": step2_result}
