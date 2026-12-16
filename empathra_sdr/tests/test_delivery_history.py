"""SDR delivery history has evidence-based labels and escapes prospect data."""
import os
import sys
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from delivery_history import delivery_status, render_history, HISTORY_SQL
import server


def event(**kwargs):
    base = {
        "practice_name": "Example Therapy",
        "email": "team@example.org",
        "attempted_at": datetime(2026, 12, 16, 2, 0, tzinfo=timezone.utc),
        "smtp_accepted_at": None, "reply_event_at": None, "bounce_event_at": None,
        "unsubscribe_event_at": None, "suppression_reason": None,
        "suppression_at": None,
    }
    base.update(kwargs)
    return base


class DeliveryHistoryTests(unittest.TestCase):
    def test_attempt_only_is_not_called_sent(self):
        self.assertIn("result unknown", delivery_status(event()))

    def test_smtp_acceptance_is_not_claimed_delivered(self):
        record = event(smtp_accepted_at=datetime.now(timezone.utc))
        self.assertIn("delivery unverified", delivery_status(record))

    def test_replies_and_bounces_from_recorded_suppression(self):
        self.assertEqual(delivery_status(event(suppression_reason="reply")), "Reply recorded")
        self.assertEqual(delivery_status(event(suppression_reason="bounce")), "Bounce recorded")
        self.assertEqual(delivery_status(event(suppression_reason="unsubscribe")), "Opted out")
        self.assertEqual(delivery_status(event(suppression_reason="manual")), "Manually suppressed")

    def test_no_events_message(self):
        self.assertIn("No sending attempts", render_history([]))

    def test_escapes_user_supplied_data(self):
        output = render_history([event(
            practice_name="<script>alert(1)</script>",
            email='bad"><img src=x>'
        )])
        self.assertNotIn("<script>", output)
        self.assertNotIn("<img", output)
        self.assertIn("&lt;script&gt;", output)

    def test_query_references_existing_activity_and_suppressions(self):
        for field in ["'drafted'", "'sent'", "'reply'", "'bounced'", "'unsubscribed'",
                      "FROM activity", "LEFT JOIN suppressions", "LEFT JOIN prospects"]:
            self.assertIn(field, HISTORY_SQL)

    def test_dashboard_displays_history_without_calling_send(self):
        with patch.dict(os.environ, {"SDR_ADMIN_PASSWORD": "test-secret", "SEND_ENABLED": "false"}):
            with patch.object(server, "load_metrics", return_value=(
                {"prospects": 1, "approved": 1, "suppressed": 0, "sent": 1,
                 "replies": 0, "demos": "—", "founding": "—"},
                [], "Connected"
            )), patch.object(server, "load_history", return_value=[
                event(smtp_accepted_at=datetime.now(timezone.utc))
            ]):
                content = server.page()
                self.assertIn("Outreach history", content)
                self.assertIn("Example Therapy", content)
                self.assertIn("delivery unverified", content)
                self.assertIn("Outbound sending OFF", content)


if __name__ == "__main__":
    unittest.main()
