"""Structured JSON logging helper for CloudWatch Logs."""

import json
import logging
from typing import Any, Optional

from .time_utils import utc_now_iso


def get_logger(name: str = "agripulse.analytics") -> logging.Logger:
    """Configure and return standard logger for Lambda JSON logs."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    return logger


def log_event(
    logger: logging.Logger,
    level: str,
    step: str,
    outcome: str,
    *,
    correlation_id: Optional[str] = None,
    region_id: Optional[str] = None,
    details: Optional[dict[str, Any]] = None,
) -> None:
    """Emit structured JSON log entry matching AgriPulse observability conventions."""
    payload: dict[str, Any] = {
        "timestamp": utc_now_iso(),
        "level": level.upper(),
        "service": "AnalysisEngine",
        "step": step,
        "outcome": outcome,
    }
    if correlation_id:
        payload["correlationId"] = correlation_id
    if region_id:
        payload["regionId"] = region_id
    if details:
        payload["details"] = details

    log_fn = getattr(logger, level.lower(), logger.info)
    log_fn(json.dumps(payload, ensure_ascii=False, default=str))
