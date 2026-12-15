"""One-time, explicitly approved branded Gmail rendering test.

No prospect sends. Keep SEND_ENABLED and SDR_TEST_SEND_ENABLED false.
Reusing the previously suppressed owned Gmail address is an isolated
authorized rendering test, not a change to prospect suppression policy.
"""
import os
import smtplib
import ssl
import psycopg

from founding20 import build_mime

TARGET = "dm41fan@gmail.com"
ACTION = "drafted"
MARKER = "branded_test_reserved_20261215"


def send_once(smtp_factory=None):
    if os.getenv("SEND_ENABLED", "false").lower() != "false":
        raise RuntimeError("Production sending must remain disabled")
    if os.getenv("SDR_TEST_SEND_ENABLED", "false").lower() != "false":
        raise RuntimeError("Old test sending must remain disabled")
    if os.getenv("SDR_BRANDED_TEST_RECIPIENT", "").strip().lower() != TARGET:
        raise RuntimeError("One-time branded test recipient is not explicitly configured")
    if os.getenv("SMTP_USER", "").strip().lower() != "sales@empathra.ai":
        raise RuntimeError("Unexpected sending identity")
    if not os.getenv("DATABASE_URL") or not os.getenv("SMTP_PASSWORD"):
        raise RuntimeError("Database and SMTP authentication required")

    # Read and validate image attachments before entering transaction.
    msg = build_mime("there")
    msg["To"] = TARGET
    if smtp_factory is None:
        smtp_factory = smtplib.SMTP_SSL

    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=5) as conn:
        # Serialize only this one-time operation across concurrent shell sessions.
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(68729012)")
            cur.execute("SELECT count(*) FROM activity WHERE email=%s AND action=%s AND detail LIKE %s", (TARGET, ACTION, MARKER + "%"))
            if cur.fetchone()[0]:
                raise RuntimeError("Branded test has already run; refusing duplicate")
            cur.execute("SELECT count(*) FROM suppressions WHERE lower(email)=%s", (TARGET,))
            if not cur.fetchone()[0]:
                raise RuntimeError("Expected Gmail test suppression is missing; stop")

            # Reserve the one-time action before attempting SMTP, so an
            # uncertain delivery outcome cannot lead to accidental retries.
            cur.execute("INSERT INTO activity(email,action,detail) VALUES (%s,%s,%s)",
                        (TARGET, ACTION, MARKER + " | reserved; SMTP result may be uncertain"))
            conn.commit()

    try:
        with smtp_factory(os.getenv("SMTP_HOST", "mail.privateemail.com"),
                          int(os.getenv("SMTP_PORT", "465")),
                          context=ssl.create_default_context(), timeout=15) as client:
            client.login(os.getenv("SMTP_AUTH_USER", os.environ["SMTP_USER"]),
                         os.environ["SMTP_PASSWORD"])
            client.send_message(msg)
    except Exception:
        # Keep reservation in place: do not retry blindly if delivery status is uncertain.
        raise

    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=5) as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE activity SET detail=%s WHERE email=%s AND action=%s AND detail LIKE %s",
                        (MARKER + " | SMTP accepted branded Gmail rendering test", TARGET, ACTION, MARKER + "%"))
    return {"status": "sent", "recipient": TARGET, "suppression_retained": True}


if __name__ == "__main__":
    print(send_once())
