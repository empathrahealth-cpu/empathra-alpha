"""Regression: dashboard dict_row and startup tuple_row must agree."""
import os
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from suppression import is_suppressed


def make_connection(row):
    cur = Mock()
    cur.fetchone.return_value = row
    conn = Mock()
    conn.cursor.return_value.__enter__ = Mock(return_value=cur)
    conn.cursor.return_value.__exit__ = Mock(return_value=False)
    return conn


class SuppressionRowFormatsTest(unittest.TestCase):
    def test_unsuppressed_dict_row_allows_review(self):
        self.assertFalse(is_suppressed(make_connection({"exists": False}), "person@example.org"))

    def test_suppressed_dict_row_stays_blocked(self):
        self.assertTrue(is_suppressed(make_connection({"exists": True}), "person@example.org"))

    def test_tuple_row_compatibility(self):
        self.assertFalse(is_suppressed(make_connection((False,)), "person@example.org"))
        self.assertTrue(is_suppressed(make_connection((True,)), "person@example.org"))

    def test_missing_row_fails_closed(self):
        with self.assertRaises(RuntimeError):
            is_suppressed(make_connection(None), "person@example.org")


if __name__ == "__main__":
    unittest.main()
