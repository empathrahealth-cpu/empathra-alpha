"""Private SDR dashboard with manual review, recruitment tracking and launch controls.
Protected by HTTP Basic authentication over HTTPS. No patient data.
"""
import base64
import binascii
import hmac
import html
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, quote
from review_queue import csrf_token, action_form, importer_form, launch_form, parse_body, process_action, MAX_BODY
from delivery_history import load_history, render_history
import pipeline
import partner_pipeline

PERSISTENCE_CHECK = 'Not tested'

try:
    import psycopg
except ImportError:
    psycopg = None


def initialize_dev_schema():
    """Create empty development tables if DATABASE_URL is configured.

    This never imports prospects or enables outbound delivery.
    """
    if os.getenv("SDR_INIT_DEV_SCHEMA", "false").lower() != "true":
        return
    url = os.getenv("DATABASE_URL", "").strip()
    if not url or psycopg is None:
        return
    try:
        schema_path = os.path.join(os.path.dirname(__file__), "schema.sql")
        with open(schema_path, encoding="utf-8") as stream:
            ddl = stream.read()
        with psycopg.connect(url, connect_timeout=5) as conn:
            conn.execute(ddl, prepare=False)
            conn.commit()
    except Exception:
        # Keep the dashboard locked and the health endpoint available while
        # configuration is incomplete; do not log connection-string details.
        print("Development database initialization not yet available", flush=True)


def load_metrics():
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        return None, [], "Database connection not configured"
    if psycopg is None:
        return None, [], "PostgreSQL driver not installed"
    try:
        with psycopg.connect(url, connect_timeout=4) as conn:
            # Database is intentionally read only from this service.
            with conn.cursor() as cur:
                cur.execute("SELECT to_regclass('public.prospects')")
                if cur.fetchone()[0] is None:
                    return None, [], "Database connected; prospect tables not initialized"
                cur.execute("""
                  SELECT COUNT(*), COUNT(*) FILTER (WHERE approved = true),
                  COUNT(*) FILTER (WHERE suppressed = true)
                  FROM prospects
                """)
                total, approved, suppressed = cur.fetchone()
                cur.execute("""
                  SELECT COUNT(*) FILTER (WHERE action='sent'),
                  COUNT(*) FILTER (WHERE action='reply')
                  FROM activity
                """)
                sent, replies = cur.fetchone()
                cur.execute("""
                  SELECT practice_name, email, county, approved, suppressed,
                         website, source_url, personalization, contact_name
                  FROM prospects ORDER BY id DESC LIMIT 75
                """)
                leads = cur.fetchall()
                return {
                    "prospects": total, "approved": approved, "suppressed": suppressed,
                    "sent": sent, "replies": replies, "founding": "—",
                    "demos": "—"
                }, leads, "Connected to development database"
    except Exception:
        return None, [], "Database not ready or schema unavailable"


