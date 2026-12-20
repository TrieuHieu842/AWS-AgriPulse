import json
import logging
import re
import time
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation


LOG = logging.getLogger(__name__)
LOG.setLevel(logging.INFO)
TYPES = {"DIGEST", "CORRECTION", "PRICE_CHANGE"}
KEY = re.compile(r"[A-Za-z0-9_.:-]{1,256}\Z")
EMAIL = re.compile(r"[^\s,;<>@]+@[^\s,;<>@]+\.[^\s,;<>@]+\Z")
VN = timezone(timedelta(hours=7))


class SendError(Exception):
    def __init__(self, state):
        self.state = state
        super().__init__(state)


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("timestamp required")
    result = datetime.fromisoformat(value)
    if result.tzinfo is None:
        raise ValueError("timezone required")
    return result.astimezone(timezone.utc)


def identifier(value):
    if not isinstance(value, str) or not KEY.fullmatch(value):
        raise ValueError("invalid identifier")
    return value


def price(value):
    if isinstance(value, bool) or not isinstance(value, (int, Decimal, str)):
        raise ValueError("invalid price")
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("invalid price") from exc
    if not number.is_finite() or not 0 < number <= 1_000_000_000 or number != number.to_integral_value():
        raise ValueError("invalid price")
    return int(number)


def price_payload(payload):
    previous_day, current_day = payload["previousDate"], payload["currentDate"]
    if (date.fromisoformat(previous_day).isoformat() != previous_day
            or date.fromisoformat(current_day).isoformat() != current_day or previous_day >= current_day):
        raise ValueError("invalid session dates")
    if payload["currency"] != "VND" or payload["unit"] not in ("kg", "VND/kg"):
        raise ValueError("unsupported price unit")
    return ((previous_day, price(payload["previousPrice"])), (current_day, price(payload["currentPrice"])))


def parse(body):
    event = json.loads(body, parse_float=Decimal)
    if (not isinstance(event, dict) or type(event.get("schemaVersion")) is not int
            or event["schemaVersion"] != 1 or type(event.get("isFixture")) is not bool
            or event.get("type") not in TYPES or not isinstance(event.get("payload"), dict)):
        raise ValueError("invalid event envelope")
    identifier(event["eventId"])
    identifier(event["regionId"])
    if "targetSubscriptionId" in event:
        identifier(event["targetSubscriptionId"])
    timestamp(event["expiresAt"])
    payload = event["payload"]
    if event["type"] == "PRICE_CHANGE":
        identifier(payload["seriesId"])
        identifier(payload.get("marketRegionId", event["regionId"]))
        price_payload(payload)
    else:
        if type(event.get("insightVersion")) is not int or event["insightVersion"] < 1:
            raise ValueError("invalid insight version")
        field = "summary" if event["type"] == "DIGEST" else "message"
        if field in payload and (not isinstance(payload[field], str) or not 1 <= len(payload[field].strip()) <= 4000):
            raise ValueError("invalid briefing text")
        if event["type"] == "CORRECTION":
            if identifier(event.get("supersedesEventId")) == event["eventId"]:
                raise ValueError("a correction cannot supersede itself")
    return event


def recipient_matches(event, sub, test_mode):
    if not sub or sub.get("active") is not True or sub.get("consent") is not True:
        return False
    email = sub.get("email")
    if not isinstance(email, str) or len(email) > 254 or not EMAIL.fullmatch(email):
        return False
    if test_mode and sub.get("isTestRecipient") is not True:
        return False
    if not test_mode and sub.get("isTestRecipient") is True:
        return False
    if event["type"] != "PRICE_CHANGE":
        return True
    if sub.get("priceSeriesId") != event["payload"]["seriesId"]:
        return False
    try:
        threshold = price(sub.get("priceThresholdVndPerKg"))
    except ValueError:
        return False
    (_, old), (_, new) = price_payload(event["payload"])
    return ((sub.get("priceDirection") == "ABOVE" and old < threshold <= new)
            or (sub.get("priceDirection") == "BELOW" and old > threshold >= new))


def briefing_text(item):
    lines = []
    quote = item.get("price")
    if isinstance(quote, dict) and quote.get("status") == "VALID":
        day = quote.get("latestDate")
        if isinstance(day, str) and quote.get("currency") == "VND" and quote.get("unit") in ("kg", "VND/kg"):
            try:
                if date.fromisoformat(day).isoformat() == day:
                    amount = f"{price(quote.get('latestPrice')):,}".replace(",", ".")
                    lines.append(f"Giá cà phê phiên {day} ghi nhận {amount} VND/kg.")
            except ValueError:
                pass
    weather = item.get("weather")
    if isinstance(weather, dict) and isinstance(weather.get("current"), dict):
        temperature = weather["current"].get("temperatureC")
        if not isinstance(temperature, bool) and isinstance(temperature, (int, float, Decimal)):
            temperature = Decimal(str(temperature))
            if temperature.is_finite():
                local_temperature = f"{temperature:g}".replace(".", ",")
                lines.append(f"Nhiệt độ ghi nhận {local_temperature} °C.")
    advice = item.get("advice")
    if isinstance(advice, list):
        messages = [rule["message"].strip()[:500] for rule in advice if isinstance(rule, dict)
                    and rule.get("reviewStatus") == "APPROVED" and isinstance(rule.get("message"), str)
                    and rule["message"].strip()]
        lines.extend(messages[:3])
    if not lines:
        return None
    region_name = item.get("regionName")
    if isinstance(region_name, str) and region_name.strip():
        lines.insert(0, region_name.strip()[:120])
    return "\n".join(lines)


