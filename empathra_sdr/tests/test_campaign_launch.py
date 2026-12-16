"""An email campaign requires explicit authentication-gated manual launch."""
import os
import sys
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import review_queue
import inbox


class BatchLaunchTests(unittest.TestCase):
    def test_launch_requires_action_bound_token(self):
        with patch.dict(os.environ, {"SDR_ADMIN_PASSWORD": "test-password"}):
            with self.assertRaises(PermissionError):
                review_queue.process_action("/review/send", {
                    "csrf": review_queue.csrf_token("approve"), "confirmed": "yes"
                })

    def test_launch_requires_checkbox(self):
        with patch.dict(os.environ, {"SDR_ADMIN_PASSWORD": "test-password"}):
            with self.assertRaises(PermissionError):
                review_queue.process_action("/review/send", {
                    "csrf": review_queue.csrf_token("send")
                })

    def test_launch_invokes_guarded_sender_once(self):
        with patch.dict(os.environ, {"SDR_ADMIN_PASSWORD": "test-password"}):
            with patch.object(review_queue, "send_approved", return_value=["a@example.org","b@example.org"]) as sender:
                message = review_queue.process_action("/review/send", {
                    "csrf": review_queue.csrf_token("send"), "confirmed": "yes"
                })
                self.assertIn("SMTP accepted 2", message)
                sender.assert_called_once()

    def test_no_auto_send_when_rendering(self):
        with patch.dict(os.environ, {"SDR_ADMIN_PASSWORD": "test-password"}):
            with patch.object(review_queue, "dry_run", return_value=[{
                "practice_name":"Example practice", "email":"hello@example.org"
            }]), patch.object(review_queue, "send_approved") as sender:
                form = review_queue.launch_form()
                self.assertIn('action="/review/send"', form)
                self.assertIn("Example practice", form)
                sender.assert_not_called()

    def test_imap_contact_check_accepts_dict_row(self):
        cursor = Mock()
        cursor.fetchone.return_value = {"exists": True}
        conn = Mock()
        conn.cursor.return_value.__enter__ = Mock(return_value=cursor)
        conn.cursor.return_value.__exit__ = Mock(return_value=False)
        with patch.dict(os.environ, {"SDR_TEST_RECIPIENT":""}):
            self.assertTrue(inbox.authorized_contact(conn, "hello@example.org"))

    def test_imap_contact_check_rejects_unlisted(self):
        cursor = Mock()
        cursor.fetchone.return_value = {"exists": False}
        conn = Mock()
        conn.cursor.return_value.__enter__ = Mock(return_value=cursor)
        conn.cursor.return_value.__exit__ = Mock(return_value=False)
        with patch.dict(os.environ, {"SDR_TEST_RECIPIENT":""}):
            self.assertFalse(inbox.authorized_contact(conn, "other@example.org"))


if __name__ == "__main__":
    unittest.main()
