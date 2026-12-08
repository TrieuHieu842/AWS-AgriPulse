from datetime import datetime, timezone


def parse_iso8601(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def apply_freshness(data, now=None):
    now = now or datetime.now(timezone.utc)
    result = dict(data)

    generated_at = parse_iso8601(result.get("generatedAt"))
    expires_at = parse_iso8601(result.get("expiresAt"))
    weather = dict(result.get("weather") or {})
    status = result.get("status")

    if expires_at and now >= expires_at:
        status = "UNAVAILABLE"
    elif generated_at:
        age_minutes = (now - generated_at).total_seconds() / 60
        if age_minutes > 120:
            status = "UNAVAILABLE"
        elif age_minutes > 60:
            status = "STALE"

    weather_generated_at = parse_iso8601(
        weather.get("generatedAt") or weather.get("validTime")
    )
    if weather_generated_at:
        age_hours = (now - weather_generated_at).total_seconds() / 3600
        if age_hours > 6:
            status = "UNAVAILABLE"
        elif age_hours > 4:
            weather["status"] = "STALE"
        else:
            weather["status"] = weather.get("status") or "FRESH"

    weather_missing = (
        weather.get("temperatureC") is None
        or weather.get("precipitationMm") is None
    )
    if weather_missing and status not in ("STALE", "UNAVAILABLE"):
        status = "UNAVAILABLE"

    if status not in ("FRESH", "STALE", "UNAVAILABLE", "CONFLICT", "UNKNOWN"):
        status = "UNKNOWN"

    result["status"] = status
    result["weather"] = weather or None
    return result
