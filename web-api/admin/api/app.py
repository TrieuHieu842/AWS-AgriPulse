import os, re, json, hashlib, uuid
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
import boto3
from botocore.exceptions import ClientError
from boto3.dynamodb.types import TypeSerializer

db = boto3.resource("dynamodb").Table(os.environ["TABLE"])
ses = boto3.client("sesv2")
regions = ("dl-bmt", "dl-bh", "dn-gn", "ld-dl", "gl-pl")
serializer = TypeSerializer()


def response(code, data):
    return {"statusCode": code, "headers": {"Content-Type": "application/json",
            "Cache-Control": "no-store"}, "body": json.dumps(data, default=str)}


def allowed(claims):
    groups = claims.get("cognito:groups", [])
    if isinstance(groups, str):
        groups = re.findall(r"[\w:-]+", groups)
    return (claims.get("token_use") == "access" and
            claims.get("client_id") == os.environ["CLIENT_ID"] and
            "Admins" in groups and bool(claims.get("sub")))


def email_of(body):
    value = body["email"].strip().lower()
    if len(value) > 254 or not re.fullmatch(
        r"[a-z0-9._%+'-]{1,64}@[a-z0-9-]+(?:\.[a-z0-9-]+)+", value
    ) or ".." in value:
        raise ValueError("Địa chỉ email không hợp lệ.")
    return value


def identity(email):
    try:
        return ses.get_email_identity(EmailIdentity=email)["VerificationStatus"]
    except ses.exceptions.NotFoundException:
        return "NONE"


def mutate(method, body):
    old = None
    if method != "POST":
        region, sid = body["oldRegion"], body["id"]
        if region not in regions or not re.fullmatch(r"[\w.:-]{1,256}", sid):
            raise ValueError("Mã đăng ký không hợp lệ.")
        oldkey = {"PK": "REGION#" + region, "SK": "SUB#" + sid}
        old = db.get_item(Key=oldkey, ConsistentRead=True).get("Item")
        if not old or old.get("revision", "") != body["revision"]:
            return response(409, {"error": "Dữ liệu đã thay đổi. Hãy tải lại."})
        check = {"ConditionExpression": "attribute_exists(PK) AND attribute_not_exists(revision)"}
        if "revision" in old:
            check = {"ConditionExpression": "revision = :v",
                     "ExpressionAttributeValues": {":v": old["revision"]}}
        if method == "DELETE":
            db.delete_item(Key=oldkey, **check)
            return response(200, {"ok": True})
    email, region = email_of(body), body["region"]
    if region not in regions or type(body["active"]) is not bool or body["consent"] is not True:
        raise ValueError("Cần chọn điểm và xác nhận sự đồng ý của người nhận.")
    direction = body.get("direction")
    if direction:
        if direction not in ("ABOVE", "BELOW") or type(body["threshold"]) is not int or not 1 <= body["threshold"] <= 10**9:
            raise ValueError("Ngưỡng giá phải là số nguyên từ 1 đến 1.000.000.000.")
    if body["active"] and ses.get_account()["ProductionAccessEnabled"] is False and identity(email) != "SUCCESS":
        raise ValueError("Email chưa được SES xác minh. Hãy xác minh hoặc lưu ở trạng thái tắt.")
    now = datetime.now(timezone.utc).isoformat()
    key = {"PK": "REGION#" + region, "SK": "SUB#" + hashlib.sha256(email.encode()).hexdigest()[:32]}
    if old and old["email"].lower() == email and oldkey["PK"] == key["PK"]:
        key = oldkey
    row = dict(key, email=email, consent=True, active=body["active"], isTestRecipient=False,
               updatedAt=now, revision=uuid.uuid4().hex)
    if direction:
        row.update(priceSeriesId="robusta-domestic", priceDirection=direction,
                   priceThresholdVndPerKg=body["threshold"])
    if old and oldkey == key:
        db.put_item(Item=row, **check)
    elif old:
        # Move both keys atomically. Use the low-level client for wire-format values.
        def wire(data):
            return {k: serializer.serialize(v) for k, v in data.items()}
        if "ExpressionAttributeValues" in check:
            check["ExpressionAttributeValues"] = wire(check["ExpressionAttributeValues"])
        boto3.client("dynamodb").transact_write_items(TransactItems=[
            {"Delete": {"TableName": db.name, "Key": wire(oldkey), **check}},
            {"Put": {"TableName": db.name, "Item": wire(row),
                     "ConditionExpression": "attribute_not_exists(PK)"}}])
    else:
        db.put_item(Item=row, ConditionExpression="attribute_not_exists(PK)")
    return response(200, {"ok": True})


