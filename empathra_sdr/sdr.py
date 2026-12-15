"""Empathra SDR email engine (Python stdlib), OFF by default.

It is intentionally not a scraper nor a lead-generation claim: only verified imports.
"""
import argparse
import datetime as dt
import email
import email.policy
import imaplib
import json
import os
import re
import smtplib
import sqlite3
import ssl
from email.message import EmailMessage
from email.utils import parseaddr, make_msgid
from signature import text_signature

BASE = os.path.dirname(__file__)
DB_PATH = os.getenv("SDR_DB_PATH", os.path.join(BASE, "sdr.sqlite3"))
SENDER = os.getenv("SMTP_USER", "sales@empathra.ai").strip().lower()
LIMIT = max(0, int(os.getenv("DAILY_SEND_LIMIT", "10")))


def db():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.executescript("""
        CREATE TABLE IF NOT EXISTS prospects (
            id INTEGER PRIMARY KEY,
            practice_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            website TEXT NOT NULL,
            source_url TEXT NOT NULL,
            contact_name TEXT NOT NULL,
            personalization TEXT NOT NULL,
            business_phone TEXT NOT NULL,
            county TEXT NOT NULL,
            approved INTEGER NOT NULL DEFAULT 0,
            suppressed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS activity (
            id INTEGER PRIMARY KEY,
            email TEXT NOT NULL,
            action TEXT NOT NULL,
            detail TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS activity_email ON activity(email);
    """)
    return connection


