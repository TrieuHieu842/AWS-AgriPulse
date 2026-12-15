"""Decimal/JSON conversion and deterministic hashing helpers for DynamoDB."""

import hashlib
import json
import math
from decimal import Decimal
from typing import Any


def to_dynamodb(value: Any) -> Any:
    """Recursively convert floats to Decimal for boto3 DynamoDB writes."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"Non-finite float not allowed in DynamoDB: {value}")
        return Decimal(str(value))
    if isinstance(value, list):
        return [to_dynamodb(item) for item in value]
    if isinstance(value, dict):
        return {str(k): to_dynamodb(v) for k, v in value.items()}
    return value


def from_dynamodb(value: Any) -> Any:
    """Recursively convert DynamoDB Decimal values back to Python int/float."""
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    if isinstance(value, list):
        return [from_dynamodb(item) for item in value]
    if isinstance(value, dict):
        return {k: from_dynamodb(v) for k, v in value.items()}
    return value


def _json_default(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return from_dynamodb(obj)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def canonical_json(data: Any) -> str:
    """Serialize data deterministically for hashing and SQS payloads."""
    return json.dumps(
        from_dynamodb(data),
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=_json_default,
    )


def canonical_hash(data: Any) -> str:
    """Compute SHA-256 hex digest of normalized business payload."""
    return hashlib.sha256(canonical_json(data).encode("utf-8")).hexdigest()
