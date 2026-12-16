"""The dashboard uses Basic authentication and action-bound HMAC, not proxy Origin."""
import inspect
import unittest

import server
import review_queue
from unittest.mock import patch


class ReviewSecurityTests(unittest.TestCase):
    def test_proxy_origin_does_not_block_authenticated_post(self):
        handler_code = inspect.getsource(server.Handler.do_POST)
        self.assertNotIn("Invalid request origin", handler_code)
        self.assertNotIn("valid_review_origin(", handler_code)
        self.assertIn("self.authenticated()", handler_code)
        self.assertIn("process_action(route, fields)", handler_code)

    def test_action_specific_token_protects_approval(self):
        with patch.dict("os.environ", {"SDR_ADMIN_PASSWORD": "test-pass"}, clear=False):
            token = review_queue.csrf_token("approve", "a@example.com")
            self.assertTrue(review_queue.verify_csrf(token, "approve", "a@example.com"))
            self.assertFalse(review_queue.verify_csrf(token, "suppress", "a@example.com"))
            self.assertFalse(review_queue.verify_csrf(token, "approve", "b@example.com"))

    def test_unverified_manual_approval_rejected(self):
        with patch.dict("os.environ", {"SDR_ADMIN_PASSWORD": "test-pass"}, clear=False):
            token = review_queue.csrf_token("approve", "a@example.com")
            with self.assertRaises(PermissionError):
                review_queue.process_action("/review/approve", {
                    "csrf": token, "email": "a@example.com",
                })


if __name__ == "__main__":
    unittest.main()
