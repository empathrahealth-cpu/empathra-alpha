"""Manual Namecheap test: send to the single approved Gmail address, then inspect replies.

Runs only when directly invoked from the Render Shell. Never triggered by the
dashboard or the 8AM prospect-research automation.
"""
import argparse
import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import make_msgid

import psycopg
from inbox import check_inbox
from suppression import is_suppressed
from signature import text_signature


def require_configuration():
    expected = os.environ.get("SDR_TEST_RECIPIENT", "").strip().lower()
    if expected != "dm41fan@gmail.com":
        raise RuntimeError("Unexpected test recipient")
    if os.environ.get("SEND_ENABLED", "false").lower() != "false":
        raise RuntimeError("Production sending must be disabled")
    if not os.environ.get("DATABASE_URL"):
        raise RuntimeError("DATABASE_URL missing")
    return expected


def send_test(send_func=None):
    address = require_configuration()
    if os.environ.get("SDR_TEST_SEND_ENABLED", "false").lower() != "true":
        raise RuntimeError("Explicit test sending switch not enabled")
    user = os.environ.get("SMTP_USER", "").strip().lower()
    auth_user = os.environ.get("SMTP_AUTH_USER", user).strip().lower()
    password = os.environ.get("SMTP_PASSWORD", "")
    if user != "sales@empathra.ai" or not password:
        raise RuntimeError("SMTP_USER and SMTP_PASSWORD must be configured")
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=5) as conn:
        if is_suppressed(conn, address):
            raise RuntimeError("Test recipient already suppressed; refuse to send")
    address_footer = os.environ.get("BUSINESS_POSTAL_ADDRESS", "").strip()
    if not address_footer:
        raise RuntimeError("Business address not configured")
    message = EmailMessage()
    message["From"] = f"Empathra SDR Test <{user}>"
    message["To"] = address
    message["Subject"] = "Empathra SDR | Namecheap connection test"
    message["Message-ID"] = make_msgid(domain="empathra.ai")
    message["Reply-To"] = user
    message.set_content(
        "This is the authorized Empathra SDR test email.\n\n"
        "Please reply with INTERESTED. The test system should record your reply "
        "and prevent any subsequent outreach to your address.\n\n"
        + text_signature()
    )
    if send_func is not None:
        send_func(message)
        return "mocked"
    with smtplib.SMTP_SSL(os.environ.get("SMTP_HOST", "mail.privateemail.com"),
                          int(os.environ.get("SMTP_PORT", "465")),
                          context=ssl.create_default_context(), timeout=15) as server:
        server.login(auth_user, password)
        server.send_message(message)
    return "sent"


def check_reply():
    address = require_configuration()
    if not os.environ.get("IMAP_PASSWORD"):
        raise RuntimeError("IMAP_PASSWORD is not configured")
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=5) as conn:
        count = check_inbox(conn)
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=5) as conn:
        stopped = is_suppressed(conn, address)
    return {"new_suppressions": count, "gmail_test_address_suppressed": stopped}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("send", "check-reply", "status"))
    args = parser.parse_args()
    if args.command == "send":
        print(send_test())
    elif args.command == "check-reply":
        print(check_reply())
    else:
        target = require_configuration()
        with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=5) as conn:
            print({
                "test_recipient": target,
                "test_send_enabled": os.environ.get("SDR_TEST_SEND_ENABLED", "false"),
                "production_send_enabled": os.environ.get("SEND_ENABLED", "false"),
                "test_recipient_suppressed": is_suppressed(conn, target),
            })


if __name__ == "__main__":
    main()