def valid_email(value):
    return bool(re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+", value))


def import_prospects(path):
    records = json.load(open(path, encoding="utf8"))
    if not isinstance(records, list):
        raise ValueError("Expected array of prospects")
    imported = 0
    with db() as conn:
        for item in records:
            required = ("practice_name", "email", "website", "source_url", "contact_name", "personalization", "business_phone", "county")
            if any(not isinstance(item.get(k), str) or not item[k].strip() for k in required):
                raise ValueError("Incomplete prospect: all eight fields required")
            addr = item["email"].strip().lower()
            if not valid_email(addr) or not item["website"].startswith("https://") or not item["source_url"].startswith("https://"):
                raise ValueError("Invalid prospect email or public source URL")
            cur = conn.execute("""
                INSERT OR IGNORE INTO prospects
                (practice_name,email,website,source_url,contact_name,personalization,business_phone,county,approved)
                VALUES (?,?,?,?,?,?,?,?,?)
            """, tuple(item[k].strip() if k != "email" else addr for k in required) + (int(item.get("approved", False)),))
            imported += cur.rowcount
    return imported


def mail_content(prospect, postal_address):
    name = prospect["contact_name"].strip()
    greeting = f"Hi {name}," if name.lower() not in ("team", "practice team") else "Hi there,"
    subject = "Invitation to help shape Empathra's Founding 20"
    body = (f"{greeting}\n\n{prospect['personalization'].strip()}\n\n"
            "I'm building Empathra, a patient access platform for independent behavioral health practices. "
            "We're inviting 20 practices to help shape our early product, with free alpha participation and direct input into the roadmap.\n\n"
            "Emma is designed to simplify intake and scheduling while letting clinicians manage appointment approvals. "
            "The demo is at https://empathra.ai. Would you be open to a brief conversation?\n\n"
            + text_signature() + "\n"
            + "To opt out of Empathra outreach, reply STOP or unsubscribe.\n")
    return subject, body


def check_replies(conn):
    """Process messages in INBOX, including opt-outs, using exact From address matching."""
    user = os.getenv("IMAP_USER", SENDER)
    password = os.getenv("IMAP_PASSWORD")
    if not password:
        raise RuntimeError("IMAP_PASSWORD required to verify replies before sending")
    with imaplib.IMAP4_SSL(os.getenv("IMAP_HOST", "mail.privateemail.com"),
                          int(os.getenv("IMAP_PORT", "993"))) as inbox:
        inbox.login(user, password)
        inbox.select("INBOX", readonly=True)
        status, ids = inbox.search(None, "ALL")
        if status != "OK":
            raise RuntimeError("Could not inspect inbox")
        known = {row[0] for row in conn.execute("SELECT email FROM prospects")}
        for msgid in ids[0].split():
            status, data = inbox.fetch(msgid, "(RFC822)")
            if status != "OK" or not data or not isinstance(data[0], tuple):
                continue
            message = email.message_from_bytes(data[0][1], policy=email.policy.default)
            sender = parseaddr(str(message.get("From", "")))[1].lower().strip()
            if sender in known:
                conn.execute("UPDATE prospects SET suppressed=1 WHERE email=?", (sender,))
                conn.execute("INSERT INTO activity(email,action,detail) VALUES (?, 'reply', 'Inbox reply; suppressed')", (sender,))
        conn.commit()


def send_one(recipient, subject, body, address, password):
    message = EmailMessage()
    message["From"] = f"{os.getenv('SENDER_NAME', 'Anthony Clark | Empathra')} <{SENDER}>"
    message["To"] = address
    message["Subject"] = subject
    message["Message-ID"] = make_msgid(domain=SENDER.split("@")[-1])
    message["List-Unsubscribe"] = f"<mailto:{SENDER}?subject=unsubscribe>"
    message.set_content(body)
    with smtplib.SMTP_SSL(os.getenv("SMTP_HOST", "mail.privateemail.com"),
                          int(os.getenv("SMTP_PORT", "465")), context=ssl.create_default_context()) as smtp:
        smtp.login(os.getenv("SMTP_AUTH_USER", SENDER), password)
        smtp.send_message(message)


def run(dry_run=True):
    if not dry_run:
        raise RuntimeError("Legacy SQLite sender permanently disabled. Use reviewed postgres_sdr.py only.")
    with db() as conn:
        if not dry_run:
            if os.getenv("SEND_ENABLED", "").lower() != "true":
                raise RuntimeError("Sending disabled; set SEND_ENABLED=true only after approval and tests")
            postal = os.getenv("BUSINESS_POSTAL_ADDRESS", "").strip()
            passwd = os.getenv("SMTP_PASSWORD", "")
            if not postal or not passwd:
                raise RuntimeError("BUSINESS_POSTAL_ADDRESS and SMTP_PASSWORD are required")
            check_replies(conn)
        else:
            postal = "[VERIFIED BUSINESS POSTAL ADDRESS]"
        today = dt.datetime.now(dt.timezone.utc).date().isoformat()
        sent = conn.execute("SELECT count(*) FROM activity WHERE action='sent' AND substr(created_at,1,10)=?", (today,)).fetchone()[0]
        slots = max(0, LIMIT-sent)
        prospects = conn.execute("""
            SELECT * FROM prospects
            WHERE approved=1 AND suppressed=0
            AND NOT EXISTS(SELECT 1 FROM activity WHERE activity.email=prospects.email AND activity.action='sent')
            ORDER BY id LIMIT ?""", (slots,)).fetchall()
        for item in prospects:
            subject, body = mail_content(item, postal)
            if dry_run:
                print(f"DRY RUN: would send to {item['practice_name']} <{item['email']}>: {subject}")
            else:
                send_one(item, subject, body, item["email"], os.environ["SMTP_PASSWORD"])
                conn.execute("INSERT INTO activity(email,action,detail) VALUES (?, 'sent', ?)",
                             (item["email"], subject))
                conn.commit()
        print(f"Candidates: {len(prospects)} | dry_run={dry_run} | enabled={os.getenv('SEND_ENABLED','false')}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["init", "import", "list", "run", "suppress", "approve"])
    parser.add_argument("value", nargs="?")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.command == "init":
        db().close()
        print("Initialized")
    elif args.command == "import":
        print("Imported:", import_prospects(args.value))
    elif args.command == "list":
        with db() as conn:
            for r in conn.execute("SELECT practice_name,email,approved,suppressed FROM prospects ORDER BY id"):
                print(dict(r))
    elif args.command in ("approve", "suppress"):
        if not args.value:
            parser.error("email address required")
        with db() as conn:
            if args.command == "approve":
                conn.execute("UPDATE prospects SET approved=1 WHERE email=?", (args.value.lower(),))
            else:
                conn.execute("UPDATE prospects SET suppressed=1 WHERE email=?", (args.value.lower(),))
        print("Updated")
    else:
        run(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
