"""UTC and Asia/Ho_Chi_Minh time helpers (fixed UTC+7 avoids tzdata dependency)."""

from datetime import date, datetime, timedelta, timezone
from typing import Optional

VN_TZ = timezone(timedelta(hours=7), name="Asia/Ho_Chi_Minh")


def utc_now() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def to_iso_utc(dt: datetime) -> str:
    """Format datetime as UTC ISO 8601 string ending in Z."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO 8601 format."""
    return to_iso_utc(utc_now())


def parse_iso_utc(value: Optional[str]) -> Optional[datetime]:
    """Parse ISO 8601 timestamp string into timezone-aware UTC datetime."""
    if not value or not isinstance(value, str):
        return None
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        raise ValueError(f"Timestamp missing timezone offset: {value}")
    return dt.astimezone(timezone.utc)


def to_vn_datetime(dt: datetime) -> datetime:
    """Convert timezone-aware datetime to Asia/Ho_Chi_Minh (UTC+7)."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(VN_TZ)


def to_vn_date(dt: datetime) -> date:
    """Return calendar date in Asia/Ho_Chi_Minh (UTC+7)."""
    return to_vn_datetime(dt).date()


def vn_today(now: Optional[datetime] = None) -> date:
    """Return current calendar date in Asia/Ho_Chi_Minh."""
    return to_vn_date(now or utc_now())


def vn_today_iso(now: Optional[datetime] = None) -> str:
    """Return current Vietnam calendar date as YYYY-MM-DD."""
    return vn_today(now).isoformat()


def age_minutes(reference_ts: Optional[str], now: datetime) -> Optional[float]:
    """Compute non-negative age in minutes from ISO timestamp to now."""
    parsed = parse_iso_utc(reference_ts)
    if parsed is None:
        return None
    delta = (now - parsed).total_seconds() / 60.0
    return max(0.0, delta)
