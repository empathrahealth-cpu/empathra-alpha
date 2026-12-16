"""Archiving SMTP accepted email creates no additional outbound delivery."""
import os
import sys
import unittest
from email.message import EmailMessage
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from sent_archive import save_sent_copy
import postgres_sdr


def sample_message():
    msg = EmailMessage()
    msg["From"] = "sales@empathra.ai"
    msg["To"] = "test@example.org"
    msg["Subject"] = "Test"
    msg["Message-ID"] = "<example@empathra.ai>"
    msg.set_content("Hello")
    return msg


class ArchiveTests(unittest.TestCase):
    def test_append_same_mime_into_sent(self):
        client = MagicMock()
        client.list.return_value = ("OK", [b'(\\HasNoChildren) "/" "INBOX"', b'(\\HasNoChildren) "/" "Sent"'])
        client.append.return_value = ("OK", [b"APPEND completed"])
        service = MagicMock()
        service.return_value.__enter__.return_value = client
        msg = sample_message()
        with patch.dict(os.environ, {
            "IMAP_AUTH_USER": "sales@empathra.ai",
            "IMAP_PASSWORD": "placeholder",
            "IMAP_HOST": "mail.privateemail.com",
            "IMAP_PORT": "993",
        }):
            self.assertTrue(save_sent_copy(msg, imap_factory=service))
        client.append.assert_called_once_with("Sent", r"(\Seen)", None, msg.as_bytes())
        client.login.assert_called_once_with("sales@empathra.ai", "placeholder")

    def test_no_wrong_folder_fallback(self):
        client = MagicMock()
        client.list.return_value = ("OK", [b'(\\HasNoChildren) "/" "INBOX"'])
        service = MagicMock()
        service.return_value.__enter__.return_value = client
        with patch.dict(os.environ, {"IMAP_AUTH_USER":"sales@empathra.ai", "IMAP_PASSWORD":"placeholder"}):
            with self.assertRaisesRegex(RuntimeError, "Sent folder not found"):
                save_sent_copy(sample_message(), imap_factory=service)
        client.append.assert_not_called()

    def test_rejected_append_is_error(self):
        client = MagicMock()
        client.list.return_value = ("OK", [b'(\\HasNoChildren) "/" "Sent"'])
        client.append.return_value = ("NO", [b"Failed"])
        service = MagicMock()
        service.return_value.__enter__.return_value = client
        with patch.dict(os.environ, {"IMAP_AUTH_USER":"sales@empathra.ai", "IMAP_PASSWORD":"placeholder"}):
            with self.assertRaisesRegex(RuntimeError, "archival was rejected"):
                save_sent_copy(sample_message(), imap_factory=service)

    def test_sender_records_sent_before_archive(self):
        import inspect
        code = inspect.getsource(postgres_sdr.send_approved)
        self.assertLess(code.index("INSERT INTO activity(email,action,detail) VALUES (%s,'sent'"),
                        code.index("save_sent_copy(msg)"))
        self.assertIn("No email will be retried automatically", code)

    def test_no_sending_inside_archive_function(self):
        import inspect
        code = inspect.getsource(save_sent_copy)
        self.assertNotIn("send_message", code)
        self.assertNotIn("SMTP", code)


if __name__ == "__main__":
    unittest.main()