def format_mail(event, sub, deadline, text):
    region, payload = event["regionId"], event["payload"]
    stamp = deadline.astimezone(VN).strftime("%H:%M %d/%m/%Y")
    footer = f"\n\nKhu vực {region}. Hiệu lực đến {stamp} giờ Việt Nam."
    if event["type"] == "PRICE_CHANGE":
        (old_day, old), (new_day, new) = price_payload(payload)
        threshold = price(sub["priceThresholdVndPerKg"])
        values = [f"{amount:,}".replace(",", ".") for amount in (old, new, threshold)]
        subject = "AgriPulse | Cảnh báo ngưỡng giá"
        body = (f"Chuỗi giá {payload['seriesId']}\nPhiên {old_day} ghi nhận {values[0]} VND/kg.\n"
                f"Phiên {new_day} ghi nhận {values[1]} VND/kg. Ngưỡng theo dõi {values[2]} VND/kg.")
    elif event["type"] == "CORRECTION":
        subject = "AgriPulse | Đính chính bản tin"
        body = (f"Thông báo này cập nhật bản tin {event['supersedesEventId']}.\n"
                f"{text}\nHãy kiểm tra điều kiện thực tế tại vườn.")
    else:
        subject = "AgriPulse | Bản tin theo vùng"
        body = f"{text}\nHãy kiểm tra điều kiện thực tế tại vườn."
    if event["isFixture"]:
        subject = "[DỮ LIỆU MẪU] " + subject
    return subject, body + footer


