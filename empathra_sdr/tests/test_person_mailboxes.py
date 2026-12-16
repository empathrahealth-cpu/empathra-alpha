"""First outreach batch favors personal-style public business contacts."""
import os
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import postgres_sdr


class PersonMailboxTests(unittest.TestCase):
    def test_exact_known_person_style_addresses(self):
        self.assertEqual(len(postgres_sdr.PERSON_MAILBOXES), 6)
        self.assertEqual(len(set(postgres_sdr.PERSON_MAILBOXES)), 6)
        for address in postgres_sdr.PERSON_MAILBOXES:
            self.assertNotIn(address.split("@")[0], {"info", "admin", "hello", "support", "intake", "thrivegainesville"})

    def test_sql_filters_by_explicit_allowlist_not_fallback(self):
        cur = Mock()
        cur.fetchall.return_value = []
        conn = Mock()
        conn.cursor.return_value.__enter__ = Mock(return_value=cur)
        conn.cursor.return_value.__exit__ = Mock(return_value=False)
        self.assertEqual(postgres_sdr.candidates(conn, 5), [])
        query, params = cur.execute.call_args.args
        self.assertIn("lower(p.email) = ANY(%s)", query)
        self.assertIn("p.approved=true AND p.suppressed=false", query)
        self.assertIn("NOT EXISTS(SELECT 1 FROM suppressions", query)
        self.assertIn("NOT EXISTS(SELECT 1 FROM activity", query)
        self.assertEqual(params[0], True)
        self.assertEqual(params[1], list(postgres_sdr.PERSON_MAILBOXES))
        self.assertEqual(params[2], True)
        self.assertEqual(params[3], list(postgres_sdr.PERSON_MAILBOXES))
        self.assertEqual(params[4], 5)

    def test_top_three_are_known_named_contacts(self):
        self.assertEqual(postgres_sdr.PERSON_MAILBOXES[:3], (
            "danfeldman@gentle-empathy.com",
            "lisa@meyer-counseling.com",
            "cindy@cscounselinggroup.com",
        ))


if __name__ == "__main__":
    unittest.main()
