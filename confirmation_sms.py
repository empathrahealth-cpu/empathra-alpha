"""Optional booking confirmation SMS for the approved fictional test workflow."""
import base64
import os
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener


from practice_brand import sms_sender_name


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


def send(config):
    account, service, token, sender, recipient = config
    credentials = base64.b64encode(f"{account}:{token}".encode()).decode()
    message = urlencode({
        "MessagingServiceSid": service, "From": sender, "To": recipient,
        "Body": f"{sms_sender_name()}: Your appointment is confirmed. Reply STOP to opt out or HELP for help.",
    }).encode()
    request = Request(f"https://api.twilio.com/2010-04-01/Accounts/{account}/Messages.json",
                      data=message, headers={"Authorization": f"Basic {credentials}",
                                             "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with build_opener(NoRedirect()).open(request, timeout=4) as response:
            return "queued" if response.status == 201 else "unknown"
    except HTTPError as exc:
        with exc:
            return "failed" if 400 <= exc.code < 500 else "unknown"
    except (URLError, TimeoutError):
        return "unknown"
