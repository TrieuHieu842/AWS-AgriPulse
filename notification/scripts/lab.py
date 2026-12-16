import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import boto3


REGION = "ap-southeast-1"
SIMULATOR = "success@simulator.amazonses.com"


def inspect_account(session):
    identity = session.client("sts").get_caller_identity()
    ses = session.client("sesv2").get_account()
    print(json.dumps({"region": REGION, "accountSuffix": identity["Account"][-4:],
                      "sesProductionAccess": ses["ProductionAccessEnabled"],
                      "sesSendingEnabled": ses["SendingEnabled"], "sendQuota": ses.get("SendQuota", {})}, indent=2))


def fixture_event(case, now):
    event_id = uuid4().hex
    day = now.astimezone(timezone(timedelta(hours=7))).date()
    previous, current = (day - timedelta(days=1)).isoformat(), day.isoformat()
    kind = {"price": "PRICE_CHANGE", "digest": "DIGEST", "correction": "CORRECTION"}[case]
    version = int(now.timestamp() * 1000)
    expires = (now + timedelta(minutes=45)).isoformat()
    payload = {}
    if kind == "PRICE_CHANGE":
        payload = {"seriesId": "robusta-domestic", "previousDate": previous,
                   "currentDate": current, "previousPrice": 99_000, "currentPrice": 100_000,
                   "currency": "VND", "unit": "kg"}
    return {"schemaVersion": 1, "isFixture": True, "eventId": event_id, "regionId": "dl-bmt",
            "type": kind, "insightVersion": version, "expiresAt": expires,
            "supersedesEventId": "digest-fixture" if kind == "CORRECTION" else None, "payload": payload}


def smoke(session, stack_name, case, recipient, repeat):
    stack, = session.client("cloudformation").describe_stacks(StackName=stack_name)["Stacks"]
    params = {item["ParameterKey"]: item["ParameterValue"] for item in stack["Parameters"]}
    if (params.get("Environment") != "dev" or params.get("UseFixtures") != "true"
            or params.get("Phase") != "worker" or params.get("EnablePolling") != "true"
            or params.get("SendMode") not in {"test", "dry-run"}):
        raise SystemExit("Smoke yêu cầu DEV, bảng fixture và worker polling ở chế độ dry-run hoặc test.")
    outputs = {item["OutputKey"]: item["OutputValue"] for item in stack["Outputs"]}
    sqs = session.client("sqs")
    if case == "dlq":
        message = sqs.send_message(QueueUrl=outputs["QueueUrl"], MessageBody='{"schemaVersion":999}')
        print(json.dumps({"case": case, "sqsMessageId": message["MessageId"]}))
        return

    if params["SendMode"] == "test":
        if not recipient:
            raise SystemExit("Chỉ định hộp thư thử đã đồng ý hoặc SES mailbox simulator bằng --recipient.")
        if recipient != SIMULATOR:
            ses = session.client("ses")
            status = ses.get_identity_verification_attributes(Identities=[recipient])["VerificationAttributes"]
            if status.get(recipient, {}).get("VerificationStatus") != "Success":
                raise SystemExit("Địa chỉ nhận chưa được xác minh trực tiếp trong SES Singapore.")
    recipient = recipient or "dry-run@example.invalid"
    now = datetime.now(timezone.utc)
    event = fixture_event(case, now)
    db = session.resource("dynamodb")
    source = db.Table(outputs["SourceFixtureName"])
    weather_point, market = event["regionId"], "dak-lak"
    briefing = {"PK": f"REGION#{weather_point}", "SK": "BRIEFING#LATEST", "version": event["insightVersion"],
                "isFixture": True, "status": "FRESH", "expiresAt": event["expiresAt"],
                "weatherRegionId": weather_point, "marketRegionId": market, "regionName": "Buôn Ma Thuột"}
    if case == "price":
        payload = event["payload"]
        for date_key, price_key in (("previousDate", "previousPrice"), ("currentDate", "currentPrice")):
            source.put_item(Item={"PK": f"PRICE#{market}#{payload['seriesId']}", "SK": "DATE#" + payload[date_key],
                                  "priceVndPerKg": payload[price_key], "isFixture": True})
    else:
        weather_fields = {
            "CURRENT": {"validTime": now.isoformat()},
            "FORECAST": {"validFrom": (now - timedelta(hours=8)).isoformat(),
                         "validTo": (now + timedelta(days=6)).isoformat()},
        }
        for kind, fields in weather_fields.items():
            key = {"PK": f"WEATHER#{weather_point}#{kind}", "isFixture": True}
            source.put_item(Item={**key, "SK": "LATEST", "modelRunAt": None, **fields})
            source.put_item(Item={**key, "SK": "HEALTH", "lastSuccessAt": now.isoformat()})
        briefing["weather"] = {"currentValidTime": now.isoformat(), "current": {"temperatureC": 29}}
        briefing["advice"] = [{"reviewStatus": "APPROVED", "message": "Kiểm tra điều kiện tại vườn."}]
    db.Table(outputs["InsightsFixtureName"]).put_item(Item=briefing)
    db.Table(outputs["NotificationsName"]).put_item(
        Item={"PK": f"REGION#{weather_point}", "SK": "SUB#smoke", "email": recipient, "active": True,
              "consent": True, "isTestRecipient": True, "priceSeriesId": "robusta-domestic",
              "priceThresholdVndPerKg": 100_000, "priceDirection": "ABOVE"},
    )
    messages = [sqs.send_message(QueueUrl=outputs["QueueUrl"], MessageBody=json.dumps(event))["MessageId"]
                for _ in range(repeat)]
    print(json.dumps({"case": case, "eventId": event["eventId"], "sqsMessageIds": messages}))


def main():
    parser = argparse.ArgumentParser(description="Kiểm tra SES và gửi ca kiểm thử TV4 vào DEV.")
    parser.add_argument("--profile", required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("preflight")
    test = commands.add_parser("smoke")
    test.add_argument("--stack", default="agripulse-dev-tv4")
    test.add_argument("--case", choices=["price", "digest", "correction", "dlq"], required=True)
    test.add_argument("--recipient")
    test.add_argument("--repeat", type=int, choices=(1, 2), default=1)
    args = parser.parse_args()
    session = boto3.Session(profile_name=args.profile, region_name=REGION)
    if args.command == "preflight":
        inspect_account(session)
    else:
        smoke(session, args.stack, args.case, args.recipient, args.repeat)


if __name__ == "__main__":
    # PowerShell can redirect native output through a legacy Windows code page.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
