"""Store an exact SMTP-accepted message copy in the sender's IMAP Sent folder.

An IMAP APPEND archives mail; it never sends mail to recipients.
Only call after SMTP accepts the exact MIME message.
"""
import imaplib
import os
from email.utils import parsedate_to_datetime
from imaplib import Time2Internaldate


def save_sent_copy(message, imap_factory=imaplib.IMAP4_SSL):
    password = os.getenv("IMAP_PASSWORD", "")
    username = os.getenv("IMAP_AUTH_USER", os.getenv("IMAP_USER", "")).strip()
    if not password or not username:
        raise RuntimeError("Sent folder archival requires IMAP credentials")
    host = os.getenv("IMAP_HOST", "mail.privateemail.com")
    port = int(os.getenv("IMAP_PORT", "993"))
    raw = message.as_bytes()
    when = None
    if message.get("Date"):
        when = Time2Internaldate(parsedate_to_datetime(message["Date"]))
    with imap_factory(host, port) as client:
        client.login(username, password)
        # Namecheap's standard mailbox uses Sent. Do not automatically create a
        # nonstandard folder or silently archive in the wrong place.
        status, folders = client.list()
        if status != "OK" or not folders:
            raise RuntimeError("Cannot list IMAP folders for Sent archival")
        if not any(
            (line.decode("utf-8", "replace") if isinstance(line, bytes) else str(line))
            .rstrip().endswith((' "Sent"', ' Sent', ' "/Sent"'))
            for line in folders
        ):
            raise RuntimeError("Expected IMAP Sent folder not found")
        status, _ = client.append("Sent", r"(\\Seen)", when, raw)
        if status != "OK":
            raise RuntimeError("IMAP Sent archival was rejected")
    return True
