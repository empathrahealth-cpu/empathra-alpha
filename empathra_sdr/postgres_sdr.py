"""Manual, PostgreSQL-only Founding 20 campaign administration.

No scheduled sending or mailbox polling is started by this module. The old
SQLite prototype must never be used for production outreach. Patient PHI is
neither accepted nor recorded.

Commands: import PATH, list, approve ADDRESS, suppress ADDRESS, dry-run, send.
Every live send requires environment gates, a checked IMAP inbox and a
PostgreSQL-approved recipient; SEND_ENABLED defaults to false.
"""
import argparse
import json
import os
import re
import smtplib
import ssl
from datetime import datetime, timezone
from email.utils import parseaddr, formatdate
from urllib.parse import urlparse

import psycopg
from psycopg.rows import dict_row
from founding20 import build_mime
from inbox import check_inbox
from sent_archive import save_sent_copy
from suppression import suppress, is_suppressed

REQUIRED = ("practice_name", "email", "website", "source_url",
            "contact_name", "personalization", "business_phone", "county")
ALLOWED_COUNTIES = {"gwinnett", "hall", "forsyth"}
BASIC_EMAIL = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_\u0060{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
MAX_PER_RUN = 5
# Human-addressed public business mailboxes from the initial research batch.
# The first three have a named contact; the latter three only LOOK personal.
# Never fall back to info@, admin@, support@, or other general inboxes.
PERSON_MAILBOXES = (
    "danfeldman@gentle-empathy.com",
    "lisa@meyer-counseling.com",
    "cindy@cscounselinggroup.com",
    "julie@nestcounselors.com",
    "rachel@refuelcounseling.com",
    "lynn@chattpsych.net",
)



def connection():
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        raise RuntimeError("PostgreSQL DATABASE_URL is required. SQLite is not supported.")
    return psycopg.connect(url, connect_timeout=5, row_factory=dict_row)


def validate(record):
    if not isinstance(record, dict) or any(
        not isinstance(record.get(key), str) or not record[key].strip()
        for key in REQUIRED
    ):
        raise ValueError("Every prospect requires all eight factual fields")
    item = {key: record[key].strip() for key in REQUIRED}
    item["email"] = item["email"].lower()
    if not BASIC_EMAIL.fullmatch(item["email"]) or parseaddr(item["email"])[1] != item["email"]:
        raise ValueError("Invalid prospect business email")
    if item["county"].lower() not in ALLOWED_COUNTIES:
        raise ValueError("Prospect county must be Gwinnett, Hall, or Forsyth")
    for field in ("website", "source_url"):
        parsed = urlparse(item[field])
        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
            raise ValueError("Website and source must be HTTPS public URLs")
    for field in REQUIRED:
        if len(item[field]) > 2000:
            raise ValueError("Prospect field too long")
    if "@" in item["personalization"]:
        raise ValueError("Personalization must not contain other email addresses")
    return item


def import_records(records):
    """Atomically import validated research; never trust source approval flags."""
    if not isinstance(records, list) or len(records) > 100:
        raise ValueError("Import must be a JSON array with at most 100 prospects")
    items = [validate(record) for record in records]
    if len({item["email"] for item in items}) != len(items):
        raise ValueError("Duplicate emails within import")
    with connection() as conn:
        count = 0
        for item in items:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO prospects
                       (practice_name,email,website,source_url,contact_name,
                        personalization,business_phone,county,approved,suppressed)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,false,
                               EXISTS(SELECT 1 FROM suppressions WHERE email=%s))
                       ON CONFLICT (email) DO NOTHING""",
                    tuple(item[field] for field in REQUIRED) + (item["email"],)
                )
                count += cur.rowcount
        return count


def import_file(path):
    with open(path, encoding="utf-8") as stream:
        return import_records(json.load(stream))

def list_prospects():
    with connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT practice_name,email,county,approved,suppressed,
                                  website,source_url,personalization
                           FROM prospects ORDER BY id LIMIT 200""")
            return cur.fetchall()


def set_approval(address):
    address = address.strip().lower()
    with connection() as conn:
        if is_suppressed(conn, address):
            raise RuntimeError("Cannot approve a suppressed contact")
        with conn.cursor() as cur:
            cur.execute("UPDATE prospects SET approved=true WHERE email=%s AND suppressed=false RETURNING email",
                        (address,))
            if not cur.fetchone():
                raise ValueError("Prospect not found or suppressed")
            cur.execute("INSERT INTO activity(email,action,detail) VALUES (%s,'approved','Explicit manual SDR approval')",
                        (address,))
    return True


def candidates(conn, limit=MAX_PER_RUN, *, person_only=True):
    with conn.cursor() as cur:
        cur.execute("""SELECT p.*
                       FROM prospects p
                       WHERE p.approved=true AND p.suppressed=false
                         AND NOT EXISTS(SELECT 1 FROM suppressions s WHERE s.email=lower(p.email))
                         AND NOT EXISTS(SELECT 1 FROM activity a
                           WHERE a.email=lower(p.email) AND a.action IN ('sent','drafted'))
                         AND (%s = false OR lower(p.email) = ANY(%s))
                       ORDER BY CASE WHEN %s THEN array_position(%s::text[], lower(p.email)) ELSE p.id::integer END, p.id
                       LIMIT %s""", (person_only, list(PERSON_MAILBOXES), person_only, list(PERSON_MAILBOXES), limit,))
        return cur.fetchall()


def dry_run():
    with connection() as conn:
        rows = candidates(conn)
    return [
        {"practice_name": p["practice_name"], "email": p["email"],
         "contact_name": p["contact_name"],
         "mailbox_type": "named contact" if p["email"].lower() in PERSON_MAILBOXES[:3]
                         else "person-style address; identity not confirmed",
         "subject": "A question about your practice"}
        for p in rows
    ]


