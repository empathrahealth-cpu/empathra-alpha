import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import sdr


class SDRTests(unittest.TestCase):
    def test_email(self):
        self.assertTrue(sdr.valid_email("team@example.com"))
        self.assertFalse(sdr.valid_email("team@"))
    def test_message(self):
        p = {"contact_name": "Practice team", "personalization": "I noticed your local counseling practice."}
        subject, body = sdr.mail_content(p, "123 Example Street, Testville, GA 30000")
        self.assertIn("Founding 20", subject)
        self.assertIn("opt out", body)
    def test_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = sdr.DB_PATH
            sdr.DB_PATH = os.path.join(tmp, "test.db")
            try:
                os.environ.pop("SEND_ENABLED", None)
                with self.assertRaises(RuntimeError):
                    sdr.run(dry_run=False)
            finally:
                sdr.DB_PATH = old


if __name__ == "__main__":
    unittest.main()
