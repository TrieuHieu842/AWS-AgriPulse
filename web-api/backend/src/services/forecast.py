import logging
from datetime import datetime, timezone

from src.services.freshness import parse_iso8601


logger = logging.getLogger(__name__)


def select_upcoming_forecast(hours, now=None, limit=6):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")

    upcoming = []
    for hour in hours or []:
        valid_time = parse_iso8601(hour.get("validTime"))
        if valid_time is None:
            logger.warning(
                "Skipping forecast hour with invalid validTime: %s",
                hour.get("validTime"),
            )
            continue
        if valid_time > now:
            upcoming.append((valid_time, hour))

    upcoming.sort(key=lambda item: item[0])
    return [hour for _, hour in upcoming[:limit]]
