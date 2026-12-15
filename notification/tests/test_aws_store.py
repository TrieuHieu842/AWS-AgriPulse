import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import boto3
from botocore.exceptions import ReadTimeoutError
from moto import mock_aws

from aws_store import AwsStore, SesSender
from test_worker import NOW, event
from worker import SendError, Worker


def create_table(db, name):
    return db.create_table(TableName=name, BillingMode="PAY_PER_REQUEST",
                           KeySchema=[{"AttributeName": "PK", "KeyType": "HASH"},
                                      {"AttributeName": "SK", "KeyType": "RANGE"}],
                           AttributeDefinitions=[{"AttributeName": "PK", "AttributeType": "S"},
                                                 {"AttributeName": "SK", "AttributeType": "S"}])


@mock_aws
class AwsStoreTests(unittest.TestCase):
    def setUp(self):
        self.db = boto3.resource("dynamodb", region_name="ap-southeast-1")
        self.notify, self.source, self.insights = [create_table(self.db, name) for name in ("notify", "source", "insights")]
        self.store = AwsStore(self.notify, self.source, self.insights)

    def test_concurrent_claim_only_has_one_winner_and_rejects_wrong_token(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            tokens = list(pool.map(lambda _: self.store.claim("ev", "SUB#one", NOW, NOW + timedelta(hours=1)), range(8)))
        winner, = [token for token in tokens if token]
        self.assertFalse(self.store.finish("ev", "SUB#one", "SENT", NOW, "wrong", "ms"))
        self.assertTrue(self.store.finish("ev", "SUB#one", "SENT", NOW, winner, "ms"))
        self.assertFalse(self.store.claim("ev", "SUB#one", NOW, NOW + timedelta(hours=1)))

    def test_price_lookup_ignores_old_rows_and_fixture_mismatch(self):
        for day, value in (("04", 90_000), ("05", 99_000), ("06", 100_000)):
            self.source.put_item(Item={"PK": "PRICE#dak-lak#robusta", "SK": f"DATE#2026-12-{day}",
                                       "priceVndPerKg": value, "isFixture": False})
        self.assertEqual(self.store.price_pair("dak-lak", "robusta", False),
                         (("2026-12-05", 99_000), ("2026-12-06", 100_000)))
        self.assertIsNone(self.store.price_pair("dak-lak", "robusta", True))

    def test_send_slot_is_shared_between_workers(self):
        another = AwsStore(self.notify, self.source, self.insights)
        self.assertTrue(self.store.send_slot(NOW))
        self.assertFalse(another.send_slot(NOW + timedelta(seconds=1)))
        self.assertTrue(another.send_slot(NOW + timedelta(seconds=2)))

    def test_price_lookup_uses_two_valid_sessions_when_newest_value_is_missing(self):
        for day, value in (("04", 99_000), ("05", 100_000), ("06", None)):
            self.source.put_item(Item={"PK": "PRICE#dak-lak#robusta", "SK": f"DATE#2026-12-{day}",
                                       "priceVndPerKg": value, "isFixture": False})
        self.assertEqual(self.store.price_pair("dak-lak", "robusta", False),
                         (("2026-12-04", 99_000), ("2026-12-05", 100_000)))

    def test_simulated_ses_and_dynamodb_receive_one_real_adapter_call(self):
        for day, value in (("05", 99_000), ("06", 100_000)):
            self.source.put_item(Item={"PK": "PRICE#dak-lak#robusta", "SK": f"DATE#2026-12-{day}",
                                       "priceVndPerKg": value, "isFixture": False})
        self.notify.put_item(Item={"PK": "REGION#dak-lak", "SK": "SUB#one", "active": True, "consent": True,
                                   "email": "one@example.com", "priceSeriesId": "robusta",
                                   "priceThresholdVndPerKg": 100_000, "priceDirection": "ABOVE"})
        ses = boto3.client("ses", region_name="ap-southeast-1")
        ses.verify_email_identity(EmailAddress="sender@example.com")
        worker = Worker(self.store, SesSender(ses, "sender@example.com"), lambda: NOW, mode="live", sleep=lambda _: None)
        self.assertEqual(worker.handle(event()), {"batchItemFailures": []})
        self.assertEqual(worker.handle(event()), {"batchItemFailures": []})
        self.assertEqual(ses.get_send_quota()["SentLast24Hours"], 1)
        delivery = self.notify.get_item(Key={"PK": "EVENT#event-2", "SK": "DELIVERY#one"})["Item"]
        self.assertEqual(delivery["status"], "SENT")
        self.assertTrue(delivery["sesMessageId"])

    def test_timeout_from_ses_is_ambiguous(self):
        class Transport:
            def send_email(self, **kwargs):
                raise ReadTimeoutError(endpoint_url="https://example.com")

        with self.assertRaises(SendError) as raised:
            SesSender(Transport(), "sender@example.com")("one@example.com", "Test", "Body")
        self.assertEqual(raised.exception.state, "UNKNOWN")