def page(message=""):
    metrics, rows, state = load_metrics()
    state += ' · Suppression persistence: ' + PERSISTENCE_CHECK
    values = metrics or {
        "prospects": "—", "approved": "—", "suppressed": "—",
        "sent": "—", "replies": "—", "founding": "—", "demos": "—"
    }
    alert = ('<div class="notice" role="status">' + html.escape(message) + '</div>') if message else ""
    try:
        delivery_html = render_history(load_history())
    except Exception:
        # Keep the authenticated dashboard available while data is temporarily down.
        delivery_html = '<p class="sub">Delivery history temporarily unavailable.</p>'
    try:
        pipeline_rows = pipeline.load_pipeline()
        funnel = pipeline.counts(pipeline_rows)
        values["demos"], values["founding"] = funnel["demos"], funnel["active"]
        pipeline_html = pipeline.render_pipeline(pipeline_rows, csrf_token)
    except Exception:
        pipeline_html = '<section class="section"><h2>Acquisition pipeline</h2><p class="sub">Pipeline temporarily unavailable. Existing outreach controls are unchanged.</p></section>'
    stat_cards = "".join(
        '<div class="stat"><div class="label">' + html.escape(label) +
        '</div><strong>' + html.escape(str(values[key])) + '</strong></div>'
        for key, label in [
            ("prospects", "Prospects"), ("approved", "Approved contacts"),
            ("sent", "Emails sent"), ("replies", "Replies"),
            ("demos", "Demo booked or later"), ("founding", "Active founding practices")
        ]
    )
    if rows:
        entries = "".join(
            "<tr><td><strong>" + html.escape(str(row[0])) + "</strong><div class='sub'>" +
            html.escape(str(row[8])) + "</div></td><td>" +
            html.escape(str(row[1])) + "</td><td>" +
            html.escape(str(row[2])) + "</td><td>" +
            ('<a rel="noopener noreferrer" target="_blank" href="' +
             html.escape(str(row[6]), quote=True) + '">Verify source</a>' +
             '<div class="sub">' + html.escape(str(row[7])) + '</div>') +
            "</td><td>" +
            ("Suppressed" if row[4] else "Approved" if row[3] else "Awaiting review") +
            "</td><td>" +
            (action_form("approve", row[1], "Approve") if not row[3] and not row[4] else "") +
            (action_form("suppress", row[1], "Suppress") if not row[4] else "") +
            "</td></tr>" for row in rows
        )
    else:
        entries = '<tr><td colspan="6" class="empty">No verified prospects loaded. The research automation is not yet connected to this database.</td></tr>'
    return ("""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>Empathra SDR | Private dashboard</title>
<style>
:root{font-family:Inter,system-ui,Arial,sans-serif;color:#302052;background:#f4f0fa}
*{box-sizing:border-box}body{margin:0;min-height:100vh}.shell{max-width:1180px;margin:auto;padding:28px 24px 60px}
header{display:flex;justify-content:space-between;align-items:center;gap:14px;margin-bottom:34px;flex-wrap:wrap}
.brand{font-size:21px;font-weight:800;color:#53338b}.brand small{display:block;color:#8a75a2;font-size:11px;letter-spacing:2px}
.pill{border:1px solid #dccded;border-radius:999px;padding:9px 14px;font-size:12px;background:#fff}
h1{font-size:32px;margin:0 0 10px}p{color:#756786;line-height:1.6}.intro{margin-bottom:26px}
.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}.stat{border:1px solid #e8e0f2;background:#fff;border-radius:18px;padding:22px;box-shadow:0 6px 18px #2f20510a}
.stat .label{font-size:13px;color:#796e88}.stat strong{display:block;font-size:36px;margin-top:13px}
.section{margin-top:24px;background:#fff;border:1px solid #e8e0f2;border-radius:20px;padding:24px;overflow:auto}
h2{font-size:18px;margin:0 0 14px}.sub{font-size:13px;color:#6d6080}.disabled{color:#7944bd;font-weight:700}
table{width:100%;border-collapse:collapse;text-align:left;font-size:13px}
a{color:#49389f}textarea{display:block;width:100%;font:13px/1.5 ui-monospace,monospace;padding:14px;border:1px solid #ccc1e1;border-radius:10px;margin:12px 0}
.inline{display:grid;gap:8px;margin-bottom:10px}.confirm{display:flex;gap:5px;align-items:flex-start;line-height:1.35;font-size:12px;min-width:170px}
button{border:0;border-radius:8px;padding:9px 12px;cursor:pointer;font-weight:700}
.approve{background:#503c90;color:white}.danger{background:#fae8e8;color:#813c42}
.notice{padding:16px;background:#f2eefd;border-radius:12px;margin:16px 0;overflow-wrap:anywhere}th,td{padding:14px;border-bottom:1px solid #eee8f5}th{color:#7b6d91;background:#fbf9ff}.empty{padding:26px;color:#867795;text-align:center}
.pipeline-lead{border-bottom:1px solid #eee8f5;padding:14px 0}.pipeline-lead:target{background:#f4f0fa}.pipeline-lead summary{cursor:pointer;display:list-item}.stage,.suppressed{display:inline-block;border-radius:999px;padding:4px 10px;margin-left:10px;background:#efe6fa;color:#4f3383;font-size:12px}.suppressed{background:#fae8e8;color:#813c42}.pipeline-form{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;padding:12px 0 18px;align-items:end}.pipeline-form label{font-size:13px;font-weight:600;display:grid;gap:5px}.pipeline-form input,.pipeline-form select{width:100%;min-width:0;padding:8px;border:1px solid #ccc1e1;border-radius:8px;background:#fff;font:inherit}.call-list li{margin:10px 0}h3{font-size:16px;margin-top:24px}
footer{margin-top:24px;font-size:12px;color:#867795}
@media(max-width:700px){.grid{grid-template-columns:repeat(2,minmax(0,1fr))}h1{font-size:27px}.stat strong{font-size:29px}}
</style></head><body><main class="shell">
<header><div class="brand"><small>EMPATHRA</small>SDR Command Center</div>
<div class="pill"><a href="/partnerships">Strategic partnerships →</a> · Founding 20</div></header>
<div class="intro"><h1>Founding 20 pipeline</h1><p>Private recruitment dashboard for independent behavioral health practices.</p>
<div class="pill">""" + html.escape(state) + """ · <span class="disabled">""" + ("Manual launch enabled" if os.getenv("SEND_ENABLED", "false").lower() == "true" else "Outbound sending OFF") + """</span></div></div>
<div class="grid">""" + stat_cards + """</div>""" + alert + pipeline_html + """
<section class="section"><h2>Recent prospects</h2>
<p class="sub">Only verified, reviewed prospects will appear here. Never upload patient data.</p>
<table><thead><tr><th>Practice</th><th>Public email</th><th>County</th><th>Research source</th><th>Status</th><th>Review action</th></tr></thead><tbody>""" +
entries + """</tbody></table></section>
<section class="section"><h2>Outreach history</h2>
<p class="sub">Persistent recipient-level activity, most recent first. SMTP accepted means the
outbound server accepted the message for relay; it does not confirm inbox delivery.
Replies and bounces appear only when recorded by the SDR workflow. There is no
automatic background inbox monitoring or read/open tracking.</p>""" +
delivery_html + """</section>""" + importer_form() + """
<section class="section"><h2>Approved email creative</h2><p><a href="/preview/founding20">Preview the Founding 20 HTML email</a> (read-only; no email sent).</p></section><section class="section"><h2>Launch controls</h2>
<p>Manual batch delivery only. A send requires explicit confirmation, approved and unsuppressed contacts, live inbox scanning, and sender credentials.</p>""" + (launch_form() if os.getenv("SEND_ENABLED", "false").lower() == "true" else '<p class="disabled">Outbound sending is disabled by configuration.</p>') + """</section>
<footer>Empathra Health · Internal development dashboard · Do not use for patient information</footer>
</main></body></html>""")


