"""Namecheap IMAP -> Postgres suppression, manual/controlled invocation only.

Never store email bodies: an incoming email could contain sensitive health data.
"""
import email
import email.policy
import imaplib
import os
from email.utils import parseaddr
from suppression import is_suppressed, suppress


def authorized_contact(conn, address):
    expected = os.getenv("SDR_TEST_RECIPIENT", "").lower().strip()
    if address == expected and expected:
        return True
    with conn.cursor() as cur:
        cur.execute("SELECT EXISTS(SELECT 1 FROM prospects WHERE lower(email)=%s)", (address,))
        result = cur.fetchone()
        if result is None:
            raise RuntimeError("Contact authorization lookup returned no result")
        if isinstance(result, dict):
            return bool(next(iter(result.values())))
        return bool(result[0])


def process_sender(conn, address):
    """Suppress every reply from a known prospect or test recipient."""
    address = parseaddr(address)[1].strip().lower()
    if not address or not authorized_contact(conn, address):
        return False
    if is_suppressed(conn, address):
        return False
    suppress(conn, address, "reply")
    return True


def check_inbox(conn, imap_factory=imaplib.IMAP4_SSL):
    if os.getenv("SDR_IMAP_CHECK_ENABLED", "false").lower() != "true":
        raise RuntimeError("IMAP reply scan disabled")
    password = os.getenv("IMAP_PASSWORD")
    if not password:
        raise RuntimeError("IMAP_PASSWORD missing")
    username = os.getenv("IMAP_AUTH_USER", os.getenv("IMAP_USER", "sales@empathra.ai"))
    found = 0
    with imap_factory(os.getenv("IMAP_HOST", "mail.privateemail.com"),
                      int(os.getenv("IMAP_PORT", "993"))) as client:
        client.login(username, password)
        state, _ = client.select("INBOX", readonly=True)
        if state != "OK":
            raise RuntimeError("Unable to inspect inbox")
        state, ids = client.search(None, "ALL")
        if state != "OK":
            raise RuntimeError("Unable to list messages")
        for identifier in ids[0].split()[-500:]:
            state, data = client.fetch(identifier, "(BODY.PEEK[HEADER.FIELDS (FROM)])")
            if state != "OK" or not data or not isinstance(data[0], tuple):
                continue
            message = email.message_from_bytes(data[0][1], policy=email.policy.default)
            found += int(process_sender(conn, str(message.get("From", ""))))
    return found