def read_rows(history):
    args = dict(FilterExpression="begins_with(PK, :p) AND begins_with(SK, :s)",
                ExpressionAttributeValues={":p": "EVENT#" if history else "REGION#",
                                           ":s": "DELIVERY#" if history else "SUB#"},
                ConsistentRead=True)
    rows = []
    while True:
        page = db.scan(**args)
        for r in page["Items"]:
            if history:
                rows.append(dict(event=r["PK"][6:], id=r["SK"][9:], status=r.get("status"),
                                 updatedAt=r.get("updatedAt", ""), message=r.get("sesMessageId")))
            elif r["PK"][7:] in regions and not r.get("isTestRecipient"):
                rows.append(dict(id=r["SK"][4:], region=r["PK"][7:], email=r["email"],
                                 active=r.get("active") is True, consent=r.get("consent") is True,
                                 revision=r.get("revision", ""), direction=r.get("priceDirection", ""),
                                 threshold=r.get("priceThresholdVndPerKg", "")))
        if not page.get("LastEvaluatedKey"):
            break
        args["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    return sorted(rows, key=lambda r: r["updatedAt"], reverse=True)[:100] if history else rows


def health():
    scheduler = boto3.client("scheduler")
    cw = boto3.client("cloudwatch")
    lam = boto3.client("lambda")
    def read(fn):
        try:
            return fn()
        except ClientError as e:
            print(e.response["Error"]["Code"])
            return None
    tasks = {
        "digest": lambda: scheduler.get_schedule(Name="agripulse-int-tv2-digest-0630")["State"],
        "tick": lambda: scheduler.get_schedule(Name="agripulse-int-tv2-tick-15m")["State"],
        "worker": lambda: lam.get_event_source_mapping(UUID=os.environ["MAPPING"])["State"],
        "ses": lambda: {k:v for k,v in ses.get_account().items() if k in ("SendingEnabled","ProductionAccessEnabled","SendQuota")},
        "alarms": lambda: [{"name": r["AlarmName"], "state": r["StateValue"]}
                           for r in cw.describe_alarms(AlarmNamePrefix="agripulse-int-")["MetricAlarms"]]}
    with ThreadPoolExecutor(5) as pool:
        return dict(zip(tasks, pool.map(read, tasks.values())))


def handler(event, context):
    req = event.get("requestContext", {})
    claims = req.get("authorizer", {}).get("jwt", {}).get("claims", {})
    if not allowed(claims):
        return response(403, {"error": "Tài khoản không có quyền quản trị."})
    method, path = req["http"]["method"], event.get("rawPath")
    try:
        if method == "GET":
            if path == "/health":
                return response(200, health())
            if path in ("/history", "/subscriptions"):
                return response(200, read_rows(path == "/history"))
        raw = event.get("body") or "{}"
        if len(raw) > 4096 or event.get("isBase64Encoded"):
            raise ValueError("Yêu cầu không hợp lệ.")
        body = json.loads(raw)
        if path == "/subscriptions" and method in ("POST", "PUT", "DELETE"):
            result = mutate(method, body)
        elif path == "/verification" and method == "POST":
            email = email_of(body)
            state = identity(email)
            if body.get("send") is True and state == "NONE" and body.get("consent") is True:
                ses.create_email_identity(EmailIdentity=email)
                state = "PENDING"
            result = response(200, {"state": state})
        else:
            return response(404, {"error": "Không tìm thấy."})
        print(json.dumps({"actor": claims["sub"], "path": path, "method": method, "code": result["statusCode"]}))
        return result
    except (AttributeError, TypeError, KeyError, json.JSONDecodeError):
        return response(400, {"error": "Thiếu hoặc sai trường dữ liệu."})
    except ValueError as e:
        return response(400, {"error": str(e)})
    except ClientError as e:
        code = e.response["Error"]["Code"]
        print(code)
        if code in ("ConditionalCheckFailedException", "TransactionCanceledException"):
            return response(409, {"error": "Đăng ký đã tồn tại hoặc vừa thay đổi. Hãy tải lại."})
        return response(502, {"error": "AWS không hoàn tất thao tác. " + code})
