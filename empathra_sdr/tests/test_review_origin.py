import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from server import valid_review_origin


class RenderReviewOriginTests(unittest.TestCase):
    def test_public_render_origin_is_allowed(self):
        self.assertTrue(valid_review_origin("https://empathra-sdr.onrender.com"))

    def test_bad_origin_is_denied(self):
        self.assertFalse(valid_review_origin("https://evil.example"))
        self.assertFalse(valid_review_origin("https://empathra-sdr.onrender.com.evil.example"))
        self.assertFalse(valid_review_origin("http://empathra-sdr.onrender.com"))
        self.assertFalse(valid_review_origin("null"))

    def test_custom_domain_must_be_explicit_and_https(self):
        with patch.dict(os.environ, {"SDR_PUBLIC_ORIGIN": "https://sdr.empathra.ai"}):
            self.assertTrue(valid_review_origin("https://sdr.empathra.ai"))
            self.assertFalse(valid_review_origin("https://other.empathra.ai"))
        with patch.dict(os.environ, {"SDR_PUBLIC_ORIGIN": "http://evil.example"}):
            self.assertFalse(valid_review_origin("http://evil.example"))

    def test_missing_origin_keeps_hmac_and_basic_controls(self):
        self.assertTrue(valid_review_origin(""))


if __name__ == "__main__":
    unittest.main()
