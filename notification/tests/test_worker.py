import json
import unittest
from datetime import datetime, timezone

from worker import SendError, Worker


NOW = datetime(2026, 12, 6, 3, tzinfo=timezone.utc)


def event(kind="PRICE_CHANGE", **changes):
    body = {
        "schemaVersion": 1, "isFixture": False, "eventId": "event-2",
        "regionId": "dak-lak", "type": kind, "insightVersion": 2,
        "expiresAt": "2026-12-06T04:00:00Z", "supersedesEventId": None,
        "payload": {"seriesId": "robusta", "previousPrice": 99_000,
                    "currentPrice": 100_000, "previousDate": "2026-12-05",
                    "currentDate": "2026-12-06", "currency": "VND", "unit": "kg"},
    }
    body.update(changes)
    return {"Records": [{"messageId": "msg", "body": json.dumps(body)}]}


class Store:
    def __init__(self):
        self.deliveries = {}
        self.outbox = {}
        self.recipients = [{"SK": "SUB#one", "email": "one@example.com", "active": True,
                            "consent": True, "priceSeriesId": "robusta",
                            "priceThresholdVndPerKg": 100_000, "priceDirection": "ABOVE"}]
        self.latest_pair = (("2026-12-05", 99_000), ("2026-12-06", 100_000))
        self.latest_insight = {"version": 2, "status": "FRESH", "isFixture": False,
                               "expiresAt": "2026-12-06T04:00:00Z",
                               "weatherFreshUntil": "2026-12-06T04:00:00Z"}

    def subscriptions(self, region):
        yield from self.recipients

    def subscription(self, region, key):
        return next((item for item in self.recipients if item["SK"] == key), None)

    def insight(self, region):
        return self.latest_insight

    def outbox_event(self, region, event_id):
        return self.outbox.get((region, event_id))

    def price_pair(self, market, series, fixture):
        return self.latest_pair

    def health(self, point, data_type):
        return {"lastSuccessAt": "2026-12-06T02:50:00Z", "isFixture": False}

    def latest_weather(self, point, data_type):
        return {"validTime": "2026-12-06T02:50:00Z", "modelRunAt": None, "isFixture": False}

    def claim(self, event_id, key, *args):
        delivery = (event_id, key)
        if self.deliveries.get(delivery) not in (None, "RETRYABLE"):
            return False
        self.deliveries[delivery] = "SENDING"
        return True

    def finish(self, event_id, key, state, *args):
        self.deliveries[event_id, key] = state

    def send_slot(self, now):
        return True


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.store = Store()
        self.sent = []
        self.next_error = None
        self.worker = Worker(self.store, self.send, lambda: NOW, mode="live")

    def send(self, email, subject, body):
        if self.next_error:
            error, self.next_error = self.next_error, None
            raise SendError(error)
        self.sent.append((email, subject, body))
        return "ses-id"

    def set_degraded_briefing(self, status):
        region = "dl-bmt"
        digest_id = f"{region}:DIGEST:2026-12-06"
        original = {"type": "DIGEST", "eventId": digest_id, "regionId": region,
                    "outboxStatus": "QUEUED", "isFixture": False, "insightVersion": 1,
                    "payload": {"vnDate": "2026-12-06", "status": "FRESH"}}
        self.store.outbox[region, digest_id] = original
        self.store.latest_insight.update(status=status, weatherFreshUntil="2026-12-06T02:00:00Z",
                                         weatherRegionId=region)
        self.store.health = lambda *args: None
        return original

    def test_degraded_correction_withdraws_previously_published_fresh_digest(self):
        for status in ("CONFLICT", "UNAVAILABLE"):
            with self.subTest(status=status):
                original = self.set_degraded_briefing(status)
                message = f"{status}. Tạm dừng áp dụng khung giờ phơi/phun."
                batch = event("CORRECTION", eventId=f"correction-{status}", regionId=original["regionId"],
                              supersedesEventId=original["eventId"], payload={"status": status, "message": message})
                sent_before = len(self.sent)
                self.assertEqual(self.worker.handle(batch), {"batchItemFailures": []})
                self.worker.handle(batch)
                self.assertEqual(len(self.sent), sent_before + 1)
                self.assertIn(message, self.sent[-1][2])
                self.assertIn(original["eventId"], self.sent[-1][2])

    def test_degraded_correction_requires_same_day_queued_fresh_digest_and_message(self):
        for test_case in ("missing", "pending", "old-day", "not-fresh", "same-version", "fixture",
                          "another-region", "missing-message", "wrong-status", "expired", "superseded"):
            with self.subTest(test_case=test_case):
                original = self.set_degraded_briefing("UNAVAILABLE")
                key = (original["regionId"], original["eventId"])
                payload = {"message": "Tạm dừng áp dụng khung giờ phun."}
                options = {"regionId": key[0], "supersedesEventId": key[1], "payload": payload}
                if test_case == "missing":
                    self.store.outbox.pop(key)
                elif test_case == "pending":
                    original["outboxStatus"] = "PENDING"
                elif test_case == "old-day":
                    options["supersedesEventId"] = "dl-bmt:DIGEST:2026-12-05"
                    self.store.outbox[key[0], options["supersedesEventId"]] = original
                elif test_case == "not-fresh":
                    original["payload"]["status"] = "CONFLICT"
                elif test_case == "same-version":
                    original["insightVersion"] = 2
                elif test_case == "fixture":
                    original["isFixture"] = True
                elif test_case == "another-region":
                    original["regionId"] = "dl-bh"
                elif test_case == "missing-message":
                    payload.clear()
                elif test_case == "wrong-status":
                    payload["status"] = "CONFLICT"
                elif test_case == "expired":
                    options["expiresAt"] = "2026-12-06T03:00:00Z"
                else:
                    self.store.latest_insight["version"] = 3
                self.worker.handle(event("CORRECTION", **options))
                self.assertEqual(self.sent, [])

    def test_digest_still_requires_fresh_data(self):
        self.set_degraded_briefing("CONFLICT")
        self.worker.handle(event("DIGEST", payload={"summary": "Khung giờ phơi"}))
        self.assertEqual(self.sent, [])

    def test_up_crossing_accepts_equality_and_suppresses_duplicate(self):
        self.worker.handle(event())
        self.worker.handle(event())
        self.assertEqual(len(self.sent), 1)
        self.assertIn("100.000", self.sent[0][2])
        self.assertEqual(self.store.deliveries["event-2", "SUB#one"], "SENT")

    def test_down_crossing_accepts_equality(self):
        self.store.recipients[0]["priceDirection"] = "BELOW"
        original = json.loads(event()["Records"][0]["body"])["payload"]
        self.store.latest_pair = (("2026-12-05", 101_000), ("2026-12-06", 100_000))
        self.worker.handle(event(payload={**original, "previousPrice": 101_000}))
        self.assertEqual(len(self.sent), 1)

    def test_tv2_price_event_uses_market_from_briefing_for_weather_region(self):
        self.store.latest_insight.update(weatherRegionId="dl-bmt", marketRegionId="dak-lak")
        pair = self.store.latest_pair
        self.store.price_pair = lambda market, series, fixture: pair if market == "dak-lak" else None
        self.worker.handle(event(regionId="dl-bmt"))
        self.assertEqual(len(self.sent), 1)

    def test_tv2_briefing_events_can_use_structured_insight_without_payload_text(self):
        self.store.latest_insight.update(
            weatherRegionId="dl-bmt", regionName="Buôn Ma Thuột",
            price={"status": "VALID", "latestPrice": 73850, "latestDate": "2026-12-06",
                   "currency": "VND", "unit": "kg"},
            weather={"currentValidTime": "2026-12-06T02:50:00Z", "current": {"temperatureC": 30.5}},
            advice=[{"message": "Kiểm tra vườn", "reviewStatus": "APPROVED"},
                    {"message": "Không được trích mục này", "reviewStatus": "PENDING"}],
        )
        self.worker.handle(event("DIGEST", regionId="dl-bmt", payload={}))
        self.worker.handle(event("CORRECTION", eventId="event-3", regionId="dl-bmt",
                                 supersedesEventId="event-2", payload={}))
        self.assertEqual(len(self.sent), 2)
        for _, _, body in self.sent:
            self.assertIn("Buôn Ma Thuột", body)
            self.assertIn("73.850 VND/kg", body)
            self.assertIn("30,5 °C", body)
            self.assertIn("Kiểm tra vườn", body)
            self.assertNotIn("Không được trích mục này", body)
        self.assertIn("event-2", self.sent[1][2])

    def test_stale_pair_and_consumers_without_consent_do_not_send(self):
        self.store.latest_pair = (("2026-12-05", 99_000), ("2026-12-06", 101_000))
        self.worker.handle(event())
        self.store.latest_pair = (("2026-12-05", 99_000), ("2026-12-06", 100_000))
        self.store.recipients[0]["consent"] = False
        self.worker.handle(event())
        self.assertEqual(self.sent, [])

    def test_price_and_region_subscriptions_must_match(self):
        self.store.recipients[0]["priceSeriesId"] = "other"
        self.worker.handle(event())
        self.assertEqual(self.sent, [])

    def test_prices_that_stay_above_threshold_do_not_trigger_another_email(self):
        original = json.loads(event()["Records"][0]["body"])["payload"]
        self.store.latest_pair = (("2026-12-05", 101_000), ("2026-12-06", 102_000))
        self.worker.handle(event(payload={**original, "previousPrice": 101_000, "currentPrice": 102_000}))
        self.assertEqual(self.sent, [])

    def test_explicit_backfill_cannot_trigger_an_alert_even_at_threshold(self):
        original = json.loads(event()["Records"][0]["body"])["payload"]
        self.worker.handle(event(payload={**original, "isBackfill": True}))
        self.assertEqual(self.sent, [])

    def test_consent_revoked_after_subscription_query_is_checked_before_send(self):
        self.store.subscription = lambda region, key: {**self.store.recipients[0], "consent": False}
        self.worker.handle(event())
        self.assertEqual(self.sent, [])
        self.assertEqual(self.store.deliveries["event-2", "SUB#one"], "SKIPPED")

    def test_correction_uses_the_latest_insight_and_only_sends_once(self):
        body = event("CORRECTION", supersedesEventId="digest-1", payload={"message": "Đã có dự báo mưa mới."})
        self.store.latest_insight["version"] = 3
        self.worker.handle(body)
        self.assertEqual(self.sent, [])
        self.store.latest_insight["version"] = 2
        self.worker.handle(body)
        self.worker.handle(body)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("Đính chính", self.sent[0][1])

    def test_digest_checks_weather_age_even_when_insight_says_fresh(self):
        self.store.latest_insight["weatherFreshUntil"] = "2026-12-06T02:59:00Z"
        self.worker.handle(event("DIGEST", payload={"summary": "Khung giờ tham khảo"}))
        self.assertEqual(self.sent, [])

    def test_digest_can_send_using_current_freshness_evidence(self):
        self.worker.handle(event("DIGEST", payload={"summary": "Khung giờ tham khảo"}))
        self.assertEqual(len(self.sent), 1)

    def test_digest_can_use_tv1_weather_without_proposed_freshness_field(self):
        self.store.latest_insight.pop("weatherFreshUntil")
        self.store.latest_insight["weather"] = {"weatherRegionId": "dl-bmt"}
        self.worker.handle(event("DIGEST", payload={"summary": "Khung giờ tham khảo"}))
        self.assertEqual(len(self.sent), 1)

    def test_digest_accepts_tv1_forecast_range_with_healthy_poll(self):
        self.store.latest_insight.pop("weatherFreshUntil")
        self.store.latest_insight["weatherRegionId"] = "dl-bmt"
        current = self.store.latest_weather("dl-bmt", "CURRENT")
        forecast = {"validFrom": "2026-12-05T00:00:00Z", "validTo": "2026-12-12T23:00:00Z",
                    "fetchedAt": "2026-12-05T23:00:00Z", "modelRunAt": None, "isFixture": False}
        self.store.latest_weather = lambda point, kind: current if kind == "CURRENT" else forecast
        self.worker.handle(event("DIGEST", payload={"summary": "Khung giờ tham khảo"}))
        self.assertEqual(len(self.sent), 1)

    def test_digest_rejects_tv1_forecast_outside_coverage_or_without_recent_poll(self):
        self.store.latest_insight.pop("weatherFreshUntil")
        self.store.latest_insight["weatherRegionId"] = "dl-bmt"
        current = self.store.latest_weather("dl-bmt", "CURRENT")
        for start, end, polled in (
            ("2026-12-05T00:00:00Z", "2026-12-06T03:00:00Z", "2026-12-06T02:50:00Z"),
            ("2026-12-06T03:01:00Z", "2026-12-12T23:00:00Z", "2026-12-06T02:50:00Z"),
            ("2026-12-05T00:00:00Z", "2026-12-12T23:00:00Z", "2026-12-05T22:59:00Z"),
        ):
            with self.subTest(start=start, end=end, polled=polled):
                forecast = {"validFrom": start, "validTo": end, "isFixture": False}
                self.store.latest_weather = lambda point, kind: current if kind == "CURRENT" else forecast
                self.store.health = lambda point, kind: {
                    "lastSuccessAt": "2026-12-06T02:50:00Z" if kind == "CURRENT" else polled,
                    "isFixture": False,
                }
                self.worker.handle(event("DIGEST", payload={"summary": "Khung giờ tham khảo"}))
                self.assertEqual(self.sent, [])

    def test_digest_rejects_stale_current_observation_despite_recent_poll(self):
        self.store.latest_insight["weatherRegionId"] = "dl-bmt"
        self.store.latest_weather = lambda *args: {"validTime": "2026-12-06T01:00:00Z", "isFixture": False}
        self.worker.handle(event("DIGEST", payload={"summary": "Khung giờ tham khảo"}))
        self.assertEqual(self.sent, [])

    def test_event_that_expires_during_rate_slot_acquisition_is_not_sent(self):
        times = [NOW]
        self.worker.clock = lambda: times[-1]

        def slot(now):
            times.append(datetime(2026, 12, 6, 4, tzinfo=timezone.utc))
            return True

        self.store.send_slot = slot
        self.worker.handle(event())
        self.assertEqual(self.sent, [])

    def test_ses_throttle_retries_failed_recipient_and_skips_completed_one(self):
        self.store.recipients.append({**self.store.recipients[0], "SK": "SUB#two", "email": "two@example.com"})
        base = self.send

        def send(email, subject, body):
            if email == "two@example.com" and self.next_error:
                return base(email, subject, body)
            self.sent.append((email, subject, body))
            return "ses-id"

        self.worker.send = send
        self.next_error = "RETRYABLE"
        result = self.worker.handle(event())
        self.assertEqual(result, {"batchItemFailures": [{"itemIdentifier": "msg"}]})
        self.assertEqual(self.store.deliveries["event-2", "SUB#two"], "RETRYABLE")
        self.worker.handle(event())
        self.assertEqual([item[0] for item in self.sent], ["one@example.com", "two@example.com"])

    def test_ambiguous_and_interrupted_sends_are_not_retried(self):
        self.next_error = "UNKNOWN"
        self.worker.handle(event())
        self.worker.handle(event())
        self.store.deliveries["event-3", "SUB#one"] = "SENDING"
        self.worker.handle(event(eventId="event-3"))
        self.assertEqual(self.sent, [])
        self.assertEqual(self.store.deliveries["event-2", "SUB#one"], "UNKNOWN")

    def test_expired_fixture_and_dry_run_never_claim_a_live_delivery(self):
        self.worker.handle(event(expiresAt="2026-12-06T03:00:00Z"))
        self.worker.handle(event(isFixture=True))
        Worker(self.store, self.send, lambda: NOW, mode="dry-run").handle(event())
        self.assertEqual(self.store.deliveries, {})
        self.assertEqual(self.sent, [])

    def test_fixture_send_requires_test_only_recipient(self):
        worker = Worker(self.store, self.send, lambda: NOW, mode="test")
        worker.handle(event(isFixture=True))
        self.store.recipients[0]["isTestRecipient"] = True
        worker.handle(event(isFixture=True))
        self.assertEqual(len(self.sent), 1)

    def test_malformed_message_is_returned_for_dlq(self):
        bad = event(schemaVersion=2)
        self.assertEqual(self.worker.handle(bad), {"batchItemFailures": [{"itemIdentifier": "msg"}]})
