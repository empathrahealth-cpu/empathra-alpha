import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import review_queue
import server


class ReviewQueueTests(unittest.TestCase):
    def test_action_scoped_csrf(self):
        with patch.dict(os.environ, {"SDR_ADMIN_PASSWORD": "test-secret"}, clear=True):
            token = review_queue.csrf_token("approve", "hello@example.org")
            self.assertTrue(review_queue.verify_csrf(token, "approve", "hello@example.org"))
            self.assertFalse(review_queue.verify_csrf(token, "suppress", "hello@example.org"))
            self.assertFalse(review_queue.verify_csrf(token, "approve", "else@example.org"))
            self.assertFalse(review_queue.verify_csrf("", "approve", "hello@example.org"))

    def test_import_requires_valid_csrf(self):
        with patch.dict(os.environ, {"SDR_ADMIN_PASSWORD": "test-secret"}, clear=True):
            with self.assertRaises(PermissionError):
                review_queue.process_action("/review/import", {"csrf": "bad", "research": "[]"})

    def test_approved_requires_manual_checkbox(self):
        with patch.dict(os.environ, {"SDR_ADMIN_PASSWORD": "test-secret"}, clear=True):
            token = review_queue.csrf_token("approve", "person@example.org")
            with self.assertRaisesRegex(PermissionError, "checkbox"):
                review_queue.process_action("/review/approve",
                    {"csrf": token, "email": "person@example.org"})

    def test_import_calls_validating_persistent_importer(self):
        with patch.dict(os.environ, {"SDR_ADMIN_PASSWORD": "test-secret"}, clear=True):
            token = review_queue.csrf_token("import")
            with patch.object(review_queue, "import_records", return_value=2) as importer:
                result = review_queue.process_action("/review/import",
                    {"csrf": token, "research": '[{"practice_name":"A"}]'})
                self.assertIn("2 new unapproved", result)
                importer.assert_called_once()

    def test_rejects_duplicate_form_values(self):
        with self.assertRaises(ValueError):
            review_queue.parse_body(b"email=a&email=b")

    def test_rejects_large_import(self):
        with self.assertRaises(ValueError):
            review_queue.parse_body(b"x" * (review_queue.MAX_BODY + 1))

    def test_escaping_source_and_contact(self):
        with patch.dict(os.environ, {"SDR_ADMIN_PASSWORD": "test-secret"}, clear=True):
            form = review_queue.action_form("approve", 'bad"><script>', "Approve")
            self.assertNotIn('value="bad"><script>', form)
            self.assertIn("&quot;", form)
            self.assertIn('name="confirmed"', form)

    def test_dashboard_includes_review_interface(self):
        with patch.dict(os.environ, {"SDR_ADMIN_PASSWORD": "test-secret"}, clear=True):
            with patch.object(server, "load_metrics",
                return_value=({"prospects":1,"approved":0,"suppressed":0,
                               "sent":0,"replies":0,"founding":"—","demos":"—"},
                    [("Practice", "hello@example.org", "Gwinnett", False, False,
                      "https://example.org","https://example.org/team",
                      "Publicly listed counseling services", "Practice team")], "Connected")):
                content = server.page()
                self.assertIn("Import verified practices", content)
                self.assertIn("Verify source", content)
                self.assertIn("/review/approve", content)
                self.assertIn("/review/suppress", content)
                self.assertIn("Outbound sending OFF", content)


if __name__ == "__main__":
    unittest.main()
