"""One-shot founder-authorized outreach launch, never recurring.

A durable Postgres marker is committed BEFORE any SMTP call. Redeploys and
restarts cannot repeat the batch, even when interrupted mid-send. Existing
'drafted'/'sent' activity also prevents retrying recipients.
"""
import os
from postgres_sdr import connection, send_approved

BATCH_ID = "approved-remainder-2026-12-16-v1"


def launch_once():
    if os.getenv("SDR_ONE_TIME_FULL_BATCH_20261216", "false").lower() != "true":
        return "disabled"
    if os.getenv("SEND_ENABLED", "false").lower() != "true":
        raise RuntimeError("Outreach launch gate is closed")
    with connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS sdr_one_time_launches (
                    batch_id text PRIMARY KEY,
                    started_at timestamptz NOT NULL DEFAULT now(),
                    finished_at timestamptz,
                    outcome text NOT NULL DEFAULT 'started'
                )""")
            cur.execute("""
                INSERT INTO sdr_one_time_launches (batch_id)
                VALUES (%s) ON CONFLICT (batch_id) DO NOTHING
                RETURNING batch_id
            """, (BATCH_ID,))
            newly_started = bool(cur.fetchone())
        conn.commit()
    if not newly_started:
        return "already_started"
    try:
        sent = send_approved(batch_limit=20, person_only=False, explicit_launch=True)
    except Exception:
        with connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    UPDATE sdr_one_time_launches
                       SET outcome='interrupted; inspect activity before retrying',
                           finished_at=now() WHERE batch_id=%s
                """, (BATCH_ID,))
            conn.commit()
        raise
    with connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE sdr_one_time_launches
                   SET outcome=%s, finished_at=now() WHERE batch_id=%s
            """, ("smtp_accepted_count=" + str(len(sent)), BATCH_ID))
        conn.commit()
    return "smtp_accepted_count=" + str(len(sent))
