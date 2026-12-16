"""One-time campaign must never run without explicit gate or repeat on restart."""
import os
import sys
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import postgres_sdr
import one_time_outreach


class OneTimeOutreachTests(unittest.TestCase):
    def test_feature_flag_defaults_off(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(one_time_outreach.launch_once(), "disabled")

    def test_explicit_sender_rejects_without_gate(self):
        with patch.object(postgres_sdr, "require_send_configuration"):
            with patch.dict(os.environ, {}, clear=True):
                with self.assertRaisesRegex(RuntimeError, "not explicitly enabled"):
                    postgres_sdr.send_approved(
                        batch_limit=20, person_only=False, explicit_launch=True)

    def test_normal_sender_rejects_expanded_scope(self):
        with patch.object(postgres_sdr, "require_send_configuration"):
            with self.assertRaisesRegex(RuntimeError, "requires the one-time authorization"):
                postgres_sdr.send_approved(batch_limit=20, person_only=False)

    def test_durable_marker_skips_relaunch(self):
        cursor = Mock()
        cursor.fetchone.return_value = None
        conn = Mock()
        conn.cursor.return_value.__enter__ = Mock(return_value=cursor)
        conn.cursor.return_value.__exit__ = Mock(return_value=False)
        conn.__enter__ = Mock(return_value=conn)
        conn.__exit__ = Mock(return_value=False)
        with patch.dict(os.environ, {
            "SDR_ONE_TIME_FULL_BATCH_20261216": "true",
            "SEND_ENABLED": "true"
        }), patch.object(one_time_outreach, "connection", return_value=conn), \
             patch.object(one_time_outreach, "send_approved") as sender:
            self.assertEqual(one_time_outreach.launch_once(), "already_started")
            sender.assert_not_called()


if __name__ == "__main__":
    unittest.main()
