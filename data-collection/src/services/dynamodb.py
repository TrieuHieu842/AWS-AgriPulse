
import os
import logging

from datetime import datetime, timedelta, timezone

import boto3

from boto3.dynamodb.types import TypeSerializer
from botocore.exceptions import ClientError

from ..utils.normalization import to_dynamodb
from ..utils.validation import ValidationError
from ..utils.schema import utc_now, SCHEMA_VERSION


logger = logging.getLogger(__name__)

SNAPSHOT_TTL_DAYS = 30

WEATHER_TYPES = {"CURRENT", "FORECAST"}

SUPPORTED_TYPES = {
    "CURRENT",
    "FORECAST",
    "REANALYSIS",
    "VERIFICATION",
    "PRICE"
}


class DynamoDBService:

    def __init__(
        self,
        table_name=None,
        region_name=None,
        allow_fixtures=False
    ):
        self.table_name = (
            table_name
            or os.environ.get("SOURCE_TABLE_NAME")
        )

        if not self.table_name:
            raise ValueError(
                "SOURCE_TABLE_NAME is required"
            )

        self.region_name = (
            region_name
            or os.environ.get("AWS_REGION")
            or "ap-southeast-1"
        )

        self.allow_fixtures = allow_fixtures

        self.resource = boto3.resource(
            "dynamodb",
            region_name=self.region_name
        )

        self.table = self.resource.Table(
            self.table_name
        )

        self.client = boto3.client(
            "dynamodb",
            region_name=self.region_name
        )

        self.serializer = TypeSerializer()

    # ==============================================
    # 1. READ OPERATIONS
    # ==============================================

    def get_item(self, pk, sk):
        response = self.table.get_item(
            Key={
                "PK": pk,
                "SK": sk
            },
            ConsistentRead=True
        )

        return response.get("Item")

    # ==============================================
    # 2. VALIDATION
    # ==============================================

    @staticmethod
    def parse_time(value):
        try:
            timestamp = datetime.fromisoformat(value)

        except (ValueError, TypeError) as error:
            raise ValidationError(
                "Invalid timestamp"
            ) from error

        if timestamp.utcoffset() != timedelta(0):
            raise ValidationError(
                "Timestamp must use UTC"
            )

        return timestamp

    def validate_record(self, record):
        required = [
            "PK",
            "SK",
            "schemaVersion",
            "isFixture",
            "dataType",
            "snapshotId",
            "fetchedAt"
        ]

        for field in required:
            if (
                field not in record
                or record[field] is None
            ):
                raise ValidationError(
                    f"Missing field: {field}"
                )

        for field in ("PK", "SK", "snapshotId"):
            if (
                not isinstance(record[field], str)
                or not record[field].strip()
            ):
                raise ValidationError(
                    f"Invalid field: {field}"
                )

        if record["schemaVersion"] != SCHEMA_VERSION:
            raise ValidationError(
                "Unsupported schema version"
            )

        if type(record["isFixture"]) is not bool:
            raise ValidationError(
                "Invalid fixture flag"
            )

        if (
            record["isFixture"]
            and not self.allow_fixtures
        ):
            raise ValidationError(
                "Fixture data is not allowed"
            )

        data_type = record["dataType"]

        if data_type not in SUPPORTED_TYPES:
            raise ValidationError(
                f"Unsupported data type: {data_type}"
            )

        self.parse_time(record["fetchedAt"])

        if data_type in WEATHER_TYPES:
            if record["SK"] != "LATEST":
                raise ValidationError(
                    "Weather record must use LATEST"
                )

            if not record["PK"].startswith("WEATHER#"):
                raise ValidationError(
                    "Invalid weather PK"
                )

            if not record["PK"].endswith(
                f"#{data_type}"
            ):
                raise ValidationError(
                    "Weather PK/type mismatch"
                )

        else:
            if not record["SK"].startswith("DATE#"):
                raise ValidationError(
                    "Expected DATE# sort key"
                )

            expected_prefix = {
                "PRICE": "PRICE#",
                "REANALYSIS": "WEATHER#",
                "VERIFICATION": "VERIFY#"
            }[data_type]

            if not record["PK"].startswith(
                expected_prefix
            ):
                raise ValidationError(
                    "Invalid partition key"
                )

        if data_type == "CURRENT":
            self.parse_time(record.get("validTime"))

        if data_type == "FORECAST":
            self.parse_time(record.get("validFrom"))
            self.parse_time(record.get("validTo"))

        if record.get("modelRunAt") is not None:
            self.parse_time(record["modelRunAt"])

        if data_type == "VERIFICATION":
            if record.get("status") not in {
                "VALID",
                "INSUFFICIENT_DATA"
            }:
                raise ValidationError(
                    "Invalid verification status"
                )

    # ==============================================
    # 3. VERSION CHECK
    # ==============================================

    def compare_records(self, incoming, existing):
        if existing is None:
            return "WRITTEN"

        if (
            existing.get("isFixture")
            != incoming["isFixture"]
        ):
            return "FIXTURE_CONFLICT"

        if (
            existing.get("status") == "VALID"
            and incoming.get("status")
            == "INSUFFICIENT_DATA"
        ):
            return "INVALID_REPLACEMENT"

        if (
            existing.get("snapshotId")
            == incoming["snapshotId"]
        ):
            return "UNCHANGED"

        data_type = incoming["dataType"]

        # CURRENT must not move backwards in valid time.
        if data_type == "CURRENT":
            old_time = existing.get("validTime")
            new_time = incoming.get("validTime")

            if old_time and new_time:
                if (
                    self.parse_time(new_time)
                    < self.parse_time(old_time)
                ):
                    return "STALE"

        # FORECAST must not move backwards in model run.
        if data_type == "FORECAST":
            old_run = existing.get("modelRunAt")
            new_run = incoming.get("modelRunAt")

            if old_run and not new_run:
                return "STALE"

            if old_run and new_run:
                if (
                    self.parse_time(new_run)
                    < self.parse_time(old_run)
                ):
                    return "STALE"

            old_from = existing.get("validFrom")
            new_from = incoming.get("validFrom")

            if old_from and new_from:
                if (
                    self.parse_time(new_from)
                    < self.parse_time(old_from)
                ):
                    return "STALE"

        old_fetched = self.parse_time(
            existing["fetchedAt"]
        )

        new_fetched = self.parse_time(
            incoming["fetchedAt"]
        )

        if new_fetched <= old_fetched:
            return "STALE"

        return "WRITTEN"

    # ==============================================
    # 4. CONDITIONAL WRITE
    # ==============================================

    def build_condition(self, existing):
        if existing is None:
            return {
                "ConditionExpression":
                    "attribute_not_exists(PK)"
            }

        return {
            "ConditionExpression": (
                "#snapshot = :old_snapshot "
                "AND #fetched = :old_fetched"
            ),
            "ExpressionAttributeNames": {
                "#snapshot": "snapshotId",
                "#fetched": "fetchedAt"
            },
            "ExpressionAttributeValues": {
                ":old_snapshot": existing["snapshotId"],
                ":old_fetched": existing["fetchedAt"]
            }
        }

    def put_if_changed(self, record):
        self.validate_record(record)

        # TTL is reserved for weather snapshots.
        record = dict(record)
        record.pop("expiresAt", None)

        for _ in range(3):
            existing = self.get_item(
                record["PK"],
                record["SK"]
            )

            decision = self.compare_records(
                record,
                existing
            )

            if decision != "WRITTEN":
                return decision

            condition = self.build_condition(existing)

            try:
                self.table.put_item(
                    Item=to_dynamodb(record),
                    **condition
                )

                return "WRITTEN"

            except ClientError as error:
                code = error.response["Error"]["Code"]

                if code != (
                    "ConditionalCheckFailedException"
                ):
                    raise

                logger.warning(
                    "Concurrent write detected: %s / %s",
                    record["PK"],
                    record["SK"]
                )

        raise RuntimeError(
            "Concurrent write retry limit exceeded"
        )

    # ==============================================
    # 5. WEATHER SNAPSHOT AND TTL
    # ==============================================

    def build_snapshot(self, record):
        snapshot = dict(record)

        snapshot["SK"] = (
            f"SNAPSHOT#{record['snapshotId']}"
        )

        expires_at = (
            datetime.now(timezone.utc)
            + timedelta(days=SNAPSHOT_TTL_DAYS)
        )

        snapshot["expiresAt"] = int(
            expires_at.timestamp()
        )

        return snapshot

    def serialize_item(self, item):
        return {
            key: self.serializer.serialize(value)
            for key, value in to_dynamodb(item).items()
        }

    def save_weather(self, record):
        self.validate_record(record)

        if record["dataType"] not in WEATHER_TYPES:
            raise ValidationError(
                "Expected CURRENT or FORECAST"
            )

        record = dict(record)
        record.pop("expiresAt", None)

        for _ in range(3):
            existing = self.get_item(
                record["PK"],
                "LATEST"
            )

            decision = self.compare_records(
                record,
                existing
            )

            if decision != "WRITTEN":
                return decision

            condition = self.build_condition(existing)

            latest_put = {
                "TableName": self.table_name,
                "Item": self.serialize_item(record),
                "ConditionExpression":
                    condition["ConditionExpression"]
            }

            if "ExpressionAttributeNames" in condition:
                latest_put["ExpressionAttributeNames"] = (
                    condition["ExpressionAttributeNames"]
                )

            if "ExpressionAttributeValues" in condition:
                latest_put["ExpressionAttributeValues"] = (
                    self.serialize_item(
                        condition["ExpressionAttributeValues"]
                    )
                )

            snapshot = self.build_snapshot(record)

            old_snapshot = self.get_item(
                snapshot["PK"],
                snapshot["SK"]
            )

            transaction = [
                {"Put": latest_put}
            ]

            if old_snapshot is None:
                transaction.append({
                    "Put": {
                        "TableName": self.table_name,
                        "Item": self.serialize_item(snapshot),
                        "ConditionExpression":
                            "attribute_not_exists(PK)"
                    }
                })

            elif (
                old_snapshot.get("isFixture")
                != record["isFixture"]
            ):
                return "FIXTURE_CONFLICT"

            try:
                self.client.transact_write_items(
                    TransactItems=transaction
                )

                return "WRITTEN"

            except ClientError as error:
                code = error.response["Error"]["Code"]

                if code != "TransactionCanceledException":
                    raise

                reasons = error.response.get(
                    "CancellationReasons", []
                )

                retryable = {
                    "ConditionalCheckFailed",
                    "TransactionConflict"
                }

                failures = [
                    reason.get("Code")
                    for reason in reasons
                    if reason.get("Code") not in {
                        None, "None"
                    }
                ]

                if (
                    not failures
                    or not all(
                        reason in retryable
                        for reason in failures
                    )
                ):
                    raise

                logger.warning(
                    "Weather transaction conflict: %s",
                    record["PK"]
                )

        raise RuntimeError(
            "Weather transaction retry limit exceeded"
        )

    # ==============================================
    # 6. DATA TYPE ROUTING
    # ==============================================

    def save_price(self, record):
        if record.get("dataType") != "PRICE":
            raise ValidationError(
                "Expected PRICE record"
            )

        return self.put_if_changed(record)

    def save_historical(self, record):
        if record.get("dataType") != "REANALYSIS":
            raise ValidationError(
                "Expected REANALYSIS record"
            )

        return self.put_if_changed(record)

    def save_verification(self, record):
        if record.get("dataType") != "VERIFICATION":
            raise ValidationError(
                "Expected VERIFICATION record"
            )

        return self.put_if_changed(record)

    def save_record(self, record):
        data_type = record.get("dataType")

        if data_type in WEATHER_TYPES:
            return self.save_weather(record)

        if data_type == "PRICE":
            return self.save_price(record)

        if data_type == "REANALYSIS":
            return self.save_historical(record)

        if data_type == "VERIFICATION":
            return self.save_verification(record)

        raise ValidationError(
            f"Unsupported data type: {data_type}"
        )

    # ==============================================
    # 7. BATCH PROCESSING
    # ==============================================

    def save_records(self, records):
        summary = {
            "WRITTEN": 0,
            "UNCHANGED": 0,
            "STALE": 0,
            "INVALID_REPLACEMENT": 0,
            "FIXTURE_CONFLICT": 0,
            "FAILED": 0,
            "errors": []
        }

        for record in records:
            try:
                result = self.save_record(record)

                summary[result] += 1

            except (
                ValidationError,
                ClientError,
                RuntimeError
            ) as error:
                summary["FAILED"] += 1

                summary["errors"].append({
                    "PK": record.get("PK"),
                    "SK": record.get("SK"),
                    "error": str(error)
                })

                logger.error(
                    "Failed to save record: %s",
                    error
                )

        return summary

    # ==============================================
    # 8. SOURCE HEALTH
    # ==============================================

    def update_health(
        self,
        pk,
        source,
        success,
        error=None,
        attempted_at=None,
        is_fixture=False
    ):
        if is_fixture and not self.allow_fixtures:
            raise ValidationError(
                "Fixture health is not allowed"
            )

        attempted_at = attempted_at or utc_now()

        self.parse_time(attempted_at)

        names = {
            "#attempt": "lastAttemptAt",
            "#status": "status",
            "#source": "source",
            "#error": "lastError",
            "#version": "schemaVersion",
            "#fixture": "isFixture"
        }

        values = {
            ":attempt": attempted_at,
            ":status": (
                "SUCCESS" if success else "FAILED"
            ),
            ":source": source,
            ":error": (
                None if success
                else str(error or "Unknown error")[:500]
            ),
            ":version": SCHEMA_VERSION,
            ":fixture": is_fixture
        }

        expression = (
            "SET #attempt = :attempt, "
            "#status = :status, "
            "#source = :source, "
            "#error = :error, "
            "#version = :version, "
            "#fixture = :fixture"
        )

        if success:
            names["#success"] = "lastSuccessAt"
            expression += ", #success = :attempt"

        try:
            self.table.update_item(
                Key={
                    "PK": pk,
                    "SK": "HEALTH"
                },
                UpdateExpression=expression,
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=values,
                ConditionExpression=(
                    "(attribute_not_exists(#attempt) "
                    "OR #attempt < :attempt) "
                    "AND "
                    "(attribute_not_exists(#fixture) "
                    "OR #fixture = :fixture)"
                )
            )

            return "UPDATED"

        except ClientError as error:
            if error.response["Error"]["Code"] == (
                "ConditionalCheckFailedException"
            ):
                return "SKIPPED"

            raise
