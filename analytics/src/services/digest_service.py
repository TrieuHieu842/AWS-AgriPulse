"""TV2.08: Daily 06:30 Asia/Ho_Chi_Minh Digest generator."""

from datetime import datetime, timedelta
from typing import Any, Optional

from ..config.thresholds import EVENT_TTL_HOURS
from ..utils.logging_utils import get_logger, log_event
from ..utils.time_utils import to_iso_utc, utc_now, vn_today_iso
from .dynamo_repo import AnalyticsRepository
from .outbox import OutboxService
from .pipeline import run_region_analysis

logger = get_logger(__name__)


def run_daily_digest(
    repo: AnalyticsRepository,
    outbox: OutboxService,
    *,
    now: Optional[datetime] = None,
    correlation_id: Optional[str] = None,
) -> dict[str, Any]:
    """Generate one idempotent DIGEST event per configured region for the VN day."""
    ref_now = now or utc_now()
    vn_date = vn_today_iso(ref_now)
    expires_iso = to_iso_utc(ref_now + timedelta(hours=EVENT_TTL_HOURS))

    summary = {"vnDate": vn_date, "regions": 0, "created": 0, "queued": 0, "skippedExisting": 0}

    for region_meta in repo.list_regions():
        rid = region_meta.get("weatherRegionId")
        if not rid:
            continue
        summary["regions"] += 1

        event_id = f"{rid}:DIGEST:{vn_date}"
        if repo.get_alert_item(rid, event_id) is not None:
            summary["skippedExisting"] += 1
            continue

        latest = repo.get_latest_insight(rid)
        if latest is None:
            run_region_analysis(
                repo,
                outbox,
                region_meta=region_meta,
                suppress_price_events=True,
                now=ref_now,
                correlation_id=correlation_id,
            )
            latest = repo.get_latest_insight(rid)

        if latest is None:
            continue

        digest_event = {
            "eventId": event_id,
            "type": "DIGEST",
            "isFixture": bool(latest.get("isFixture", False)),
            "expiresAt": expires_iso,
            "supersedesEventId": None,
            "payload": {
                "vnDate": vn_date,
                "regionName": latest.get("regionName") or region_meta.get("name"),
                "status": latest.get("status"),
                "price": {
                    "latestPrice": (latest.get("price") or {}).get("latestPrice"),
                    "latestDate": (latest.get("price") or {}).get("latestDate"),
                    "deltaVndPerKg": (latest.get("price") or {}).get("deltaVndPerKg"),
                    "sma7": (latest.get("price") or {}).get("sma7"),
                },
                "weatherWindows": ((latest.get("weatherWindows") or {}).get("windows") or [])[:3],
                "waterBalance7d": ((latest.get("waterBalance") or {}).get("windows") or {}).get("7"),
                "advice": latest.get("advice") or [],
            },
        }

        created = repo.save_outbox_only(
            region_id=rid,
            outbox_event=digest_event,
            insight_version=int(latest.get("version", 1)),
            now=ref_now,
        )
        if created["outcome"] == "CREATED" and created["outboxItem"] is not None:
            summary["created"] += 1
            status = outbox.dispatch_event(
                created["outboxItem"],
                now=ref_now,
                correlation_id=correlation_id,
            )
            if status == "QUEUED":
                summary["queued"] += 1

    log_event(
        logger,
        "INFO",
        "daily_digest",
        "DONE",
        correlation_id=correlation_id,
        details=summary,
    )
    return summary
