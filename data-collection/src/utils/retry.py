
import time
import random
import logging
import requests

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

logger = logging.getLogger(__name__)

RETRY_STATUS_CODES = {429, 500, 502, 503, 504}


def get_retry_after(response):
    if response is None:
        return 0

    value = response.headers.get("Retry-After")

    if not value:
        return 0

    try:
        return max(0, int(value))
    except ValueError:
        try:
            target = parsedate_to_datetime(value)
            return max(
                0,
                (target - datetime.now(timezone.utc))
                .total_seconds()
            )
        except (ValueError, TypeError, OverflowError):
            return 0


def get_json(url, params=None, timeout=15, max_attempts=3):
    if max_attempts < 1:
        raise ValueError("max_attempts must be >= 1")

    for attempt in range(1, max_attempts + 1):
        retry_after = 0

        try:
            response = requests.get(
                url,
                params=params,
                timeout=timeout
            )

            response.raise_for_status()

        except requests.HTTPError as error:
            response = error.response

            if (
                response is None
                or response.status_code not in RETRY_STATUS_CODES
                or attempt == max_attempts
            ):
                raise

            retry_after = get_retry_after(response)

        except (
            requests.Timeout,
            requests.ConnectionError
        ):
            if attempt == max_attempts:
                raise

        else:
            return response.json()

        delay = max(
            2 ** (attempt - 1) + random.uniform(0, 0.5),
            retry_after
        )

        if delay > 10:
            raise RuntimeError("Retry delay exceeds limit")

        logger.warning(
            "API retry: attempt=%s delay=%.2fs",
            attempt,
            delay
        )

        time.sleep(delay)
