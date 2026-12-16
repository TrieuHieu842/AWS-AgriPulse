"""TV2.08: Outbox SQS dispatcher and GSI OutboxIndex recovery (no lease tokens)."""

import json
from datetime import datetime, timedelta
from typing import Any, Optional

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from ..config.thresholds import OUTBOX_BASE_BACKOFF_SECONDS, OUTBOX_MAX_RETRIES
from ..utils.decimal_json import from_dynamodb
from ..utils.logging_utils import get_logger, log_event
from ..utils.time_utils import parse_iso_utc, to_iso_utc, utc_now

logger = get_logger(__name__)


def build_sqs_message(outbox_item: dict[str, Any]) -> dict[str, Any]:
    """Build contract v1 SQS message body matching Guide v2 Section 4."""
    return {
        "schemaVersion": int(outbox_item.get("schemaVersion", 1)),
        "isFixture": bool(outbox_item.get("isFixture", False)),
        "eventId": outbox_item["eventId"],
        "regionId": outbox_item["regionId"],
        "type": outbox_item["type"],
        "insightVersion": int(outbox_item["insightVersion"]),
        "expiresAt": outbox_item["expiresAt"],
        "supersedesEventId": outbox_item.get("supersedesEventId"),
        "payload": from_dynamodb(outbox_item["payload"]),
    }