def branded_preview():
    """Read-only, authenticated browser preview with both images embedded."""
    from founding20 import render, ROOT
    _, _, document = render("there")
    for cid, filename, subtype in (
        ("empathra-logo", "empathra-logo.png", "png"),
        ("empathra-session-hero", "empathra-session-hero.jpg", "jpeg"),
    ):
        with open(ROOT / "templates" / filename, "rb") as f:
            encoded = base64.b64encode(f.read()).decode("ascii")
        document = document.replace("cid:" + cid, "data:image/" + subtype + ";base64," + encoded)
    return document


def valid_review_origin(origin):
    """Validate against known external HTTPS origins, never proxy Host headers.

    Render terminates HTTPS upstream and may present the backend with a
    different Host value. Each write also requires HTTP Basic and an
    action-bound HMAC token, so do not relax that protection.
    """
    if not origin:
        return True  # Non-browser clients still need credentials and action-bound CSRF.
    allowed = {"https://empathra-sdr.onrender.com"}
    configured = os.getenv("SDR_PUBLIC_ORIGIN", "").strip().rstrip("/")
    if configured.startswith("https://") and urlsplit(configured).netloc and not urlsplit(configured).path:
        allowed.add(configured)
    return origin.rstrip("/") in allowed


class Handler(BaseHTTPRequestHandler):
    def authenticated(self):
        secret = os.getenv("SDR_ADMIN_PASSWORD", "")
        if not secret:
            return False
        auth = self.headers.get("Authorization", "")
        if not auth.startswith("Basic "):
            return False
        try:
            data = base64.b64decode(auth[6:], validate=True).decode("utf-8")
            username, password = data.split(":", 1)
            return hmac.compare_digest(username, "admin") and hmac.compare_digest(password, secret)
        except (ValueError, UnicodeDecodeError, binascii.Error):
            return False

    def reject_auth(self):
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="Empathra SDR Private Dashboard"')
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        route = urlsplit(self.path).path
        if route not in ("/review/import", "/review/approve", "/review/suppress", "/review/send", "/review/pipeline", "/review/partner", "/review/partner-add"):
            self.reply(404, "text/plain; charset=utf-8", b"Not found")
            return
        if not os.getenv("SDR_ADMIN_PASSWORD", ""):
            self.reply(503, "text/plain; charset=utf-8", b"Dashboard not configured")
            return
        if not self.authenticated():
            self.reject_auth()
            return
        # Render's proxies and embedded browsers can rewrite Origin. It is
        # not reliable as an authorization source here. Every write instead
        # requires HTTP Basic and an HMAC-SHA256 token bound to its action
        # and the target email, verified inside process_action().
        if self.headers.get("Content-Type", "").split(";", 1)[0].lower() != "application/x-www-form-urlencoded":
            self.reply(415, "text/plain; charset=utf-8", b"Unsupported request format")
            return
        try:
            size = int(self.headers.get("Content-Length", "-1"))
            if size < 0 or size > MAX_BODY:
                raise ValueError("Request too large")
            fields = parse_body(self.rfile.read(size))
            if route in ("/review/partner", "/review/partner-add"):
                from review_queue import verify_csrf
                action = "partner" if route == "/review/partner" else "partner-add"
                record = fields.get("partner_id","") if action == "partner" else ""
                if not verify_csrf(fields.get("csrf"), action, record):
                    raise PermissionError("Invalid partner verification token")
                message = partner_pipeline.save(fields) if action == "partner" else partner_pipeline.add(fields)
            elif route == "/review/pipeline":
                from review_queue import verify_csrf
                address = fields.get("email", "").strip().lower()
                if not verify_csrf(fields.get("csrf"), "pipeline", address):
                    raise PermissionError("Invalid pipeline verification token")
                message = pipeline.save(fields)
            else:
                message = process_action(route, fields)
        except PermissionError:
            self.reply(403, "text/plain; charset=utf-8", b"Review verification failed")
            return
        except (ValueError, RuntimeError) as exc:
            # No email bodies or user-submitted JSON in logs or error responses.
            self.reply(400, "text/plain; charset=utf-8",
                       str(exc).encode("utf-8", "replace")[:500])
            return
        except Exception:
            self.reply(503, "text/plain; charset=utf-8", b"Review action unavailable")
            return
        self.send_response(303)
        self.send_header("Location", ("/partnerships" if route in ("/review/partner", "/review/partner-add") else "/") + "?message=" + quote(message))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        route = urlsplit(self.path).path.rstrip("/") or "/"
        if route == "/healthz":
            self.reply(200, "application/json",
                       json.dumps({"ok": True, "component": "empathra-sdr"}).encode())
            return
        if route not in ("/", "/preview/founding20", "/partnerships"):
            self.reply(404, "application/json", b'{"error":"not_found"}')
            return
        secret = os.getenv("SDR_ADMIN_PASSWORD", "")
        if not secret:
            self.reply(503, "text/plain; charset=utf-8",
                       b"Private dashboard not configured. Set SDR_ADMIN_PASSWORD in Render.")
            return
        auth = self.headers.get("Authorization", "")
        authenticated = False
        if auth.startswith("Basic "):
            try:
                data = base64.b64decode(auth[6:], validate=True).decode("utf-8")
                username, password = data.split(":", 1)
                authenticated = hmac.compare_digest(username, "admin") and hmac.compare_digest(password, secret)
            except (ValueError, UnicodeDecodeError, binascii.Error):
                pass
        if not authenticated:
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="Empathra SDR Private Dashboard"')
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if route == "/preview/founding20":
            try:
                self.reply(200, "text/html; charset=utf-8", branded_preview().encode("utf-8"))
            except (OSError, ValueError):
                self.reply(503, "text/plain; charset=utf-8", b"Branded preview not configured")
            return
        from urllib.parse import parse_qs
        message = parse_qs(urlsplit(self.path).query).get("message", [""])[0][:200]
        if route == "/partnerships":
            try:
                self.reply(200, "text/html; charset=utf-8", partner_pipeline.render(partner_pipeline.load(), csrf_token, message).encode("utf-8"))
            except Exception:
                self.reply(503, "text/plain; charset=utf-8", b"Partnership pipeline temporarily unavailable")
            return
        self.reply(200, "text/html; charset=utf-8", page(message).encode("utf-8"))

    def reply(self, status, mime, payload):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; img-src data:; form-action 'self'")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, fmt, *args):
        pass