def require_send_configuration():
    if os.getenv("SEND_ENABLED", "false").lower() != "true":
        raise RuntimeError("Campaign sending disabled")
    if os.getenv("SDR_IMAP_CHECK_ENABLED", "false").lower() != "true":
        raise RuntimeError("Reply scanning required before campaign send")
    if os.getenv("SMTP_USER", "").strip().lower() != "sales@empathra.ai":
        raise RuntimeError("Unrecognized sending address")
    if not os.getenv("SMTP_PASSWORD") or not os.getenv("IMAP_PASSWORD"):
        raise RuntimeError("Mailbox credentials unavailable")
    if not os.getenv("BUSINESS_POSTAL_ADDRESS"):
        raise RuntimeError("Business postal address required")
    if not os.getenv("DATABASE_URL"):
        raise RuntimeError("Durable PostgreSQL required")


def send_approved(*, batch_limit=MAX_PER_RUN, person_only=True, explicit_launch=False):
    require_send_configuration()
    if explicit_launch:
        if os.getenv("SDR_ONE_TIME_FULL_BATCH_20261216", "false").lower() != "true":
            raise RuntimeError("One-time batch not explicitly enabled")
        if batch_limit < 1 or batch_limit > 20:
            raise RuntimeError("One-time batch limit must be 1–20")
    elif batch_limit != MAX_PER_RUN or not person_only:
        raise RuntimeError("Expanded batch requires the one-time authorization gate")
    sent = []
    # Hold lock while selecting and sending to prevent duplicate concurrent invocations.
    with connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_try_advisory_lock(68729013) AS locked")
            if not cur.fetchone()["locked"]:
                raise RuntimeError("Another send is in progress")
        check_inbox(conn)  # fail closed if replies can't be checked
        with conn.cursor() as cur:
            cur.execute("""SELECT count(*) AS n FROM activity WHERE action='sent'
                           AND created_at >= date_trunc('day', now() AT TIME ZONE 'America/New_York')
                               AT TIME ZONE 'America/New_York'""")
            already = cur.fetchone()["n"]
        if explicit_launch:
            # The user explicitly authorized the remaining approved campaign.
            # Run once, capped at 20, instead of changing normal daily limits.
            remaining = batch_limit
        else:
            remaining = max(0, min(MAX_PER_RUN, int(os.getenv("DAILY_SEND_LIMIT", "5"))) - already)
        rows = candidates(conn, remaining, person_only=person_only)
        for p in rows:
            if is_suppressed(conn, p["email"]):
                continue
            msg = build_mime(p["contact_name"], p["personalization"])
            msg["To"] = p["email"]
            msg["Date"] = formatdate(localtime=False, usegmt=True)
            # Reserve intent before SMTP, so uncertain outcomes cannot trigger a blind resend.
            with conn.cursor() as cur:
                cur.execute("INSERT INTO activity(email,action,detail) VALUES (%s,'drafted',%s)",
                            (p["email"], "Delivery attempt reserved; verify manually before retry"))
            conn.commit()
            try:
                with smtplib.SMTP_SSL(os.getenv("SMTP_HOST", "mail.privateemail.com"),
                                      int(os.getenv("SMTP_PORT", "465")),
                                      context=ssl.create_default_context(), timeout=15) as smtp:
                    smtp.login(os.getenv("SMTP_AUTH_USER", os.getenv("SMTP_USER")),
                               os.getenv("SMTP_PASSWORD"))
                    smtp.send_message(msg)
            except Exception:
                # Leave drafted attempt. Exclude this prospect in future attempts until reconciliation.
                raise
            # Record SMTP acceptance before attempting IMAP archival; a
            # failed archive MUST NEVER make this recipient eligible to resend.
            with conn.cursor() as cur:
                cur.execute("INSERT INTO activity(email,action,detail) VALUES (%s,'sent',%s) RETURNING id",
                            (p["email"], "SMTP accepted; Sent copy not yet confirmed"))
                activity_id = cur.fetchone()["id"]
            conn.commit()
            try:
                save_sent_copy(msg)
            except Exception as exc:
                # No retry via SMTP; the activity is already marked sent.
                raise RuntimeError(
                    "SMTP accepted the email for " + p["email"] +
                    ", but its Sent-folder copy could not be saved. "
                    "No email will be retried automatically."
                ) from exc
            with conn.cursor() as cur:
                cur.execute("UPDATE activity SET detail=%s WHERE id=%s",
                            ("SMTP accepted; Namecheap IMAP Sent copy saved", activity_id))
            conn.commit()
            sent.append(p["email"])
    return sent


def main():
    parser = argparse.ArgumentParser(description="Manual, persistent Empathra Founding 20 SDR")
    parser.add_argument("command", choices=["import", "list", "approve", "suppress", "dry-run", "send"])
    parser.add_argument("value", nargs="?")
    args = parser.parse_args()
    if args.command == "import":
        if not args.value:
            parser.error("JSON path required")
        print({"imported_unapproved": import_file(args.value)})
    elif args.command == "list":
        for row in list_prospects():
            print({key: row[key] for key in ("practice_name", "email", "county", "approved", "suppressed")})
    elif args.command == "approve":
        if not args.value:
            parser.error("Email address required")
        print({"approved": set_approval(args.value)})
    elif args.command == "suppress":
        if not args.value:
            parser.error("Email address required")
        with connection() as conn:
            suppress(conn, args.value, "manual")
        print({"suppressed": True})
    elif args.command == "dry-run":
        print(json.dumps(dry_run(), indent=2))
    else:
        print({"smtp_accepted": send_approved()})


if __name__ == "__main__":
    main()