class Worker:
    def __init__(self, store, send, clock, mode="dry-run", sleep=time.sleep):
        if mode not in ("dry-run", "test", "live"):
            raise ValueError("invalid send mode")
        self.store, self.send, self.clock, self.mode, self.sleep = store, send, clock, mode, sleep

    def handle(self, batch, context=None):
        failures = []
        for record in batch["Records"]:
            try:
                event = parse(record["body"])
                retry = self.process(event, context)
            except (KeyError, TypeError, ValueError):
                LOG.warning("invalid_message")
                retry = True
            except Exception as exc:
                LOG.error("notification_processing_error error_type=%s", type(exc).__name__)
                retry = True
            if retry:
                failures.append({"itemIdentifier": record["messageId"]})
        return {"batchItemFailures": failures}

    def prepare_delivery(self, event):
        now = self.clock()
        deadline = timestamp(event["expiresAt"])
        if deadline <= now:
            return None
        region, payload = event["regionId"], event["payload"]
        if event["type"] == "PRICE_CHANGE":
            if payload.get("isBackfill") is True:
                return None
            expected = price_payload(payload)
            if date.fromisoformat(expected[1][0]) > now.astimezone(VN).date():
                return None
            market = payload.get("marketRegionId")
            if market is None:
                item = self.store.insight(region)
                if item and item.get("isFixture") is event["isFixture"] and item.get("weatherRegionId") == region:
                    market = item.get("marketRegionId")
            latest = self.store.price_pair(identifier(market if market is not None else region),
                                         payload["seriesId"], event["isFixture"])
            return (deadline, None) if latest == expected and self.clock() < deadline else None
        item = self.store.insight(region)
        if not item or item.get("version") != event["insightVersion"] or item.get("isFixture") is not event["isFixture"]:
            return None
        try:
            deadline = min(deadline, timestamp(item.get("expiresAt")))
            status = item.get("status")
            if status != "FRESH":
                if (event["type"] != "CORRECTION" or status not in ("CONFLICT", "UNAVAILABLE")
                        or payload.get("status", status) != status or self.clock() >= deadline):
                    return None
                warning = self.degraded_correction_text(event, now)
                return (deadline, warning) if warning and self.clock() < deadline else None
            weather = item.get("weather")
            point = item.get("weatherRegionId") or (weather.get("weatherRegionId") if isinstance(weather, dict) else None)
            if item.get("weatherFreshUntil") is not None:
                deadline = min(deadline, timestamp(item["weatherFreshUntil"]))
            elif not point:
                return None
            if point:
                source_deadline = self.weather_deadline(identifier(point), event["isFixture"])
                if source_deadline is None:
                    return None
                deadline = min(deadline, source_deadline)
        except ValueError:
            return None
        field = "summary" if event["type"] == "DIGEST" else "message"
        text = payload[field].strip() if field in payload else briefing_text(item)
        return (deadline, text) if text and self.clock() < deadline else None

    def degraded_correction_text(self, event, now):
        message = event["payload"].get("message")
        region = event["regionId"]
        today = now.astimezone(VN).date().isoformat()
        digest_id = f"{region}:DIGEST:{today}"
        if not message or event["supersedesEventId"] != digest_id:
            return None
        original = self.store.outbox_event(region, digest_id)
        if (not original or original.get("type") != "DIGEST" or original.get("eventId") != digest_id
                or original.get("regionId") != region or original.get("outboxStatus") != "QUEUED"
                or original.get("isFixture") is not event["isFixture"]):
            return None
        payload = original.get("payload")
        version = original.get("insightVersion")
        if (not isinstance(payload, dict) or payload.get("status") != "FRESH" or payload.get("vnDate") != today
                or type(version) not in (int, Decimal) or not 0 < version < event["insightVersion"]):
            return None
        # The warning withdraws advice, so it must also work when weather data is unavailable.
        return message.strip()

    def weather_deadline(self, point, fixture):
        deadlines = []
        for data_type, minutes in (("CURRENT", 60), ("FORECAST", 240)):
            health = self.store.health(point, data_type)
            latest = self.store.latest_weather(point, data_type)
            if any(not row or row.get("isFixture") is not fixture for row in (health, latest)):
                return None
            now = self.clock()
            polled_at = timestamp(health.get("lastSuccessAt"))
            model_run = latest.get("modelRunAt")
            if polled_at > now or (model_run is not None and timestamp(model_run) > now):
                return None
            if data_type == "FORECAST" and ("validFrom" in latest or "validTo" in latest):
                valid_from = timestamp(latest.get("validFrom"))
                valid_to = timestamp(latest.get("validTo"))
                if not valid_from <= now < valid_to:
                    return None
                # TV1 refreshes HEALTH even when the forecast content and LATEST stay unchanged.
                deadlines.append(min(valid_to, polled_at + timedelta(minutes=minutes)))
            else:
                valid_at = timestamp(latest.get("validTime"))
                if valid_at > now:
                    return None
                deadlines.append(min(polled_at, valid_at) + timedelta(minutes=minutes))
            if latest.get("validUntil") is not None:
                deadlines.append(timestamp(latest["validUntil"]))
        return min(deadlines)

    def process(self, event, context):
        test_mode = event["isFixture"]
        if self.mode != "dry-run" and test_mode != (self.mode == "test"):
            LOG.info("fixture_mode_mismatch kind=%s", event["type"])
            return False
        if self.prepare_delivery(event) is None:
            LOG.info("notification_stale kind=%s", event["type"])
            return False
        retry = False
        if "targetSubscriptionId" in event:
            target = self.store.subscription(event["regionId"], "SUB#" + event["targetSubscriptionId"])
            selections = [target] if target else []
        else:
            selections = self.store.subscriptions(event["regionId"])
        for selection in selections:
            if not recipient_matches(event, selection, test_mode):
                continue
            if self.mode == "dry-run":
                LOG.info("notification_dry_run kind=%s", event["type"])
                continue
            if context and context.get_remaining_time_in_millis() < 6000:
                return True
            event_id, key = event["eventId"], selection["SK"]
            now = self.clock()
            token = self.store.claim(event_id, key, now, timestamp(event["expiresAt"]))
            if not token:
                continue
            try:
                state, message_id = self.deliver(event, key, context)
            except Exception:
                # Preserve SENDING when it is unclear what happened after the claim.
                LOG.error("notification_claimed_state_unresolved kind=%s", event["type"])
                raise
            self.store.finish(event_id, key, state, self.clock(), token, message_id)
            if state in ("UNKNOWN", "FAILED", "RETRYABLE"):
                LOG.warning("delivery_state=%s kind=%s", state, event["type"])
            retry |= state == "RETRYABLE"
        return retry

    def deliver(self, event, key, context):
        try:
            for _ in range(12):
                if context and context.get_remaining_time_in_millis() < 5500:
                    return "RETRYABLE", None
                sub = self.store.subscription(event["regionId"], key)
                if not recipient_matches(event, sub, event["isFixture"]):
                    return "SKIPPED", None
                prepared = self.prepare_delivery(event)
                if prepared is None:
                    return "SKIPPED", None
                deadline, text = prepared
                if self.store.send_slot(self.clock()):
                    break
                self.sleep(0.2)
            else:
                return "RETRYABLE", None
        except Exception:
            # Before calling SES, a retry is safe.
            return "RETRYABLE", None
        if self.clock() >= deadline:
            return "SKIPPED", None
        if context and context.get_remaining_time_in_millis() < 5500:
            return "RETRYABLE", None
        subject, body = format_mail(event, sub, deadline, text)
        try:
            message_id = self.send(sub["email"], subject, body)
        except SendError as exc:
            return exc.state, None
        return ("SENT", message_id) if message_id else ("UNKNOWN", None)