def initialize_research_batch():
    """Idempotent one-time import of verified public research, never approved."""
    if os.getenv("SDR_IMPORT_RESEARCH_BATCH_20261215", "false").lower() != "true":
        return
    if not os.getenv("DATABASE_URL") or psycopg is None:
        print("Research import skipped: durable database unavailable", flush=True)
        return
    import pathlib
    from postgres_sdr import validate
    batch_id = "founding20-2026-12-15-v1"
    try:
        path = pathlib.Path(__file__).resolve().parent / "research" / "founding20_prospects_20261215.json"
        items = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(items, list) or len(items) != 17:
            raise ValueError("Unexpected research batch size")
        items = [validate(row) for row in items]
        if len({r["email"] for r in items}) != len(items):
            raise ValueError("Duplicate research email")
        with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=5) as conn:
            # One transactional marker prevents re-seeding after an intentional deletion.
            with conn.cursor() as cur:
                cur.execute("""CREATE TABLE IF NOT EXISTS sdr_import_batches
                    (batch_id TEXT PRIMARY KEY, imported_at TIMESTAMPTZ NOT NULL DEFAULT now())""")
                cur.execute("SELECT 1 FROM sdr_import_batches WHERE batch_id=%s FOR UPDATE", (batch_id,))
                if cur.fetchone():
                    print("Founding 20 research batch already imported", flush=True)
                    return
                added = 0
                for row in items:
                    cur.execute("""INSERT INTO prospects
                        (practice_name,email,website,source_url,contact_name,
                         personalization,business_phone,county,approved,suppressed)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,false,
                                EXISTS(SELECT 1 FROM suppressions WHERE email=%s))
                        ON CONFLICT (email) DO NOTHING""",
                        tuple(row[k] for k in ("practice_name", "email", "website", "source_url",
                            "contact_name", "personalization", "business_phone", "county"))
                        + (row["email"],))
                    added += cur.rowcount
                cur.execute("INSERT INTO sdr_import_batches(batch_id) VALUES (%s)", (batch_id,))
            print("Founding 20 research records added unapproved: " + str(added), flush=True)
    except Exception:
        print("Founding 20 research import FAILED; no records committed", flush=True)


