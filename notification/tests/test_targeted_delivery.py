import unittest
from unittest.mock import Mock

from botocore.exceptions import ClientError
from aws_store import SesSender
from test_worker import NOW, Store, event
from worker import Worker, SendError


class DeliveryTests(unittest.TestCase):
    def test_targeted_send_does_not_fan_out_or_repeat(self):
        store = Store()
        store.recipients.append(dict(store.recipients[0], SK="SUB#two", email="two@example.com"))
        send = Mock(return_value="id")
        worker = Worker(store, send, lambda: NOW, mode="live")
        for key in ("missing", "two", "two"):
            worker.handle(event(targetSubscriptionId=key))
        send.assert_called_once()
        self.assertEqual(send.call_args.args[0], "two@example.com")

    def test_access_denied_logs_resource_without_addresses(self):
        client = Mock()
        client.send_email.side_effect = ClientError(
            {"Error": {"Code": "AccessDenied", "Message": "identity/one@example.com"},
             "ResponseMetadata": {"HTTPStatusCode": 403, "RequestId": "abc"}}, "SendEmail")
        with self.assertLogs("aws_store", level="ERROR") as logs, self.assertRaises(SendError) as caught:
            SesSender(client, "sender@example.com")("one@example.com", "Title", "Body")
        self.assertEqual(caught.exception.state, "FAILED")
        self.assertIn("resource=recipient", logs.output[0])
        self.assertNotIn("@", logs.output[0])
