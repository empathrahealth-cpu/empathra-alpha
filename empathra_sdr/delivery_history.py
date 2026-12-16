"""Read-only SMTP activity history for the private SDR dashboard.

'SENT' means our SMTP client accepted the message for relay; it does NOT
establish that the recipient's mailbox accepted or displayed it.
No patient content, message bodies or credentials are stored.
"""
import html
import os

from psycopg import connect
from psycopg.rows import dict_row

HISTORY_SQL = """
WITH events AS (
  SELECT lower(email) AS address,
         max(created_at) FILTER (WHERE action='drafted') AS attempted_at,
         max(created_at) FILTER (WHERE action='sent') AS smtp_accepted_at,
         max(created_at) FILTER (WHERE action='reply') AS reply_event_at,
         max(created_at) FILTER (WHERE action='bounced') AS bounce_event_at,
         max(created_at) FILTER (WHERE action='unsubscribed') AS unsubscribe_event_at
    FROM activity
   WHERE action IN ('drafted','sent','reply','bounced','unsubscribed')
   GROUP BY lower(email)
)
SELECT coalesce(p.practice_name, 'Unknown practice') AS practice_name,
       events.address AS email,
       events.attempted_at, events.smtp_accepted_at,
       events.reply_event_at, events.bounce_event_at,
       events.unsubscribe_event_at, s.reason AS suppression_reason,
       s.created_at AS suppression_at
  FROM events
  LEFT JOIN prospects p ON lower(p.email)=events.address
  LEFT JOIN suppressions s ON lower(s.email)=events.address
 WHERE events.attempted_at IS NOT NULL OR events.smtp_accepted_at IS NOT NULL
 ORDER BY coalesce(events.smtp_accepted_at, events.attempted_at) DESC
 LIMIT 100
"""


def load_history():
    """Returns recent sent / reserved recipients or raises for dashboard notice."""
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise RuntimeError("Database not configured")
    with connect(database_url, connect_timeout=5, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(HISTORY_SQL)
            return cur.fetchall()


def format_time(value):
    if value is None:
        return "—"
    return value.strftime("%b %-d, %Y %I:%M %p %Z").replace("UTC", "UTC")


def delivery_status(row):
    """Use evidence-based labels, never invent delivery, opens or clicks."""
    reason = row.get("suppression_reason")
    if reason == "bounce" or row.get("bounce_event_at"):
        return "Bounce recorded"
    if reason == "unsubscribe" or row.get("unsubscribe_event_at"):
        return "Opted out"
    if reason == "reply" or row.get("reply_event_at"):
        return "Reply recorded"
    if reason == "manual":
        return "Manually suppressed"
    if row.get("smtp_accepted_at"):
        return "SMTP accepted · delivery unverified"
    if row.get("attempted_at"):
        return "Attempt reserved · result unknown"
    return "No send activity"


def render_history(rows):
    """Escaped output; renders even if no emails have been attempted."""
    if not rows:
        return '<p class="sub">No sending attempts recorded yet.</p>'
    items = []
    for row in rows:
        practice = html.escape(str(row.get("practice_name") or "Unknown practice"))
        address = html.escape(str(row.get("email") or ""))
        attempt = html.escape(format_time(row.get("attempted_at")))
        accepted = html.escape(format_time(row.get("smtp_accepted_at")))
        status = html.escape(delivery_status(row))
        items.append(
            "<tr><td><strong>" + practice + "</strong><div class='sub'>" + address +
            "</div></td><td>" + attempt + "</td><td>" + accepted +
            "</td><td><strong>" + status + "</strong></td></tr>"
        )
    return (
        '<table><thead><tr><th>Practice / recipient</th><th>Attempt reserved (UTC)</th>'
        '<th>SMTP accepted (UTC)</th><th>Recorded status</th></tr></thead><tbody>' +
        "".join(items) + "</tbody></table>"
    )
