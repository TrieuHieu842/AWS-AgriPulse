"""DynamoDB repository for reading SourceData/Configuration and writing RegionalInsights + Outbox."""

from datetime import timedelta
from typing import Any, Optional

import boto3
from boto3.dynamodb.conditions import Key
from boto3.dynamodb.types import TypeSerializer
from botocore.exceptions import ClientError

from ..config.thresholds import (
    DEFAULT_PRICE_SERIES_ID,
    EVENT_TTL_HOURS,
    INSIGHT_RETENTION_DAYS,
    SCHEMA_VERSION,
    VERIFICATION_LEADS,
)
from ..utils.decimal_json import canonical_hash, from_dynamodb, to_dynamodb
from ..utils.time_utils import to_iso_utc, utc_now


class VersionConflictError(RuntimeError):
    """Raised when conditional insight write detects a concurrent newer version."""


class AnalyticsRepository:
    """Encapsulates all DynamoDB access for TV2 AnalysisEngine."""

    def __init__(
        self,
        *,
        source_table_name: str,
        config_table_name: str,
        insights_table_name: str,
        region_name: str = "ap-southeast-1",
    ) -> None:
        self.source_table_name = source_table_name
        self.config_table_name = config_table_name
        self.insights_table_name = insights_table_name

        self.resource = boto3.resource("dynamodb", region_name=region_name)
        self.client = boto3.client("dynamodb", region_name=region_name)
        self.serializer = TypeSerializer()

        self.source_table = self.resource.Table(source_table_name)
        self.config_table = self.resource.Table(config_table_name)
        self.insights_table = self.resource.Table(insights_table_name)

    def _serialize_item(self, item: dict[str, Any]) -> dict[str, Any]:
        dynamo_ready = to_dynamodb(item)
        return {k: self.serializer.serialize(v) for k, v in dynamo_ready.items()}

    # ------------------------------------------------------------------
    # Reads from Configuration
    # ------------------------------------------------------------------

    def list_regions(self) -> list[dict[str, Any]]:
        resp = self.config_table.query(
            KeyConditionExpression=Key("PK").eq("REGIONS") & Key("SK").begins_with("REGION#"),
            ConsistentRead=True,
        )
        items = [from_dynamodb(i) for i in resp.get("Items", [])]
        if items:
            return items

        # Also support single-item REGION#<id> / META layout from Proposal v4 Section 6.3
        scan_resp = self.config_table.scan(
            FilterExpression="begins_with(PK, :prefix) AND SK = :sk",
            ExpressionAttributeValues={":prefix": "REGION#", ":sk": "META"},
            ConsistentRead=True,
        )
        return [from_dynamodb(i) for i in scan_resp.get("Items", [])]

    def get_region_meta(self, region_id: str) -> Optional[dict[str, Any]]:
        resp = self.config_table.get_item(
            Key={"PK": f"REGION#{region_id}", "SK": "META"},
            ConsistentRead=True,
        )
        item = resp.get("Item")
        if item:
            return from_dynamodb(item)
        resp_alt = self.config_table.get_item(
            Key={"PK": "REGIONS", "SK": f"REGION#{region_id}"},
            ConsistentRead=True,
        )
        alt_item = resp_alt.get("Item")
        return from_dynamodb(alt_item) if alt_item else None

    def list_approved_rules(self) -> list[dict[str, Any]]:
        resp = self.config_table.scan(
            FilterExpression="begins_with(PK, :prefix) AND reviewStatus = :approved",
            ExpressionAttributeValues={":prefix": "RULE#", ":approved": "APPROVED"},
            ConsistentRead=True,
        )
        items = [from_dynamodb(i) for i in resp.get("Items", [])]
        # Keep highest version per ruleId
        latest_by_id: dict[str, dict[str, Any]] = {}
        for item in items:
            rid = item.get("ruleId")
            if not rid:
                continue
            prev = latest_by_id.get(rid)
            if prev is None or int(item.get("version", 1)) > int(prev.get("version", 1)):
                latest_by_id[rid] = item
        return list(latest_by_id.values())

    # ------------------------------------------------------------------
    # Reads from SourceData
    # ------------------------------------------------------------------

    def get_source_item(self, pk: str, sk: str) -> Optional[dict[str, Any]]:
        resp = self.source_table.get_item(
            Key={"PK": pk, "SK": sk},
            ConsistentRead=True,
        )
        item = resp.get("Item")
        return from_dynamodb(item) if item else None

    def query_price_history(
        self,
        market_region_id: str,
        series_id: str = DEFAULT_PRICE_SERIES_ID,
        limit: int = 35,
    ) -> list[dict[str, Any]]:
        resp = self.source_table.query(
            KeyConditionExpression=(
                Key("PK").eq(f"PRICE#{market_region_id}#{series_id}")
                & Key("SK").begins_with("DATE#")
            ),
            ScanIndexForward=False,
            Limit=limit,
            ConsistentRead=True,
        )
        return [from_dynamodb(i) for i in resp.get("Items", [])]

    def query_reanalysis(self, weather_region_id: str, limit: int = 30) -> list[dict[str, Any]]:
        resp = self.source_table.query(
            KeyConditionExpression=(
                Key("PK").eq(f"WEATHER#{weather_region_id}#REANALYSIS")
                & Key("SK").begins_with("DATE#")
            ),
            ScanIndexForward=False,
            Limit=limit,
            ConsistentRead=True,
        )
        return [from_dynamodb(i) for i in resp.get("Items", [])]

    def query_verification_pairs(
        self,
        weather_region_id: str,
        model: str = "gfs_seamless",
        leads: tuple[int, ...] = VERIFICATION_LEADS,
        limit_per_lead: int = 90,
    ) -> list[dict[str, Any]]:
        all_items: list[dict[str, Any]] = []
        for lead in leads:
            resp = self.source_table.query(
                KeyConditionExpression=(
                    Key("PK").eq(f"VERIFY#{weather_region_id}#{model}#{lead}")
                    & Key("SK").begins_with("DATE#")
                ),
                ScanIndexForward=False,
                Limit=limit_per_lead,
                ConsistentRead=True,
            )
            all_items.extend(from_dynamodb(i) for i in resp.get("Items", []))
        return all_items

    # ------------------------------------------------------------------
    # Reads & Writes on RegionalInsights + Outbox
    # ------------------------------------------------------------------

    def get_latest_insight(self, region_id: str) -> Optional[dict[str, Any]]:
        resp = self.insights_table.get_item(
            Key={"PK": f"REGION#{region_id}", "SK": "BRIEFING#LATEST"},
            ConsistentRead=True,
        )
        item = resp.get("Item")
        return from_dynamodb(item) if item else None

    def get_alert_item(self, region_id: str, event_id: str) -> Optional[dict[str, Any]]:
        resp = self.insights_table.get_item(
            Key={"PK": f"REGION#{region_id}", "SK": f"ALERT#{event_id}"},
            ConsistentRead=True,
        )
        item = resp.get("Item")
        return from_dynamodb(item) if item else None

    def save_insight_and_outbox(
        self,
        *,
        region_id: str,
        insight_payload: dict[str, Any],
        previous_insight: Optional[dict[str, Any]],
        outbox_event: Optional[dict[str, Any]] = None,
        now=None,
    ) -> dict[str, Any]:
        """Atomically persist BRIEFING#LATEST, BRIEFING#<ver>, and optional ALERT# PENDING.

        Skips version bump when material businessHash is unchanged and no new outbox event
        needs creation (T13). Enforces monotonic version via ConditionExpression (T09).
        """
        ref_now = now or utc_now()
        now_iso = to_iso_utc(ref_now)
        ttl_epoch = int((ref_now + timedelta(days=INSIGHT_RETENTION_DAYS)).timestamp())

        business_hash = canonical_hash(
            {
                "status": insight_payload.get("status"),
                "modelFreshness": insight_payload.get("modelFreshness"),
                "price": insight_payload.get("price"),
                "weather": insight_payload.get("weather"),
                "weatherWindows": insight_payload.get("weatherWindows"),
                "waterBalance": insight_payload.get("waterBalance"),
                "verification": insight_payload.get("verification"),
                "advice": insight_payload.get("advice"),
            }
        )

        prev_version = int(previous_insight.get("version", 0)) if previous_insight else 0
        prev_hash = previous_insight.get("businessHash") if previous_insight else None

        if prev_hash == business_hash and outbox_event is None:
            return {
                "outcome": "UNCHANGED",
                "version": prev_version,
                "outboxItem": None,
            }

        next_version = prev_version + 1
        expires_iso = to_iso_utc(ref_now + timedelta(hours=EVENT_TTL_HOURS))

        latest_item = {
            **insight_payload,
            "PK": f"REGION#{region_id}",
            "SK": "BRIEFING#LATEST",
            "schemaVersion": SCHEMA_VERSION,
            "regionId": region_id,
            "version": next_version,
            "businessHash": business_hash,
            "generatedAt": now_iso,
            "expiresAt": expires_iso,
        }
        history_item = {
            **latest_item,
            "SK": f"BRIEFING#{next_version:06d}",
            "ttlEpoch": ttl_epoch,
        }

        if previous_insight is None:
            latest_put: dict[str, Any] = {
                "TableName": self.insights_table_name,
                "Item": self._serialize_item(latest_item),
                "ConditionExpression": "attribute_not_exists(PK)",
            }
        else:
            latest_put = {
                "TableName": self.insights_table_name,
                "Item": self._serialize_item(latest_item),
                "ConditionExpression": "#v = :expected_v",
                "ExpressionAttributeNames": {"#v": "version"},
                "ExpressionAttributeValues": {":expected_v": {"N": str(prev_version)}},
            }

        transact_items: list[dict[str, Any]] = [
            {"Put": latest_put},
            {
                "Put": {
                    "TableName": self.insights_table_name,
                    "Item": self._serialize_item(history_item),
                    "ConditionExpression": "attribute_not_exists(PK)",
                }
            },
        ]

        created_outbox: Optional[dict[str, Any]] = None
        if outbox_event is not None:
            event_id = outbox_event["eventId"]
            event_expires = outbox_event.get("expiresAt") or expires_iso
            created_outbox = {
                "PK": f"REGION#{region_id}",
                "SK": f"ALERT#{event_id}",
                "schemaVersion": SCHEMA_VERSION,
                "isFixture": bool(outbox_event.get("isFixture", False)),
                "eventId": event_id,
                "regionId": region_id,
                "type": outbox_event["type"],
                "insightVersion": next_version,
                "expiresAt": event_expires,
                "supersedesEventId": outbox_event.get("supersedesEventId"),
                "payload": outbox_event["payload"],
                "outboxStatus": "PENDING",
                "outboxPk": "PENDING",
                "outboxSk": f"{now_iso}#{event_id}",
                "attemptCount": 0,
                "nextAttemptAt": now_iso,
                "createdAt": now_iso,
                "ttlEpoch": ttl_epoch,
            }
            transact_items.append(
                {
                    "Put": {
                        "TableName": self.insights_table_name,
                        "Item": self._serialize_item(created_outbox),
                        "ConditionExpression": "attribute_not_exists(PK)",
                    }
                }
            )

        try:
            self.client.transact_write_items(TransactItems=transact_items)
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "TransactionCanceledException":
                raise VersionConflictError(
                    f"Version conflict saving insight for {region_id} (expected v={prev_version})"
                ) from exc
            raise

        return {
            "outcome": "WRITTEN",
            "version": next_version,
            "latestItem": latest_item,
            "outboxItem": created_outbox,
        }

    def save_outbox_only(
        self,
        *,
        region_id: str,
        outbox_event: dict[str, Any],
        insight_version: int,
        now=None,
    ) -> dict[str, Any]:
        """Idempotently persist an ALERT#<eventId> PENDING item without bumping insight version."""
        ref_now = now or utc_now()
        now_iso = to_iso_utc(ref_now)
        ttl_epoch = int((ref_now + timedelta(days=INSIGHT_RETENTION_DAYS)).timestamp())
        event_id = outbox_event["eventId"]
        item = {
            "PK": f"REGION#{region_id}",
            "SK": f"ALERT#{event_id}",
            "schemaVersion": SCHEMA_VERSION,
            "isFixture": bool(outbox_event.get("isFixture", False)),
            "eventId": event_id,
            "regionId": region_id,
            "type": outbox_event["type"],
            "insightVersion": insight_version,
            "expiresAt": outbox_event.get("expiresAt") or to_iso_utc(ref_now + timedelta(hours=EVENT_TTL_HOURS)),
            "supersedesEventId": outbox_event.get("supersedesEventId"),
            "payload": outbox_event["payload"],
            "outboxStatus": "PENDING",
            "outboxPk": "PENDING",
            "outboxSk": f"{now_iso}#{event_id}",
            "attemptCount": 0,
            "nextAttemptAt": now_iso,
            "createdAt": now_iso,
            "ttlEpoch": ttl_epoch,
        }
        try:
            self.insights_table.put_item(
                Item=to_dynamodb(item),
                ConditionExpression="attribute_not_exists(PK)",
            )
            return {"outcome": "CREATED", "outboxItem": item}
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return {"outcome": "ALREADY_EXISTS", "outboxItem": None}
            raise
