# Empathra SDR (isolated prototype)

This directory is intentionally independent of Emma. Source branch: `feature/empathra-sdr`. No sender is active by default.

## Behavior

* Store prospects and campaign events in SQLite for local testing.
* Import verified, publicly sourced B2B prospect records from a JSON list; reject incomplete records.
* Draft personalized, factual emails from a founder-controlled template.
* Enforce suppression, deduplication, per-day limit, reply checks and manually approved prospects.
* Send only if `SEND_ENABLED=true` **and** the recipient is individually approved **and** required mailbox/footer settings are present.
* Poll IMAP before outbound sending and suppress recipients who replied.
* Stop all follow-ups on reply, unsubscribe, or delivery failure.
* Never log sensitive mailbox credentials or email bodies.

## Setup

```bash
cd empathra_sdr
python -m unittest discover -s tests
python sdr.py init
python sdr.py import prospects.json
python sdr.py list
python sdr.py run --dry-run
```

A `prospects.json` file is an array of objects: `practice_name`, `email`, `website`, `source_url`, `contact_name`, `personalization`, `business_phone`, `county`, and optional `approved` (default false). Unknown identities should be represented as team contacts, not invented owners. Verify each source before approval.

## Render

This prototype does **not** include a public dashboard. Store `SDR_DB_PATH` in a durable database/disk in production; ephemeral SQLite on a Render cron instance cannot preserve dedupe or suppression between runs. Do not deploy/enable sending until durable storage, mailbox credentials, a real postal address and consent/opt-out safeguards are in place.

Suggested environment settings: `SEND_ENABLED=false`, `DAILY_SEND_LIMIT=10`, `SMTP_HOST=mail.privateemail.com`, `SMTP_PORT=465`, `IMAP_HOST=mail.privateemail.com`, `IMAP_PORT=993`, `SMTP_USER=sales@empathra.ai`, `IMAP_USER=sales@empathra.ai`, `SENDER_NAME=Anthony Clark | Empathra`. Enter `SMTP_PASSWORD`/`IMAP_PASSWORD` in Render Environment, never in GitHub.

The existing ChatGPT Empathra SDR research automation remains separate; it does not automatically populate this database.

## Commercial email

Prior to enabling delivery: validate Namecheap policies and DNS SPF/DKIM/DMARC, establish accurate business identity and postal address, verify prospect permissions, approve outreach content, and test reply/unsubscribe handling in a controlled mailbox. Respect CAN-SPAM and other applicable laws.
