import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import mailbox_test


class NamecheapTestGuards(unittest.TestCase):
    def test_refuses_missing_explicit_test_switch(self):
        variables = {
            "SDR_TEST_RECIPIENT": "dm41fan@gmail.com",
            "SEND_ENABLED": "false",
            "DATABASE_URL": "postgresql://not-used.invalid/test",
            "SDR_TEST_SEND_ENABLED": "false",
        }
        with patch.dict(os.environ, variables, clear=True):
            with self.assertRaisesRegex(RuntimeError, "Explicit test sending"):
                mailbox_test.send_test(send_func=lambda _: None)

    def test_refuses_production_send_enabled(self):
        variables = {
            "SDR_TEST_RECIPIENT": "dm41fan@gmail.com",
            "SEND_ENABLED": "true",
            "DATABASE_URL": "postgresql://not-used.invalid/test",
            "SDR_TEST_SEND_ENABLED": "true",
        }
        with patch.dict(os.environ, variables, clear=True):
            with self.assertRaisesRegex(RuntimeError, "Production sending"):
                mailbox_test.send_test(send_func=lambda _: None)

    def test_refuses_unexpected_recipient(self):
        variables = {
            "SDR_TEST_RECIPIENT": "random@gmail.com",
            "SEND_ENABLED": "false",
            "DATABASE_URL": "postgresql://not-used.invalid/test",
            "SDR_TEST_SEND_ENABLED": "true",
        }
        with patch.dict(os.environ, variables, clear=True):
            with self.assertRaisesRegex(RuntimeError, "Unexpected test recipient"):
                mailbox_test.send_test(send_func=lambda _: None)


if __name__ == "__main__":
    unittest.main()
