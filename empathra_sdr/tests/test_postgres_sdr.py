import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import postgres_sdr


VALID = {
    "practice_name": "Sample Counseling Practice",
    "email": "hello@example.org",
    "website": "https://example.org",
    "source_url": "https://example.org/team",
    "contact_name": "Practice team",
    "personalization": "I read your public practice website.",
    "business_phone": "555-555-0100",
    "county": "Gwinnett",
}


class PersistentSDRGuards(unittest.TestCase):
    def test_prospect_is_valid(self):
        self.assertEqual(postgres_sdr.validate(VALID)["email"], "hello@example.org")

    def test_rejects_incomplete_prospect(self):
        row = dict(VALID)
        row["source_url"] = ""
        with self.assertRaises(ValueError):
            postgres_sdr.validate(row)

    def test_rejects_nonpublic_source(self):
        row = dict(VALID)
        row["source_url"] = "http://example.org"
        with self.assertRaises(ValueError):
            postgres_sdr.validate(row)

    def test_rejects_bad_county(self):
        row = dict(VALID)
        row["county"] = "Bibb"
        with self.assertRaises(ValueError):
            postgres_sdr.validate(row)

    def test_rejects_embedded_credentials(self):
        row = dict(VALID)
        row["source_url"] = "https://secret:password@example.org"
        with self.assertRaises(ValueError):
            postgres_sdr.validate(row)

    def test_sending_off_by_default(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "Campaign sending disabled"):
                postgres_sdr.send_approved()

    def test_imap_required_for_send(self):
        with patch.dict(os.environ, {"SEND_ENABLED": "true"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "Reply scanning required"):
                postgres_sdr.send_approved()

    def test_postgres_required(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "PostgreSQL"):
                postgres_sdr.connection()


if __name__ == "__main__":
    unittest.main()
