import os
import sys
import unittest
from io import BytesIO

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import delivery
import suppression


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.config = {
            "SDR_TEST_RECIPIENT": "dm41fan@gmail.com",
            "SEND_ENABLED": "false",
            "SDR_TEST_SEND_ENABLED": "false",
            "RESEND_API_KEY": "fake-test-key",
            "RESEND_FROM": "Anthony Clark | Empathra <sales@empathra.ai>",
            "BUSINESS_POSTAL_ADDRESS": "565 Level Creek Rd Suite A, Sugar Hill, GA 30518",
        }

    def test_no_automatic_send(self):
        with self.assertRaises(delivery.DeliveryNotConfigured):
            delivery.build_test_request("dm41fan@gmail.com", environ=self.config)

    def test_reject_any_other_recipient(self):
        self.config["SDR_TEST_SEND_ENABLED"] = "true"
        with self.assertRaises(delivery.DeliveryNotConfigured):
            delivery.build_test_request("stranger@example.com", environ=self.config)

    def test_reject_without_key(self):
        self.config["SDR_TEST_SEND_ENABLED"] = "true"
        self.config.pop("RESEND_API_KEY")
        with self.assertRaises(delivery.DeliveryNotConfigured):
            delivery.build_test_request("dm41fan@gmail.com", environ=self.config)

    def test_allow_only_explicit_test(self):
        self.config["SDR_TEST_SEND_ENABLED"] = "true"
        url, key, payload = delivery.build_test_request("dm41fan@gmail.com", environ=self.config)
        self.assertEqual(url, "https://api.resend.com/emails")
        self.assertEqual(payload["to"], ["dm41fan@gmail.com"])
        self.assertEqual(payload["reply_to"], "sales@empathra.ai")

    def test_reject_production_while_testing(self):
        self.config["SDR_TEST_SEND_ENABLED"] = "true"
        self.config["SEND_ENABLED"] = "true"
        with self.assertRaises(delivery.DeliveryNotConfigured):
            delivery.build_test_request("dm41fan@gmail.com", environ=self.config)


class SuppressionTests(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(suppression.normalize("  TEST@EXAMPLE.COM "), "test@example.com")
        with self.assertRaises(ValueError):
            suppression.normalize("bad-address")

    def test_invalid_reason(self):
        with self.assertRaises(ValueError):
            suppression.suppress(None, "person@example.com", "irrelevant")


if __name__ == "__main__":
    unittest.main()
