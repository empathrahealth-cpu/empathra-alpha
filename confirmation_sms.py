"""Optional booking confirmation SMS for the approved fictional test workflow."""
import base64
import json
import logging
import os
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


from practice_brand import practice_name

LOG = logging.getLogger(__name__)


def public_origin():
    url = urlsplit(os.environ.get("EMPATHRA_TWILIO_VOICE_URL", ""))
    if url.scheme == "https" and url.hostname and not url.username and not url.password:
        return "https://" + url.netloc
    return None


def message_settings(recipient):
    account = os.environ.get("TWILIO_ACCOUNT_SID", "")
    service = os.environ.get("TWILIO_MESSAGING_SERVICE_SID", "")
    token = os.environ.get("TWILIO_AUTH_TOKEN", "")
    sender = os.environ.get("EMPATHRA_TWILIO_NUMBER", "")
    if (os.environ.get("EMPATHRA_SMS_ENABLED") == "1"
            and re.fullmatch(r"AC[0-9a-fA-F]{32}", account)
            and re.fullmatch(r"MG[0-9a-fA-F]{32}", service)
            and re.fullmatch(r"\+[1-9][0-9]{7,14}", sender)
            and re.fullmatch(r"\+[1-9][0-9]{7,14}", recipient) and token and public_origin()):
        return account, service, token, sender, recipient
    return None


def demo_callers():
    values = [os.environ.get("EMPATHRA_TEST_CALLER", "")]
    values.extend(os.environ.get("EMPATHRA_ADDITIONAL_TEST_CALLERS", "").split(","))
    return {number for number in map(str.strip, values) if re.fullmatch(r"\+[1-9][0-9]{7,14}", number)}


def demo_caller(recorded_number):
    # Calls recorded before the allowlist was added could only come from the original test phone.
    number = recorded_number if recorded_number is not None else os.environ.get("EMPATHRA_TEST_CALLER", "").strip()
    return number if number in demo_callers() else ""


def settings(recipient=None):
    if os.environ.get("EMPATHRA_CONFIRMATION_SMS_ENABLED") == "1":
        return message_settings(demo_caller(recipient))
    return None


def therapist_settings(provider=None, *, assigned_only=False):
    if len(os.environ.get("EMPATHRA_PRACTICE_ACCESS_KEY", "")) < 24:
        return None
    if provider:
        assigned = os.environ.get(f"EMPATHRA_THERAPIST_ALERT_{provider.upper()}_NUMBER", "")
        if assigned or assigned_only:
            return message_settings(assigned)
    if assigned_only:
        return None
    recipient = os.environ.get("EMPATHRA_THERAPIST_ALERT_NUMBER", "")
    if not recipient and os.environ.get("EMPATHRA_THERAPIST_ALERT_TO_TEST_CALLER") == "1":
        recipient = os.environ.get("EMPATHRA_TEST_CALLER", "")
    return message_settings(recipient)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request_headers(account, token):
    credentials = base64.b64encode(f"{account}:{token}".encode()).decode()
    return {"Authorization": f"Basic {credentials}", "Content-Type": "application/x-www-form-urlencoded"}


def delivery_state(data):
    status = data.get("status")
    if status == "delivered":
        return "delivered"
    if status in {"failed", "undelivered", "canceled"}:
        return "failed"
    return "queued"


def error_code(data):
    code = data.get("error_code")
    return code if type(code) is int else None


def send(config, *, reschedule_url, receipt=None, changed_time=None):
    body = (f"{practice_name()}: Your demo appointment moved to {changed_time}." if changed_time
            else f"{practice_name()}: Your demo appointment is confirmed.")
    if receipt:
        amount = receipt["amount_cents"] / 100
        body += f' Test deposit ${amount:.2f}, receipt {receipt["receipt"]}. No money moved.'
    body += f" Reschedule: {reschedule_url} Reply STOP to opt out or HELP for help."
    return send_message(config, body)


def send_reschedule(config, *, reschedule_url, changed_time, requested=False):
    if requested:
        return send_message(config, (
            f"{practice_name()}: We received your request to change your demo appointment. "
            f"Your current time is still {changed_time}. View request: {reschedule_url} "
            "Reply STOP to opt out or HELP for help."
        ))
    return send(config, reschedule_url=reschedule_url, changed_time=changed_time)


def send_therapist_alert(config, provider):
    link = f"{public_origin()}/provider-review?{urlencode({'provider': provider})}"
    return send_message(config, (
        f"{practice_name()}: A new appointment request needs your review. "
        f"Review and approve: {link} Reply STOP to opt out or HELP for help."
    ))


def send_message(config, body):
    account, service, token, sender, recipient = config
    message = urlencode({
        "MessagingServiceSid": service, "From": sender, "To": recipient,
        "Body": body,
    }).encode()
    request = Request(f"https://api.twilio.com/2010-04-01/Accounts/{account}/Messages.json",
                      data=message, headers=request_headers(account, token))
    try:
        with build_opener(NoRedirect()).open(request, timeout=4) as response:
            if response.status != 201:
                return "unknown", None, None
            data = response_fields(response)
            sid = data.get("sid")
            if isinstance(sid, str) and re.fullmatch(r"SM[0-9a-fA-F]{32}", sid):
                LOG.info("SMS accepted by Twilio: %s", sid)
            else:
                sid = None
            return delivery_state(data), sid, error_code(data)
    except HTTPError as exc:
        with exc:
            code = response_fields(exc).get("code")
            LOG.warning("Twilio SMS rejected: HTTP %d, error %s",
                        exc.code, code if isinstance(code, int) else "unavailable")
            return ("failed" if 400 <= exc.code < 500 else "unknown"), None, code if type(code) is int else None
    except (URLError, TimeoutError):
        LOG.warning("Twilio SMS outcome unknown")
        return "unknown", None, None


def check_delivery(config, sid):
    if not re.fullmatch(r"SM[0-9a-fA-F]{32}", sid):
        return None
    account, _, token, _, _ = config
    request = Request(f"https://api.twilio.com/2010-04-01/Accounts/{account}/Messages/{sid}.json",
                      headers=request_headers(account, token))
    try:
        with build_opener(NoRedirect()).open(request, timeout=4) as response:
            data = response_fields(response)
            if data.get("sid") == sid and isinstance(data.get("status"), str):
                return delivery_state(data), error_code(data)
    except (URLError, TimeoutError):
        return None


def response_fields(response):
    try:
        data = json.loads(response.read(8192))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}