def startup_suppression_check():
    global PERSISTENCE_CHECK
    if os.getenv("SDR_VERIFY_PERSISTENCE", "false").lower() != "true":
        PERSISTENCE_CHECK = "Not enabled"
        return
    if not os.getenv("DATABASE_URL", "").strip() or psycopg is None:
        PERSISTENCE_CHECK = "Database unavailable"
        return
    try:
        from suppression import verify_persistence
        dburl = os.environ["DATABASE_URL"]
        verify_persistence(lambda: psycopg.connect(dburl, connect_timeout=5))
        PERSISTENCE_CHECK = "PASS"
        print("Suppression persistence check PASS", flush=True)
    except Exception:
        PERSISTENCE_CHECK = "FAILED"
        print("Suppression persistence check FAILED", flush=True)


if __name__ == "__main__":
    initialize_dev_schema()
    initialize_research_batch()
    startup_suppression_check()
    try:
        pipeline.initialize()
        # Verify the live read query and authenticated page fragment without modifying records.
        pipeline.render_pipeline(pipeline.load_pipeline(), csrf_token)
        print("Acquisition pipeline schema and dashboard read check PASS", flush=True)
    except Exception:
        print("Acquisition pipeline schema unavailable; existing dashboard preserved", flush=True)
    try:
        partner_pipeline.initialize()
        partner_rows = partner_pipeline.load()
        partner_pipeline.render(partner_rows, csrf_token)
        print("Partnership pipeline database and dashboard read check PASS; "+str(len(partner_rows))+" records", flush=True)
    except Exception:
        print("Partnership pipeline unavailable; existing dashboard preserved", flush=True)
    # The historical one-time campaign is retired; restarts never send email.
    ThreadingHTTPServer(("0.0.0.0", int(os.getenv("PORT", "10000"))), Handler).serve_forever()

