"""Optional booking confirmation SMS for the approved fictional test workflow."""
import base64
import json
import logging
import os
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener


from practice_brand import practice_name

LOG = logging.getLogger(__name__)


def settings():
    account = os.environ.get("TWILIO_ACCOUNT_SID", "")
    service = os.environ.get("TWILIO_MESSAGING_SERVICE_SID", "")
    token = os.environ.get("TWILIO_AUTH_TOKEN", "")
    sender = os.environ.get("EMPATHRA_TWILIO_NUMBER", "")
    recipient = os.environ.get("EMPATHRA_TEST_CALLER", "")
    if (os.environ.get("EMPATHRA_CONFIRMATION_SMS_ENABLED") == "1"
            and os.environ.get("EMPATHRA_SMS_ENABLED") == "1"
            and re.fullmatch(r"AC[0-9a-fA-F]{32}", account)
            and re.fullmatch(r"MG[0-9a-fA-F]{32}", service)
            and re.fullmatch(r"\+[1-9][0-9]{7,14}", sender)
            and re.fullmatch(r"\+[1-9][0-9]{7,14}", recipient) and token):
        return account, service, token, sender, recipient
    return None


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def send(config, *, receipt=None):
    account, service, token, sender, recipient = config
    credentials = base64.b64encode(f"{account}:{token}".encode()).decode()
    body = f"{practice_name()}: Your demo appointment is confirmed."
    if receipt:
        amount = receipt["amount_cents"] / 100
        body += f' Test deposit ${amount:.2f}, receipt {receipt["receipt"]}. No money moved.'
    body += " Reply STOP to opt out or HELP for help."
    message = urlencode({
        "MessagingServiceSid": service, "From": sender, "To": recipient,
        "Body": body,
    }).encode()
    request = Request(f"https://api.twilio.com/2010-04-01/Accounts/{account}/Messages.json",
                      data=message, headers={"Authorization": f"Basic {credentials}",
                                             "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with build_opener(NoRedirect()).open(request, timeout=4) as response:
            if response.status != 201:
                return "unknown"
            sid = response_fields(response).get("sid")
            if isinstance(sid, str) and re.fullmatch(r"SM[0-9a-fA-F]{32}", sid):
                LOG.info("Confirmation SMS accepted by Twilio: %s", sid)
            return "queued"
    except HTTPError as exc:
        with exc:
            code = response_fields(exc).get("code")
            LOG.warning("Twilio confirmation SMS rejected: HTTP %d, error %s",
                        exc.code, code if isinstance(code, int) else "unavailable")
            return "failed" if 400 <= exc.code < 500 else "unknown"
    except (URLError, TimeoutError):
        LOG.warning("Twilio confirmation SMS outcome unknown")
        return "unknown"


def response_fields(response):
    try:
        data = json.loads(response.read(8192))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}
