"""HTTPS transactional email adapter for Render Free.

No email is sent unless an external caller explicitly calls send_test(), all
guards pass, and the sending domain is verified with the provider.
Never include this module in an exposed unauthenticated HTTP endpoint.
"""
import json
import os
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

API_URL = "https://api.resend.com/emails"


class DeliveryNotConfigured(RuntimeError):
    pass


def build_test_request(recipient, *, environ=None):
    cfg = os.environ if environ is None else environ
    expected = cfg.get("SDR_TEST_RECIPIENT", "").strip().lower()
    if not expected or recipient.strip().lower() != expected:
        raise DeliveryNotConfigured("Recipient not the single approved test address")
    if cfg.get("SDR_TEST_SEND_ENABLED", "false").lower() != "true":
        raise DeliveryNotConfigured("Test delivery disabled")
    if cfg.get("SEND_ENABLED", "false").lower() == "true":
        raise DeliveryNotConfigured("Production sending must stay disabled during tests")
    api_key = cfg.get("RESEND_API_KEY", "")
    if not api_key:
        raise DeliveryNotConfigured("RESEND_API_KEY is not configured")
    sender = cfg.get("RESEND_FROM", "").strip()
    if not sender or not sender.lower().endswith("<sales@empathra.ai>"):
        raise DeliveryNotConfigured("Verified sender must be sales@empathra.ai")
    address = cfg.get("BUSINESS_POSTAL_ADDRESS", "").strip()
    if not address:
        raise DeliveryNotConfigured("Business mailing address required")
    payload = {
        "from": sender,
        "to": [expected],
        "reply_to": "sales@empathra.ai",
        "subject": "Empathra SDR — authorized delivery test",
        "text": "This is a delivery test for the Empathra Founding 20 SDR.\n"
                "Reply to this message from your Gmail mailbox to check the Namecheap inbox.\n\n"
                "Anthony Clark | Empathra Health\n" + address + "\n"
                "No sales outreach has been activated.\n",
    }
    return API_URL, api_key, payload


def send_test(recipient, *, environ=None, opener=urlopen):
    url, key, payload = build_test_request(recipient, environ=environ)
    request = Request(
        url, data=json.dumps(payload).encode("utf-8"), method="POST",
        headers={"Authorization": "Bearer " + key,
                 "Content-Type": "application/json",
                 "Idempotency-Key": "empathra-sdr-personal-test-v1"},
    )
    try:
        with opener(request, timeout=12) as response:
            result = json.loads(response.read().decode("utf-8"))
            if "id" not in result:
                raise RuntimeError("Provider did not return a delivery identifier")
            return result["id"]
    except HTTPError as exc:
        raise RuntimeError("Email API rejected test request (HTTP %s)" % exc.code) from None
    except URLError:
        raise RuntimeError("Email API connection failed") from None
