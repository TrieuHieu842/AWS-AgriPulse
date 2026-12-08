
import json
from decimal import Decimal


def decimal_serializer(value):
    if isinstance(value, Decimal):
        return float(value)

    raise TypeError(f"Unsupported type: {type(value)}")


def response(status_code, body):
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Cache-Control": "no-store",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Content-Type",
            "Access-Control-Allow-Methods": "GET,OPTIONS"
        },
        "body": json.dumps(
            body,
            ensure_ascii=False,
            default=decimal_serializer
        )
    }