class OutboxService:
    """Handles SQS dispatch, conditional PENDING->QUEUED transitions, and tick recovery."""

    def __init__(
        self,
        *,
        insights_table_name: str,
        queue_url: str,
        region_name: str = "ap-southeast-1",
    ) -> None:
        self.queue_url = queue_url
        self.insights_table = boto3.resource("dynamodb", region_name=region_name).Table(
            insights_table_name
        )
        self.sqs = boto3.client("sqs", region_name=region_name)

    def _mark_queued(self, pk: str, sk: str, now_iso: str) -> str:
        try:
            self.insights_table.update_item(
                Key={"PK": pk, "SK": sk},
                UpdateExpression="SET outboxStatus = :queued, queuedAt = :now REMOVE outboxPk, outboxSk",
                ConditionExpression="outboxStatus = :pending",
                ExpressionAttributeValues={":queued": "QUEUED", ":pending": "PENDING", ":now": now_iso},
            )
            return "QUEUED"
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return "ALREADY_TRANSITIONED"
            raise

    def _mark_terminal(self, pk: str, sk: str, status: str, now_iso: str, reason: str) -> str:
        try:
            self.insights_table.update_item(
                Key={"PK": pk, "SK": sk},
                UpdateExpression=(
                    "SET outboxStatus = :st, terminatedAt = :now, lastError = :err "
                    "REMOVE outboxPk, outboxSk"
                ),
                ConditionExpression="outboxStatus = :pending",
                ExpressionAttributeValues={
                    ":st": status,
                    ":pending": "PENDING",
                    ":now": now_iso,
                    ":err": reason[:400],
                },
            )
            return status
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return "ALREADY_TRANSITIONED"
            raise

    def _record_retry_backoff(
        self,
        pk: str,
        sk: str,
        event_id: str,
        attempt_count: int,
        now: datetime,
        error_msg: str,
    ) -> None:
        next_attempts = attempt_count + 1
        delay_seconds = OUTBOX_BASE_BACKOFF_SECONDS * (2 ** min(attempt_count, 4))
        next_iso = to_iso_utc(now + timedelta(seconds=delay_seconds))
        try:
            self.insights_table.update_item(
                Key={"PK": pk, "SK": sk},
                UpdateExpression=(
                    "SET attemptCount = :cnt, nextAttemptAt = :next_at, "
                    "outboxSk = :osk, lastError = :err"
                ),
                ConditionExpression="outboxStatus = :pending",
                ExpressionAttributeValues={
                    ":cnt": next_attempts,
                    ":next_at": next_iso,
                    ":osk": f"{next_iso}#{event_id}",
                    ":err": error_msg[:400],
                    ":pending": "PENDING",
                },
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise

    def dispatch_event(
        self,
        outbox_item: dict[str, Any],
        *,
        now: Optional[datetime] = None,
        correlation_id: Optional[str] = None,
    ) -> str:
        """Send outbox event to SQS and conditionally mark QUEUED; leaves PENDING on failure."""
        ref_now = now or utc_now()
        now_iso = to_iso_utc(ref_now)
        pk = outbox_item["PK"]
        sk = outbox_item["SK"]
        event_id = outbox_item["eventId"]

        expires_dt = parse_iso_utc(outbox_item.get("expiresAt"))
        if expires_dt is not None and ref_now >= expires_dt:
            return self._mark_terminal(pk, sk, "EXPIRED", now_iso, "Expired before SQS dispatch")

        body = build_sqs_message(outbox_item)
        try:
            self.sqs.send_message(
                QueueUrl=self.queue_url,
                MessageBody=json.dumps(body, ensure_ascii=False),
            )
            status = self._mark_queued(pk, sk, now_iso)
            log_event(
                logger,
                "INFO",
                "outbox_dispatch",
                status,
                correlation_id=correlation_id,
                region_id=outbox_item.get("regionId"),
                details={"eventId": event_id, "type": outbox_item.get("type")},
            )
            return status
        except Exception as exc:
            self._record_retry_backoff(
                pk,
                sk,
                event_id,
                int(outbox_item.get("attemptCount", 0)),
                ref_now,
                str(exc),
            )
            log_event(
                logger,
                "ERROR",
                "outbox_dispatch",
                "PENDING_RETRY_SCHEDULED",
                correlation_id=correlation_id,
                region_id=outbox_item.get("regionId"),
                details={"eventId": event_id, "error": str(exc)},
            )
            return "PENDING"

    def recover_pending(
        self,
        *,
        now: Optional[datetime] = None,
        limit: int = 25,
        correlation_id: Optional[str] = None,
    ) -> dict[str, int]:
        """Query OutboxIndex for due PENDING items, re-read main table, and dispatch/expire."""
        ref_now = now or utc_now()
        now_iso = to_iso_utc(ref_now)

        summary = {"checked": 0, "queued": 0, "expired": 0, "failed": 0, "retried": 0}

        resp = self.insights_table.query(
            IndexName="OutboxIndex",
            KeyConditionExpression=(
                Key("outboxPk").eq("PENDING") & Key("outboxSk").lte(f"{now_iso}~")
            ),
            Limit=limit,
        )

        for idx_item in resp.get("Items", []):
            summary["checked"] += 1
            pk = idx_item["PK"]
            sk = idx_item["SK"]

            # Re-read authoritative item from main table with ConsistentRead
            main_resp = self.insights_table.get_item(Key={"PK": pk, "SK": sk}, ConsistentRead=True)
            auth_item = from_dynamodb(main_resp.get("Item")) if main_resp.get("Item") else None
            if not auth_item or auth_item.get("outboxStatus") != "PENDING":
                continue

            expires_dt = parse_iso_utc(auth_item.get("expiresAt"))
            if expires_dt is not None and ref_now >= expires_dt:
                self._mark_terminal(pk, sk, "EXPIRED", now_iso, "TTL expired in Outbox recovery")
                summary["expired"] += 1
                continue

            attempts = int(auth_item.get("attemptCount", 0))
            if attempts >= OUTBOX_MAX_RETRIES:
                self._mark_terminal(
                    pk,
                    sk,
                    "FAILED",
                    now_iso,
                    f"Exceeded max outbox retries ({OUTBOX_MAX_RETRIES})",
                )
                summary["failed"] += 1
                log_event(
                    logger,
                    "ERROR",
                    "outbox_recovery",
                    "FAILED_MAX_RETRIES",
                    correlation_id=correlation_id,
                    region_id=auth_item.get("regionId"),
                    details={"eventId": auth_item.get("eventId"), "attemptCount": attempts},
                )
                continue

            res = self.dispatch_event(auth_item, now=ref_now, correlation_id=correlation_id)
            if res == "QUEUED":
                summary["queued"] += 1
            elif res == "EXPIRED":
                summary["expired"] += 1
            else:
                summary["retried"] += 1

        return summary
