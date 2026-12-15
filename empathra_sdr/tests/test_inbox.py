import os
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import inbox


class ReplyTests(unittest.TestCase):
    def test_refuses_scan_without_explicit_enable(self):
        with patch.dict(os.environ, {"SDR_IMAP_CHECK_ENABLED": "false"}):
            with self.assertRaises(RuntimeError):
                inbox.check_inbox(None)

    def test_suppresses_known_reply(self):
        conn = MagicMock()
        with patch.object(inbox, "authorized_contact", return_value=True):
            with patch.object(inbox, "is_suppressed", return_value=False):
                with patch.object(inbox, "suppress") as suppress:
                    self.assertTrue(inbox.process_sender(conn, "Jane <TEST@EXAMPLE.COM>"))
                    suppress.assert_called_once_with(conn, "test@example.com", "reply")

    def test_ignores_unknown_sender(self):
        conn = MagicMock()
        with patch.object(inbox, "authorized_contact", return_value=False):
            with patch.object(inbox, "suppress") as suppress:
                self.assertFalse(inbox.process_sender(conn, "unknown@example.com"))
                suppress.assert_not_called()

    def test_does_not_duplicate_suppression(self):
        conn = MagicMock()
        with patch.object(inbox, "authorized_contact", return_value=True):
            with patch.object(inbox, "is_suppressed", return_value=True):
                with patch.object(inbox, "suppress") as suppress:
                    self.assertFalse(inbox.process_sender(conn, "test@example.com"))
                    suppress.assert_not_called()


if __name__ == "__main__":
    unittest.main()
