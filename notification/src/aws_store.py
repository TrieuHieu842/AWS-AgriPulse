import logging
import os
from datetime import date, datetime, timezone
from uuid import uuid4

import boto3
from boto3.dynamodb.conditions import Key
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from worker import SendError, Worker, price


class AwsStore:
    def __init__(self, notifications, source, insights):
        self.notifications, self.source, self.insights = notifications, source, insights

    def subscriptions(self, region):
        params = {"KeyConditionExpression": Key("PK").eq(f"REGION#{region}") & Key("SK").begins_with("SUB#"),
                  "ConsistentRead": True}
        while True:
            page = self.notifications.query(**params)
            yield from page["Items"]
            if not page.get("LastEvaluatedKey"):
                return
            params["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    def subscription(self, region, key):
        return self.notifications.get_item(Key={"PK": f"REGION#{region}", "SK": key}, ConsistentRead=True).get("Item")

    def insight(self, region):
        if self.insights is None:
            return None
        return self.insights.get_item(Key={"PK": f"REGION#{region}", "SK": "BRIEFING#LATEST"},
                                      ConsistentRead=True).get("Item")

    def outbox_event(self, region, event_id):
        if self.insights is None:
            return None
        return self.insights.get_item(Key={"PK": f"REGION#{region}", "SK": f"ALERT#{event_id}"},
                                      ConsistentRead=True).get("Item")

    def health(self, point, data_type):
        if self.source is None:
            return None
        return self.source.get_item(Key={"PK": f"WEATHER#{point}#{data_type}", "SK": "HEALTH"},
                                    ConsistentRead=True).get("Item")

    def latest_weather(self, point, data_type):
        if self.source is None:
            return None
        return self.source.get_item(Key={"PK": f"WEATHER#{point}#{data_type}", "SK": "LATEST"},
                                    ConsistentRead=True).get("Item")

    def price_pair(self, market, series, fixture):
        if self.source is None:
            return None
        params = {"KeyConditionExpression": Key("PK").eq(f"PRICE#{market}#{series}") & Key("SK").begins_with("DATE#"),
                  "ScanIndexForward": False, "ConsistentRead": True, "Limit": 8}
        latest = []
        while True:
            page = self.source.query(**params)
            for item in page["Items"]:
                if item.get("isFixture") is not fixture:
                    return None
                try:
                    session = item["SK"].removeprefix("DATE#")
                    if date.fromisoformat(session).isoformat() == session:
                        latest.append((session, price(item["priceVndPerKg"])))
                except (KeyError, ValueError):
                    continue
                if len(latest) == 2:
                    return latest[1], latest[0]
            if not page.get("LastEvaluatedKey"):
                return None
            params["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    def claim(self, event_id, key, now, expires_at):
        token = uuid4().hex
        try:
            self.notifications.update_item(
                Key={"PK": f"EVENT#{event_id}", "SK": f"DELIVERY#{key.removeprefix('SUB#')}"},
                ConditionExpression="attribute_not_exists(PK) OR #state = :retryable",
                UpdateExpression="SET #state = :sending, updatedAt = :now, attemptToken = :token, #ttl = :ttl",
                ExpressionAttributeNames={"#state": "status", "#ttl": "ttl"},
                ExpressionAttributeValues={":sending": "SENDING", ":retryable": "RETRYABLE", ":now": now.isoformat(),
                                           ":token": token, ":ttl": int(expires_at.timestamp()) + 30 * 86400},
            )
        except self.notifications.meta.client.exceptions.ConditionalCheckFailedException:
            return None
        return token

    def finish(self, event_id, key, state, now, token, message_id):
        update = "SET #state = :outcome, updatedAt = :now"
        values = {":outcome": state, ":sending": "SENDING", ":now": now.isoformat(), ":token": token}
        if message_id:
            update += ", sesMessageId = :message"
            values[":message"] = message_id
        try:
            self.notifications.update_item(
                Key={"PK": f"EVENT#{event_id}", "SK": f"DELIVERY#{key.removeprefix('SUB#')}"},
                ConditionExpression="#state = :sending AND attemptToken = :token",
                UpdateExpression=update + " REMOVE attemptToken",
                ExpressionAttributeNames={"#state": "status"}, ExpressionAttributeValues=values,
            )
        except self.notifications.meta.client.exceptions.ConditionalCheckFailedException:
            return False
        return True

    def send_slot(self, now):
        epoch_ms = int(now.timestamp() * 1000)
        try:
            self.notifications.update_item(
                Key={"PK": "OPS#SES", "SK": "RATE"},
                ConditionExpression="attribute_not_exists(nextAtMs) OR nextAtMs <= :now",
                UpdateExpression="SET nextAtMs = :next",
                ExpressionAttributeValues={":now": epoch_ms, ":next": epoch_ms + 1200},
            )
        except self.notifications.meta.client.exceptions.ConditionalCheckFailedException:
            return False
        return True


class SesSender:
    def __init__(self, client, sender):
        self.client, self.sender = client, sender

    def __call__(self, recipient, subject, body):
        try:
            response = self.client.send_email(
                Source=self.sender, Destination={"ToAddresses": [recipient]},
                Message={"Subject": {"Data": subject, "Charset": "UTF-8"},
                         "Body": {"Text": {"Data": body, "Charset": "UTF-8"}}},
            )
        except ClientError as exc:
            code = exc.response["Error"]["Code"]
            status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode", 0)
            # Keep raw SES messages out of CloudWatch: they can contain email addresses.
            detail = exc.response["Error"].get("Message", "").lower()
            target = "other"
            for kind, address in (("sender", self.sender), ("recipient", recipient)):
                if address and "identity/" + address.lower() in detail:
                    target = kind
                    break
            logging.getLogger(__name__).error(
                "ses_send_error code=%s http=%s resource=%s request_id=%s",
                code, status, target, exc.response.get("ResponseMetadata", {}).get("RequestId", "-"),
            )
            if code in {"Throttling", "ThrottlingException", "TooManyRequestsException"} or status == 429:
                raise SendError("RETRYABLE") from exc
            if 400 <= status < 500 and status != 408:
                raise SendError("FAILED") from exc
            raise SendError("UNKNOWN") from exc
        except BotoCoreError as exc:
            raise SendError("UNKNOWN") from exc
        return response.get("MessageId")


_worker = None


def lambda_handler(event, context):
    global _worker
    if _worker is None:
        db = boto3.resource("dynamodb", config=Config(connect_timeout=1, read_timeout=2,
                                                       retries={"total_max_attempts": 2}))
        names = [os.environ.get(name) for name in ("NOTIFICATIONS_TABLE", "SOURCE_TABLE", "INSIGHTS_TABLE")]
        store = AwsStore(*(db.Table(name) if name else None for name in names))
        # A transport timeout could follow acceptance. Disable SDK retries for SendEmail.
        ses = boto3.client("ses", config=Config(connect_timeout=1, read_timeout=3,
                                                retries={"total_max_attempts": 1}))
        _worker = Worker(store, SesSender(ses, os.environ.get("SES_FROM", "")),
                         lambda: datetime.now(timezone.utc), mode=os.environ.get("SEND_MODE", "dry-run"))
    return _worker.handle(event, context)
