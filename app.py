"""Empathra's fictional-practice workflow. Start with python app.py."""
import base64
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import time
from itertools import groupby
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import confirmation_sms
from practice_brand import practice_name
from nexhealth import CheckError, Sandbox
from stedi_sandbox import check_aetna

ROOT = Path(__file__).resolve().parent
FIGMA_CALLER = ROOT / "figma-caller" / "dist"
PRACTICE_VIEWS = {
    "/queue": "dashboard", "/live-calls": "calls", "/scheduling": "schedule",
    "/providers": "providers", "/forms": "forms", "/settings": "settings",
    "/provider-mobile": "mobile",
}
PROVIDERS = {
    "maria": ("Maria Rivera, LCSW", "Anxiety, burnout, life transitions", "Aetna · Self-pay", "Aetna"),
    "james": ("James Chen, LMHC", "Relationships, couples, life transitions", "Cigna · Self-pay", "Cigna"),
    "sarah": ("Sarah Williams, LPC", "Grief, anxiety, depression", "Blue Cross · Self-pay", "Blue Cross"),
}
SCENARIOS = {
    "routine": ("New client · ready to book", "Jamie Brooks", "Anxiety", "Aetna"),
    "review": ("New client · fit review", "Alex Morgan", "Relationships", "Cigna"),
    "existing": ("Existing client · reschedule", "Casey Reed", "Existing appointment", "Blue Cross"),
    "handoff": ("Scripted urgent handoff", "Taylor Ellis", "Practice escalation requested", "—"),
}
DEMO_VISIT_CENTS = 12000
DEMO_DEPOSIT_CENTS = 2500
DEMO_PAYOUT_FEE_CENTS = 100
DEMO_COVERAGE = {
    "Aetna": "active",
    "Cigna": "needs review",
    "Blue Cross": "inactive",
    "Self-pay": "self-pay",
}
PHONE_INTENTS = {"new_client": "New-client intake", "reschedule": "Reschedule request", "staff": "Staff follow-up"}
STATUS = {
    "intake": "Intake link ready", "review": "Awaiting review", "ready": "Ready to book",
    "booked": "Booked", "declined": "Needs follow-up", "handoff": "Needs staff handoff",
    "acknowledged": "Handoff acknowledged",
}


@contextmanager
def database():
    connection = sqlite3.connect(os.environ.get("EMPATHRA_DB", str(ROOT / "alpha.sqlite3")))
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize():
    with database() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS requests (
                id TEXT PRIMARY KEY, session TEXT NOT NULL, scenario TEXT NOT NULL,
                state TEXT NOT NULL, provider TEXT, slot TEXT, booked_at TEXT
            );
            CREATE TABLE IF NOT EXISTS phone_calls (
                call_sid TEXT PRIMARY KEY, grant TEXT NOT NULL, expires INTEGER NOT NULL,
                connected INTEGER NOT NULL DEFAULT 0, intent TEXT
            );
            CREATE TABLE IF NOT EXISTS phone_intake_links (
                call_sid TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE
            );
            CREATE TABLE IF NOT EXISTS demo_payments (
                request_id TEXT PRIMARY KEY, receipt TEXT NOT NULL UNIQUE,
                amount_cents INTEGER NOT NULL, recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS nexhealth_bookings (
                request_id TEXT PRIMARY KEY, selected_time TEXT NOT NULL,
                appointment_id INTEGER, verified INTEGER NOT NULL DEFAULT 0
            );
            CREATE UNIQUE INDEX IF NOT EXISTS nexhealth_slot_once ON nexhealth_bookings(selected_time);
            CREATE TABLE IF NOT EXISTS demo_payouts (
                id TEXT PRIMARY KEY, session TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS demo_payout_items (
                request_id TEXT PRIMARY KEY REFERENCES demo_payments(request_id),
                payout_id TEXT NOT NULL REFERENCES demo_payouts(id),
                gross_cents INTEGER NOT NULL, fee_cents INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS stedi_results (
                request_id TEXT PRIMARY KEY, outcome TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS demo_coverage (
                request_id TEXT PRIMARY KEY, plan TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS call_usage (
                call_sid TEXT PRIMARY KEY, answered_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS patient_sessions (session TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS therapist_demo_links (
                token_hash TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE, expires INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS booking_texts (
                request_id TEXT PRIMARY KEY, status TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS appointment_links (
                request_id TEXT PRIMARY KEY, token_hash TEXT NOT NULL UNIQUE, expires INTEGER NOT NULL,
                reschedule_requested INTEGER
            );
            CREATE TABLE IF NOT EXISTS therapist_alerts (
                request_id TEXT PRIMARY KEY, status TEXT NOT NULL, message_sid TEXT, error_code INTEGER
            );
            CREATE TABLE IF NOT EXISTS phone_texts (
                call_sid TEXT PRIMARY KEY, token_hash TEXT NOT NULL UNIQUE,
                expires INTEGER NOT NULL, status TEXT NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS occupied_slot
            ON requests(session, provider, slot) WHERE state = 'booked';
        """)
        db.execute("BEGIN IMMEDIATE")
        columns = {row["name"] for row in db.execute("PRAGMA table_info(booking_texts)")}
        if "message_sid" not in columns:
            db.execute("ALTER TABLE booking_texts ADD COLUMN message_sid TEXT")
        if "error_code" not in columns:
            db.execute("ALTER TABLE booking_texts ADD COLUMN error_code INTEGER")
        phone_columns = {row["name"] for row in db.execute("PRAGMA table_info(phone_calls)")}
        if "caller_number" not in phone_columns:
            db.execute("ALTER TABLE phone_calls ADD COLUMN caller_number TEXT")
        link_columns = {row["name"] for row in db.execute("PRAGMA table_info(appointment_links)")}
        if "change_text_status" not in link_columns:
            db.execute("ALTER TABLE appointment_links ADD COLUMN change_text_status TEXT")


def slots():
    today = datetime.now(ZoneInfo("America/New_York")).date()
    weekdays = (today + timedelta(days=offset) for offset in range(1, 8))
    return [f"{day.isoformat()}T{hour}" for day in weekdays if day.weekday() < 5
            for hour in ("10:00", "14:00")]


def money(cents):
    return f"${cents // 100}.{cents % 100:02d}"


def self_pay(db, request_id):
    return db.execute("SELECT 1 FROM demo_coverage WHERE request_id = ? AND plan = 'Self-pay'",
                      (request_id,)).fetchone() is not None


def display_slot(value):
    return datetime.fromisoformat(value).strftime("%a, %b %d · %I:%M %p ET")


def esc(value):
    return html.escape(str(value), quote=True)


def form(action, label, hidden="", css=""):
    return (f'<form method="post" action="{action}">{hidden}'
            f'<button class="{css}">{label}</button></form>')


def field(name, value):
    return f'<input type="hidden" name="{name}" value="{esc(value)}">'


def provider_review_queue(provider):
    return f"/provider-mobile?provider={provider}" if provider in PROVIDERS else "/provider-mobile"


def card(title, body, eyebrow=""):
    kicker = f'<p class="eyebrow">{eyebrow}</p>' if eyebrow else ""
    return f'<section class="card">{kicker}<h2>{title}</h2>{body}</section>'


def page(title, body, intro="", *, view="calls", step=None):
    description = f'<p class="lede">{intro}</p>' if intro else ""
    logo = '<a class="brand" href="/"><img src="/assets/empathra-logo.png" alt="Empathra"></a>'
    identity = esc(practice_name())
    mark = esc(practice_name()[:1].upper())
    shell = (f'<header class="patient-header"><div class="practice-lockup">'
             f'<span class="practice-mark" aria-hidden="true">{mark}</span>'
             f'<strong>{identity}</strong></div></header>')
    progress = ""
    if view == "patient" and step is not None:
        stages = ("Counselor", "Practice review", "Appointment")
        items = "".join(f'<li{" aria-current=step" if index == step else ""}>{label}</li>'
                        for index, label in enumerate(stages))
        progress = f'<ol class="progress" aria-label="Intake progress">{items}</ol>'
    if view != "patient":
        dashboard_current = ' aria-current="page"' if view == "dashboard" else ""
        schedule_current = ' aria-current="page"' if view == "schedule" else ""
        remittance_current = ' aria-current="page"' if view == "remittance" else ""
        calls_current = ' aria-current="page"' if view == "calls" else ""
        shell = f"""
<aside class="sidebar">{logo}
  <nav aria-label="Practice navigation">
    <a href="/queue"{dashboard_current}>Dashboard</a>
    <a href="/scheduling"{schedule_current}>Scheduling</a>
    <a href="/remittance"{remittance_current}>Remittance</a>
    <a href="/"{calls_current}>Call scenarios</a>
  </nav>
</aside>
<header class="workspace-header">
  <span>Willow Creek Therapy</span>
  <div class="profile"><div><strong>S. Freud</strong><small>Practice Admin</small></div>
    <span class="avatar" aria-hidden="true">SF</span></div>
</header>"""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} | {identity if view == 'patient' else 'Empathra Alpha'}</title><link rel="stylesheet" href="/style.css">
{'<link rel="icon" href="/assets/empathra-mark.png">' if view != "patient" else ""}</head>
<body class="{view}">
{shell}
<main>{progress}<h1>{title}</h1>{description}{body}</main>
<footer>{"Fictional practice demo" if view == "patient" else "Empathra alpha · Fictional practice"}</footer>
</body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        line = re.sub(r"(/(?:handoff|therapist-demo|reschedule)/)[^\s]+", r"\1[redacted]", self.requestline)
        self.log_message('"%s" %s %s', line, str(code), str(size))

    def session(self):
        cookie = SimpleCookie()
        cookie.load(self.headers.get("Cookie", ""))
        existing = cookie.get("empathra_demo")
        if existing and re.fullmatch(r"[a-f0-9]{48}", existing.value):
            return existing.value
        return secrets.token_hex(24)

    def reply(self, body, code=200, mime="text/html; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        script_policy = "'self'"
        worker_policy = ""
        if getattr(self, "card_scan_page", False):
            worker_policy = "; worker-src 'self'"
        if getattr(self, "card_scan_worker", False):
            script_policy += " 'wasm-unsafe-eval'"
            worker_policy = "; connect-src 'self'"
        self.send_header("Content-Security-Policy",
                         f"default-src 'none'; img-src 'self' blob:; script-src {script_policy}; "
                         f"style-src 'self'; form-action 'self'; frame-ancestors 'none'{worker_policy}")
        self.send_header("Set-Cookie", f"empathra_demo={self.demo}; Path=/; HttpOnly; SameSite=Strict")
        self.end_headers()
        self.wfile.write(body.encode() if isinstance(body, str) else body)

    def redirect(self, path):
        self.send_response(303)
        self.send_header("Location", path)
        self.send_header("Set-Cookie", f"empathra_demo={self.demo}; Path=/; HttpOnly; SameSite=Strict")
        self.end_headers()

    def error_page(self, message, code):
        patient = getattr(self, "patient", False)
        back = "" if patient else "<p><a href='/'>Back to scenarios</a></p>"
        self.reply(page("Check this request", f"<p>{message}</p>{back}",
                        view="patient" if patient else "calls"), code)

    def patient_session(self):
        with database() as db:
            return db.execute("SELECT 1 FROM patient_sessions WHERE session = ?", (self.demo,)).fetchone() is not None

    def practice_access(self):
        key = os.environ.get("EMPATHRA_PRACTICE_ACCESS_KEY", "")
        if len(key) < 24:
            return False
        cookie = SimpleCookie()
        cookie.load(self.headers.get("Cookie", ""))
        signed = cookie.get("empathra_practice")
        if not signed or not re.fullmatch(r"[0-9]{10}\.[a-f0-9]{64}", signed.value):
            return False
        expires, signature = signed.value.split(".")
        expected = hmac.new(key.encode(), f"{self.demo}.{expires}".encode(), hashlib.sha256).hexdigest()
        return int(expires) > time.time() and hmac.compare_digest(signature, expected)

    def open_practice_access(self, data):
        key = os.environ.get("EMPATHRA_PRACTICE_ACCESS_KEY", "")
        submitted = data.get("access_key", [""])[0]
        if len(key) < 24 or not hmac.compare_digest(key.encode(), submitted.encode()):
            return self.error_page("Practice access could not be verified.", 403)
        expires = int(time.time()) + 8 * 3600
        signature = hmac.new(key.encode(), f"{self.demo}.{expires}".encode(), hashlib.sha256).hexdigest()
        self.send_response(303)
        destination = (provider_review_queue(data.get("provider", [""])[0])
                       if data.get("destination") == ["provider-review"] else "/live-calls")
        self.send_header("Location", destination)
        self.send_header("Set-Cookie", f"empathra_demo={self.demo}; Path=/; HttpOnly; SameSite=Strict")
        self.send_header("Set-Cookie", f"empathra_practice={expires}.{signature}; Path=/; HttpOnly; Secure; SameSite=Strict")
        self.end_headers()

    def confirmation_checkbox(self):
        if not getattr(self, "patient", False):
            return ""
        if not confirmation_sms.settings():
            return '<p>Text confirmation is unavailable. Your confirmation will appear here after booking.</p>'
        request = re.fullmatch(r"/request/([a-f0-9]{32})", urlsplit(self.path).path)
        if request:
            with database() as db:
                if db.execute("SELECT 1 FROM booking_texts WHERE request_id = ?", (request[1],)).fetchone():
                    return '<p>We’ll text your confirmation and reschedule link when your booking is complete.</p>'
        return ('<p><label><input type="checkbox" name="confirm_sms" value="yes"> '
                f'Text me a confirmation from {esc(practice_name())} at the number I called from, '
                'with a reschedule link and my test receipt if I pay a deposit. Message and data rates may apply. '
                'Reply STOP to opt out or HELP for help.</label></p>')

    def record_confirmation_consent(self, db, request_id, agreed):
        if agreed and getattr(self, "patient", False) and confirmation_sms.settings():
            db.execute("INSERT OR IGNORE INTO booking_texts(request_id, status) VALUES (?, 'pending')", (request_id,))

    def patient_sms_settings(self, db, request_id):
        call = db.execute(
            """SELECT caller_number FROM phone_intake_links JOIN phone_calls USING (call_sid)
               WHERE request_id = ?""", (request_id,)).fetchone()
        return confirmation_sms.settings(call["caller_number"]) if call else None

    def dispatch_confirmation(self, request_id):
        token = secrets.token_urlsafe(32)
        with database() as db:
            config = self.patient_sms_settings(db, request_id)
            if not config:
                return
            claimed = db.execute(
                """UPDATE booking_texts SET status = 'sending' WHERE request_id = ? AND status = 'pending'
                   AND EXISTS(SELECT 1 FROM requests WHERE id = ? AND state = 'booked' AND booked_at IS NOT NULL)""",
                (request_id, request_id)).rowcount
            if claimed:
                db.execute("INSERT INTO appointment_links(request_id, token_hash, expires) VALUES (?, ?, ?)",
                           (request_id, hashlib.sha256(token.encode()).hexdigest(), int(time.time()) + 14 * 86400))
        if claimed:
            with database() as db:
                booking = db.execute(
                    """SELECT scenario, slot, receipt, amount_cents FROM requests LEFT JOIN demo_payments
                       ON demo_payments.request_id = requests.id WHERE requests.id = ?""", (request_id,)).fetchone()
            link = f"{confirmation_sms.public_origin()}/reschedule/{token}"
            status, sid, error_code = confirmation_sms.send(
                config, reschedule_url=link, receipt=booking if booking["receipt"] else None,
                changed_time=display_slot(booking["slot"]) if booking["scenario"] == "existing" else None)
            with database() as db:
                db.execute("UPDATE booking_texts SET status = ?, message_sid = ?, error_code = ? WHERE request_id = ?",
                           (status, sid, error_code, request_id))

    def dispatch_therapist_alert(self, request_id):
        with database() as db:
            row = db.execute("SELECT provider FROM requests WHERE id = ? AND state = 'review'", (request_id,)).fetchone()
            if not row:
                return
            provider = row["provider"]
            config = confirmation_sms.therapist_settings(provider)
            if not config:
                return
            claimed = db.execute(
                """UPDATE therapist_alerts SET status = 'sending'
                   WHERE request_id = ? AND status = 'pending' AND EXISTS(
                       SELECT 1 FROM requests WHERE id = ? AND state = 'review')""",
                (request_id, request_id)).rowcount
        if claimed:
            status, sid, error_code = confirmation_sms.send_therapist_alert(config, provider)
            with database() as db:
                db.execute("UPDATE therapist_alerts SET status = ?, message_sid = ?, error_code = ? WHERE request_id = ?",
                           (status, sid, error_code, request_id))

    def confirmation_status(self, db, request_id):
        row = db.execute("SELECT status, message_sid, error_code FROM booking_texts WHERE request_id = ?",
                         (request_id,)).fetchone()
        if row:
            status, sid, error_code = row
            details = ""
            config = confirmation_sms.settings()
            if sid and config and status == "queued" and getattr(self, "patient", False):
                if urlsplit(self.path).query == "check-text=1":
                    checked = confirmation_sms.check_delivery(config, sid)
                    if checked:
                        status, error_code = checked
                        db.execute("UPDATE booking_texts SET status = ?, error_code = ? WHERE request_id = ? AND status = 'queued'",
                                   (status, error_code, request_id))
                    else:
                        details = '<p>Could not check delivery right now.</p>'
                if status == "queued":
                    details += f'<p><a href="/request/{request_id}?check-text=1">Check text delivery</a></p>'
            if status == "failed" and error_code:
                details += f'<p>Messaging error {int(error_code)}.</p>'
            messages = {
                "queued": "Confirmation text queued for delivery.",
                "delivered": "The carrier reported that the confirmation text was delivered.",
                "failed": "The confirmation text could not be delivered.",
                "unknown": "We could not verify that the confirmation text was sent.",
                "pending": "The confirmation text is pending.",
                "sending": "Confirmation text is being sent.",
            }
            return f'<p role="status">{messages[status]}</p>{details}' if status in messages else ""
        if getattr(self, "patient", False):
            if confirmation_sms.settings():
                consent_note = (f'<p>{esc(practice_name())} will send one text with a reschedule link to the number you called from. '
                                'Message and data rates may apply. Reply STOP to opt out or HELP for help.</p>')
                return ('<p role="status">No confirmation text was requested.</p>' +
                        form(f"/request/{request_id}/confirmation-text", "Text my confirmation",
                             consent_note + field("confirm_sms", "yes")))
            return '<p role="status">Text confirmation is unavailable.</p>'
        return ""

    def do_GET(self):
        self.demo = self.session()
        path = urlsplit(self.path).path
        if (manage := re.fullmatch(r"/reschedule/([a-zA-Z0-9_-]{43})", path)):
            return self.appointment_reschedule(manage[1])
        if path == "/therapist-demo":
            return self.reply(page(
                "Therapist phone demo", card("New client review", form(path, "Start demo")),
                "Try approving a fictional intake request from your phone.", view="patient"))
        if (preview := re.fullmatch(r"/therapist-demo/([a-zA-Z0-9_-]{43})", path)):
            return self.therapist_demo(preview[1])
        ocr_assets = {
            "/figma-caller/ocr/worker.min.js": "text/javascript",
            "/figma-caller/ocr/tesseract-core-lstm.wasm.js": "text/javascript",
            "/figma-caller/ocr/eng.traineddata.gz": "application/octet-stream",
        }
        if path in ocr_assets:
            asset = FIGMA_CALLER / "ocr" / path.rsplit("/", 1)[1]
            if asset.is_file():
                self.card_scan_worker = asset.name == "worker.min.js"
                return self.reply(asset.read_bytes(), mime=ocr_assets[path])
            return self.error_page("This asset could not be found.", 404)
        if re.fullmatch(r"/figma-caller/assets/[a-zA-Z0-9_.-]+\.(js|css)", path):
            asset = FIGMA_CALLER / "assets" / path.rsplit("/", 1)[1]
            if asset.is_file():
                mime = "text/javascript" if asset.suffix == ".js" else "text/css"
                return self.reply(asset.read_bytes(), mime=mime)
            return self.error_page("This asset could not be found.", 404)
        handoff = re.fullmatch(r"/handoff/([a-zA-Z0-9_-]{43})", path)
        if handoff:
            body = form(path, "Open my request")
            if confirmation_sms.settings():
                notice = (f'<p>{esc(practice_name())} can send one appointment confirmation with a reschedule link '
                          'and any test deposit receipt to the number you called from. Message and data rates may apply. '
                          'Reply STOP to opt out or HELP for help.</p>')
                body = (notice + form(path, "Open request and get a confirmation text", field("confirm_sms", "yes")) +
                        form(path, "Open request without confirmation texts", css="secondary"))
            return self.reply(page("Continue your request",
                                   card(esc(practice_name()), body),
                                   "Fictional demo. Use sample information only.", view="patient"))
        if path == "/style.css":
            return self.reply((ROOT / "style.css").read_text(), mime="text/css")
        if re.fullmatch(r"/assets/(empathra-logo|empathra-mark|maria|james|sarah)\.png", path):
            return self.reply((ROOT / path.lstrip("/")).read_bytes(), mime="image/png")
        self.patient = self.patient_session()
        if path == "/provider-review":
            provider = parse_qs(urlsplit(self.path).query).get("provider", [""])[0]
            provider = provider if provider in PROVIDERS else ""
            if self.practice_access():
                return self.redirect(provider_review_queue(provider))
            if len(os.environ.get("EMPATHRA_PRACTICE_ACCESS_KEY", "")) < 24:
                return self.reply(page("Practice access unavailable", card(
                    "Provider review", "<p>Contact the practice administrator for access.</p>"), view="patient"), 403)
            password = ('<p><label>Practice access key '
                        '<input name="access_key" type="password" required autocomplete="current-password"></label></p>')
            return self.reply(page("Open the practice review queue", card(
                "Provider sign-in", form("/practice-access", "Open review queue",
                                         password + field("destination", "provider-review") +
                                         field("provider", provider))), view="patient"))
        if (self.patient and not re.fullmatch(r"/request/[a-f0-9]{32}", path)
                and not (path in PRACTICE_VIEWS and self.practice_access())):
            return self.error_page("Open the link from your text to continue.", 403)
        if path == "/":
            descriptions = [
                "Capture intake, select a counselor, and confirm an appointment.",
                "Route a fit question for provider review, then release booking on approval.",
                "Move an existing visit and release the original time.",
                "Create a staff task and acknowledge the handoff.",
            ]
            cards = "".join(card(data[0], f"<p>{description}</p>" +
                                 form("/start", "Run scenario", field("scenario", key)))
                            for (key, data), description in zip(SCENARIOS.items(), descriptions))
            return self.reply(page("From first call to next step", f"<div class='grid'>{cards}</div>",
                                   "Run a call scenario and follow it through intake, review, or scheduling."))
        with database() as db:
            if path in PRACTICE_VIEWS:
                practice_access = self.practice_access()
                rows = db.execute(
                    """SELECT requests.*, demo_coverage.plan AS coverage_plan,
                              stedi_results.outcome AS stedi_outcome, demo_payments.amount_cents AS payment_amount,
                              nexhealth_bookings.appointment_id AS nex_id, appointment_links.reschedule_requested,
                              therapist_alerts.status AS therapist_alert_status FROM requests
                       LEFT JOIN demo_coverage ON demo_coverage.request_id = requests.id
                       LEFT JOIN stedi_results ON stedi_results.request_id = requests.id
                       LEFT JOIN demo_payments ON demo_payments.request_id = requests.id
                       LEFT JOIN nexhealth_bookings ON nexhealth_bookings.request_id = requests.id AND nexhealth_bookings.verified = 1
                       LEFT JOIN appointment_links ON appointment_links.request_id = requests.id
                       LEFT JOIN therapist_alerts ON therapist_alerts.request_id = requests.id
                       WHERE session = ? OR (? AND EXISTS(
                           SELECT 1 FROM phone_intake_links WHERE request_id = requests.id))
                       ORDER BY requests.rowid DESC""",
                                  (self.demo, practice_access)).fetchall()
                phone = db.execute(
                    """SELECT calls.call_sid, calls.intent, requests.id, requests.session, requests.state, requests.slot,
                              usage.answered_at,
                              EXISTS(SELECT 1 FROM phone_texts AS texts WHERE texts.call_sid = calls.call_sid
                                     AND texts.status IN ('sending', 'queued') AND texts.expires >= unixepoch()) AS text_pending
                       FROM phone_calls AS calls
                       LEFT JOIN phone_intake_links AS links ON links.call_sid = calls.call_sid
                       LEFT JOIN requests ON requests.id = links.request_id
                       LEFT JOIN call_usage AS usage ON usage.call_sid = calls.call_sid
                       WHERE calls.intent IS NOT NULL ORDER BY calls.rowid DESC LIMIT 20"""
                ).fetchall()
                dashboard = FIGMA_CALLER / "dashboard.html"
                if dashboard.is_file():
                    today = datetime.now(ZoneInfo("America/New_York"))
                    month_start = today.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
                    count = db.execute("SELECT count(*) FROM call_usage WHERE answered_at >= ? AND answered_at <= ?",
                                       (int(month_start.timestamp()), int(today.timestamp()))).fetchone()[0]
                    model = self.dashboard_data(rows, phone, today.strftime("%B"), count)
                    model.update({
                        "view": PRACTICE_VIEWS[path], "practice": practice_name(), "today": today.date().isoformat(),
                        "providers": [{"id": ident, "name": provider[0], "specialties": provider[1],
                                       "payment": provider[2]} for ident, provider in PROVIDERS.items()],
                        "practiceAccess": practice_access,
                        "canSignIn": len(os.environ.get("EMPATHRA_PRACTICE_ACCESS_KEY", "")) >= 24,
                        "handoffEnabled": os.environ.get("EMPATHRA_SMS_ENABLED") == "1",
                        "confirmationEnabled": bool(confirmation_sms.settings()),
                        "nexHealthEnabled": os.environ.get("EMPATHRA_NEXHEALTH_SANDBOX") == "1",
                    })
                    return self.reply(dashboard.read_text().replace(
                        "EMPATHRA_DASHBOARD_DATA", esc(json.dumps(model))))
                return self.reply(self.schedule([row for row in rows if row["state"] == "booked"])
                                  if path == "/scheduling" else self.queue(rows, phone))
            if path == "/remittance":
                return self.reply(self.remittance(db))
            match = re.fullmatch(r"/request/([a-f0-9]{32})", path)
            if match:
                row = db.execute("SELECT * FROM requests WHERE id = ? AND session = ?",
                                 (match[1], self.demo)).fetchone()
                if row:
                    return self.reply(self.request_page(db, row))
        self.error_page("This request could not be found.", 404)

    def dashboard_data(self, rows, phone, month, calls):
        requests = []
        appointments = []
        requests_by_id = {}
        for row in rows:
            path = f'/request/{row["id"]}'
            _, name, need, insurance = SCENARIOS[row["scenario"]]
            provider = PROVIDERS[row["provider"]][0] if row["provider"] else ""
            plan = row["coverage_plan"]
            if plan:
                outcome = DEMO_COVERAGE[plan]
                insurance = "Self-pay selected" if outcome == "self-pay" else f"{plan} · simulated eligibility {outcome}"
                if plan == "Aetna" and row["stedi_outcome"]:
                    insurance = f"Aetna · Stedi sandbox result {row['stedi_outcome']}"
            payment = ""
            if row["payment_amount"] is not None:
                payment = f"Test deposit received · {money(row['payment_amount'])}"
            elif plan == "Self-pay" and row["state"] == "ready":
                payment = f"Test deposit due · {money(DEMO_DEPOSIT_CENTS)}"
            nex = f'NexHealth sandbox #{row["nex_id"]}' if row["nex_id"] else ""
            actions = ([{"label": "Open caller view", "path": path}] if row["session"] == self.demo else [])
            if row["state"] == "review":
                actions[:0] = [{"label": label, "path": path + "/" + label.lower()}
                               for label in ("Approve", "Decline")]
            elif row["state"] == "handoff":
                actions.insert(0, {"label": "Acknowledge handoff", "path": path + "/acknowledge"})
            status = "Reschedule requested" if row["reschedule_requested"] else STATUS[row["state"]]
            alert = {
                "queued": "Therapist text queued", "delivered": "Therapist text delivered",
                "failed": "Therapist text failed", "unknown": "Therapist text status unconfirmed",
            }.get(row["therapist_alert_status"])
            item = {"title": name, "detail": " · ".join(x for x in (need, insurance, provider, payment, nex, alert) if x),
                    "status": status, "actions": actions, "provider": row["provider"],
                    "state": row["state"], "needs": need}
            requests.append(item)
            requests_by_id[row["id"]] = item
            if row["state"] == "booked" and row["slot"]:
                appointments.append({"title": name, "detail": f'{display_slot(row["slot"])} · {provider}',
                                     "status": status, "actions": actions, "slot": row["slot"],
                                     "provider": row["provider"], "payment": payment or nex})

        activity = []
        for row in phone:
            actions = []
            if row["id"]:
                linked = requests_by_id.get(row["id"])
                status = linked["status"] if linked else STATUS[row["state"]]
                if linked:
                    actions = linked["actions"]
            elif row["text_pending"]:
                status = "Waiting for caller to open text link"
            elif row["intent"] in {"new_client", "reschedule"}:
                status = "Caller flow ready"
                actions.append({"label": "Open caller flow", "path": "/phone-intake", "call": row["call_sid"]})
            else:
                status = "Needs staff follow-up"
            activity.append({"title": PHONE_INTENTS[row["intent"]], "status": status, "actions": actions,
                             "detail": requests_by_id.get(row["id"], {}).get("detail", ""),
                             "time": (datetime.fromtimestamp(row["answered_at"], ZoneInfo("America/New_York"))
                                      .strftime("%b %d · %I:%M %p ET") if row["answered_at"] else ""),
                             "state": row["state"] or row["intent"]})

        unhandled = sum(row["intent"] == "staff" for row in phone)
        return {
            "month": month, "calls": calls, "booked": len(appointments),
            "review": sum(row["state"] == "review" for row in rows),
            "attention": unhandled + sum(row["state"] in {"declined", "handoff"} or bool(row["reschedule_requested"]) for row in rows),
            "callActivity": activity, "requests": requests,
            "appointments": sorted(appointments, key=lambda item: item["slot"]),
        }

    def queue(self, rows, phone):
        cards = []
        for row in rows:
            _, name, need, insurance = SCENARIOS[row["scenario"]]
            path = f'/request/{row["id"]}'
            detail = f"<p>{need} · {insurance}</p>"
            if row["provider"]:
                detail += f'<p>{PROVIDERS[row["provider"]][0]}</p>'
            if row["slot"]:
                detail += f'<p>{display_slot(row["slot"])}</p>'
            if row["state"] == "review":
                detail += ('<div class="actions">' + form(path + "/approve", "Approve") +
                           form(path + "/decline", "Decline", css="secondary") + "</div>")
            if row["state"] == "handoff":
                detail += form(path + "/acknowledge", "Acknowledge handoff")
            detail += f"<p><a href='{path}'>Open caller view</a></p>"
            cards.append(card(name, detail, STATUS[row["state"]]))
        body = '<div class="grid">' + "".join(cards) + "</div>" if cards else "<p>No intake requests yet.</p>"
        metrics = (
            ("Intake requests", len(rows), "blue"),
            ("Appointments booked", sum(row["state"] == "booked" for row in rows), "green"),
            ("Awaiting review", sum(row["state"] == "review" for row in rows), "purple"),
            ("Needs attention", sum(row["state"] in {"declined", "handoff"} for row in rows), "orange"),
        )
        summary = "".join(f'<div class="metric {color}"><span>{label}</span><strong>{count}</strong></div>'
                          for label, count, color in metrics)
        content = f'<div class="metrics">{summary}</div><h2 class="section-heading">Practice queue</h2>{body}'
        if phone:
            entries = []
            for row in phone:
                label = PHONE_INTENTS[row["intent"]]
                if row["id"] is None and row["text_pending"]:
                    detail = "Waiting for caller to open text link"
                elif row["id"] is None and row["intent"] in {"new_client", "reschedule"}:
                    detail = form("/phone-intake", "Open caller flow", field("call_sid", row["call_sid"]))
                elif row["id"] and row["session"] == self.demo:
                    status = STATUS[row["state"]]
                    time_label = f' · {display_slot(row["slot"])}' if row["slot"] else ""
                    detail = f'<a href="/request/{row["id"]}">{status}</a>{time_label}'
                elif row["id"]:
                    detail = STATUS[row["state"]]
                else:
                    detail = "Needs staff follow-up"
                entries.append(f'<li class="appointment"><strong>{label}</strong><div>{detail}</div></li>')
            content += card("Emma phone requests",
                            '<ul class="appointment-list">' + "".join(entries) + "</ul>",
                            "Fictional test calls")
        return page("Practice dashboard", content,
                    "Review intake requests, see bookings, and acknowledge handoffs.", view="dashboard")

    def unpaid_deposits(self, db, cutoff):
        return db.execute(
            """SELECT payments.rowid AS sequence, payments.request_id, payments.receipt, payments.amount_cents
               FROM demo_payments AS payments JOIN requests ON requests.id = payments.request_id
               LEFT JOIN demo_payout_items AS items ON items.request_id = payments.request_id
               WHERE requests.session = ? AND items.request_id IS NULL AND payments.rowid <= ?
               ORDER BY payments.rowid""", (self.demo, cutoff)).fetchall()

    def remittance(self, db):
        deposits = self.unpaid_deposits(db, 2**63 - 1)
        pending = '<p>No test deposits are awaiting payout.</p>'
        if deposits:
            gross = sum(row["amount_cents"] for row in deposits)
            fees = sum(min(DEMO_PAYOUT_FEE_CENTS, row["amount_cents"]) for row in deposits)
            pending = (f'<p>{len(deposits)} test deposit(s) · Gross {money(gross)} · '
                       f'Sample fees {money(fees)} · Net {money(gross - fees)}</p>' +
                       form("/remittance/payout", "Create simulated payout", field("cutoff", deposits[-1]["sequence"])))
        payouts = db.execute(
            """SELECT payouts.id, payouts.created_at, items.gross_cents, items.fee_cents, payments.receipt
               FROM demo_payouts AS payouts JOIN demo_payout_items AS items ON items.payout_id = payouts.id
               JOIN demo_payments AS payments ON payments.request_id = items.request_id
               WHERE payouts.session = ? ORDER BY payouts.rowid DESC, payments.rowid""",
            (self.demo,)).fetchall()
        history = []
        for reference, items in groupby(payouts, key=lambda row: row["id"]):
            lines = list(items)
            gross = sum(row["gross_cents"] for row in lines)
            fees = sum(row["fee_cents"] for row in lines)
            receipts = "".join(
                f'<tr><th scope="row">{esc(row["receipt"])}</th><td>{money(row["gross_cents"])}</td>'
                f'<td>{money(row["fee_cents"])}</td><td>{money(row["gross_cents"] - row["fee_cents"])}</td></tr>'
                for row in lines)
            body = (f'<p>Gross {money(gross)} · Sample fees {money(fees)} · Net {money(gross - fees)}</p>'
                    '<div class="table-scroll"><table class="ledger"><thead><tr><th scope="col">Receipt</th>'
                    '<th scope="col">Gross</th><th scope="col">Fee</th><th scope="col">Net</th>'
                    f'</tr></thead><tbody>{receipts}</tbody></table></div>')
            history.append(card(esc(reference), body, "Simulated payout"))
        return page("Remittance", '<div class="schedule-days">' + card("Awaiting payout", pending) +
                    ("".join(history) or card("Payout history", "<p>No simulated payouts yet.</p>")) + "</div>",
                    "Reconcile test patient deposits to a practice payout. No funds are transferred.",
                    view="remittance")

    def create_payout(self, db, cutoff):
        if not re.fullmatch(r"[0-9]{1,18}", cutoff):
            return None
        deposits = self.unpaid_deposits(db, int(cutoff))
        if deposits:
            reference = "PAYOUT-DEMO-" + secrets.token_hex(5).upper()
            db.execute("INSERT INTO demo_payouts(id, session) VALUES (?, ?)", (reference, self.demo))
            db.executemany("INSERT INTO demo_payout_items VALUES (?, ?, ?, ?)",
                           [(row["request_id"], reference, row["amount_cents"],
                             min(DEMO_PAYOUT_FEE_CENTS, row["amount_cents"])) for row in deposits])
        return "/remittance"

    def schedule(self, rows):
        days = []
        for date, appointments in groupby(rows, key=lambda row: row["slot"][:10]):
            items = []
            for row in appointments:
                name = SCENARIOS[row["scenario"]][1]
                provider = PROVIDERS[row["provider"]][0]
                time = datetime.fromisoformat(row["slot"]).strftime("%I:%M %p ET")
                items.append(f'<li class="appointment"><time>{time}</time>'
                             f'<div><strong>{name}</strong><span>{provider}</span></div>'
                             f'<a href="/request/{row["id"]}">View appointment</a></li>')
            label = datetime.fromisoformat(date).strftime("%A, %B %d")
            days.append(card(label, '<ul class="appointment-list">' + "".join(items) + "</ul>"))
        empty = '<p>No appointments booked yet. <a href="/">Run a call scenario</a> to book one.</p>'
        return page("Scheduling", '<div class="schedule-days">' + ("".join(days) or empty) + "</div>",
                    "Confirmed appointments for this demo practice. All times are Eastern.", view="schedule")

    def request_page(self, db, row):
        _, name, need, insurance = SCENARIOS[row["scenario"]]
        state = row["state"]
        path = f'/request/{row["id"]}'
        if state == "intake":
            phone = db.execute("SELECT 1 FROM phone_intake_links WHERE request_id = ?", (row["id"],)).fetchone()
            if phone and (FIGMA_CALLER / "index.html").is_file():
                selection = db.execute("SELECT plan FROM demo_coverage WHERE request_id = ?",
                                       (row["id"],)).fetchone()
                plan = selection["plan"] if selection else None
                outcome = DEMO_COVERAGE.get(plan)
                stedi = db.execute("SELECT outcome FROM stedi_results WHERE request_id = ?",
                                   (row["id"],)).fetchone() if plan == "Aetna" else None
                if stedi:
                    outcome = stedi["outcome"]
                notes = {
                    "active": f"{plan} returned active in the demo check. Coverage and costs can vary.",
                    "needs review": f"{plan} needs practice review before booking.",
                    "unavailable": "The demo coverage check was unavailable. Practice review is required before booking.",
                    "self-pay": f"Demo self-pay visit {money(DEMO_VISIT_CENTS)} · {money(DEMO_DEPOSIT_CENTS)} test deposit at booking.",
                }
                model = {
                    "choose": outcome in {None, "inactive"} or urlsplit(self.path).query == "coverage=change",
                    "inactive": outcome == "inactive", "options": list(DEMO_COVERAGE),
                    "allowed": [key for key, provider in PROVIDERS.items()
                                if outcome == "self-pay" or provider[3] == plan],
                    "practice": practice_name(),
                    "note": notes.get(outcome, ""),
                }
                self.card_scan_page = model["choose"]
                return ((FIGMA_CALLER / "index.html").read_text()
                        .replace("EMPATHRA_REQUEST_ID", row["id"])
                        .replace("EMPATHRA_COVERAGE_DATA", esc(json.dumps(model)))
                        .replace("EMPATHRA_PRACTICE_TITLE", esc(practice_name())))
            providers = []
            for key, (provider, specialties, payment, plan) in PROVIDERS.items():
                available = plan == insurance
                caption = "Listed plan match" if available else "Self-pay option"
                display_name, credentials = provider.split(", ")
                profile = (f'<div class="provider-profile"><img src="/assets/{key}.png" alt="">'
                           f'<div><h2>{display_name}</h2><strong>{credentials}</strong>'
                           f'<p>{specialties}</p></div></div>')
                payment_tags = "".join(f'<span>{option}</span>' for option in payment.split(" · "))
                providers.append(f'<section class="card"><p class="eyebrow">{caption}</p>{profile}'
                                 f'<div class="payment-tags">{payment_tags}</div>' +
                                 form(path + "/choose", "Select counselor", field("provider", key)) + "</section>")
            body = ("<p class='notice'>Simulated SMS · Your counselor selection link is open. "
                    "Listed plans are subject to verification.</p><div class='grid'>" +
                    "".join(providers) + "</div>")
            return page("Choose a counselor", body, f"{name} · {need} · {insurance}", view="patient", step=0)
        if state in {"ready", "booked"}:
            remote = db.execute("SELECT * FROM nexhealth_bookings WHERE request_id = ?", (row["id"],)).fetchone()
            if remote or (state == "ready" and self.nex_eligible(db, row)):
                return self.nex_page(row, remote)
            provider = PROVIDERS[row["provider"]][0]
            rescheduling = row["scenario"] == "existing" and row["booked_at"] is None
            if state == "booked" and not rescheduling:
                details = (f'<p>{esc(provider)}</p>'
                           f'<p class="notice">Your demo appointment is confirmed for {display_slot(row["slot"])}.</p>'
                           f'{self.confirmation_status(db, row["id"])}')
                payment = db.execute("SELECT receipt, amount_cents FROM demo_payments WHERE request_id = ?",
                                     (row["id"],)).fetchone()
                if payment:
                    details += (f'<p>Test deposit recorded: <strong>{money(payment["amount_cents"])}</strong> '
                                f'· Receipt {esc(payment["receipt"])}. No money moved.</p>')
                return page("Appointment confirmed", card(esc(name), details), view="patient")

            occupied = {record["slot"] for record in db.execute(
                "SELECT slot FROM requests WHERE session = ? AND provider = ? AND state = 'booked'",
                (self.demo, row["provider"]))}
            choices = []
            for date, times in groupby((slot for slot in slots() if slot not in occupied),
                                       key=lambda slot: slot[:10]):
                label = datetime.fromisoformat(date).strftime("%A, %B %d")
                options = "".join(f'<label class="slot-option"><input type="radio" name="slot" required '
                                  f'value="{slot}"><span>{datetime.fromisoformat(slot):%I:%M %p}</span></label>'
                                  for slot in times)
                choices.append(f'<div class="slot-day"><h3>{label}</h3><div class="slot-grid">{options}</div></div>')
            body = f"<p>{provider}</p>"
            if rescheduling:
                body += f'<p class="notice">Current appointment: {display_slot(row["slot"])}.</p>'
            label = "Reschedule appointment" if state == "booked" else "Confirm appointment"
            if state == "ready" and self_pay(db, row["id"]):
                label = "Review test payment"
                body += (f'<p class="notice">Demo visit: {money(DEMO_VISIT_CENTS)}. '
                         f'Test deposit due at booking: {money(DEMO_DEPOSIT_CENTS)}.</p>')
                query = parse_qs(urlsplit(self.path).query)
                selected = query.get("checkout", [""])[0]
                if selected and selected in slots() and selected not in occupied:
                    declined = query.get("declined") == ["1"]
                    return self.checkout(row, selected, declined)
                if selected:
                    body += '<p role="status">That time is unavailable. Choose another appointment.</p>' 
            if choices:
                body += (f'<form method="post" action="{path}/book">'
                         f'<fieldset class="slot-picker"><legend>Available appointments · Eastern time</legend>'
                         f'{"".join(choices)}</fieldset>{field("previous", row["slot"] or "")}'
                         f'{self.confirmation_checkbox() if rescheduling or not self_pay(db, row["id"]) else ""}'
                         f'<button>{label}</button></form>')
            else:
                body += "<p>No demo appointments are available.</p>"
            return page("Reschedule appointment" if rescheduling else STATUS[state], card(name, body),
                        view="patient", step=2)
        messages = {
            "review": "Your counselor request is in the practice queue. Booking opens after approval.",
            "declined": "The practice will follow up about another option.",
            "handoff": "A task is waiting for the practice to acknowledge in this scripted scenario.",
            "acknowledged": "The practice acknowledged the simulated handoff.",
        }
        return page(STATUS[state], card(name, f'<p>{messages[state]}</p>'),
                    view="patient", step=1 if state in {"review", "declined"} else None)

    def nex_eligible(self, db, row):
        return (os.environ.get("EMPATHRA_NEXHEALTH_SANDBOX") == "1" and row["provider"] == "maria"
                and db.execute("SELECT 1 FROM demo_coverage WHERE request_id = ? AND plan = 'Aetna'",
                               (row["id"],)).fetchone())

    def nex_page(self, row, remote):
        path = f'/request/{row["id"]}'
        if remote:
            if remote["verified"]:
                message = (f'<p>Demo appointment #{remote["appointment_id"]}</p>'
                           f'<p>{display_slot(row["slot"])}</p>')
                with database() as db:
                    message += self.confirmation_status(db, row["id"])
                return page("Appointment confirmed", card("Maria Rivera, LCSW", message), view="patient")
            message = "<p>A prior booking attempt needs verification before you book again.</p>"
            if remote["appointment_id"]:
                message += form(path + "/nex-verify", "Check booking")
            return page("Booking needs verification", card("Appointment status", message), view="patient", step=2)
        try:
            available = Sandbox().openings()
        except (CheckError, KeyError, TypeError, ValueError):
            available = {}
            message = "<p>Could not load appointment times. Refresh to try again.</p>"
        else:
            message = "<p>No 30-minute openings were returned for the next seven days.</p>"
        if available:
            options = "".join(
                f'<label class="slot-option"><input type="radio" name="slot" required value="{esc(slot)}">'
                f'<span>{display_slot(datetime.fromisoformat(slot).astimezone(ZoneInfo("America/New_York")).isoformat())}</span></label>'
                for slot in list(available)[:12])
            message = (f'<form method="post" action="{path}/nex-book"><fieldset class="slot-picker">'
                       f'<legend>Available times · Eastern</legend><div class="slot-grid">{options}</div>'
                       f'</fieldset>{self.confirmation_checkbox()}<button>Confirm appointment</button></form>')
        return page("Choose an appointment", card("Maria Rivera, LCSW", message),
                    "Demo appointments are shown in Eastern time.", view="patient", step=2)

    def nex_book(self, request_id, selected, verify_only, consent):
        path = f"/request/{request_id}"
        with database() as db:
            row = db.execute("SELECT * FROM requests WHERE id = ? AND session = ?",
                             (request_id, self.demo)).fetchone()
            if not row:
                return self.error_page("This request could not be found.", 404)
            remote = db.execute("SELECT * FROM nexhealth_bookings WHERE request_id = ?", (request_id,)).fetchone()
            if remote and (remote["verified"] or not verify_only):
                return self.redirect(path)
            if verify_only and (not remote or not remote["appointment_id"]):
                return self.error_page("No appointment ID is available to verify.", 409)
            if not remote and (row["state"] != "ready" or not self.nex_eligible(db, row)):
                return self.error_page("Online booking is unavailable for this request.", 409)
        try:
            sandbox = Sandbox()
            if remote:
                selected = remote["selected_time"]
                appointment = remote["appointment_id"]
            else:
                room = sandbox.openings().get(selected)
                if not room:
                    return self.redirect(path)
                patient = sandbox.patient()
                with database() as db:
                    db.execute("BEGIN IMMEDIATE")
                    current = db.execute("SELECT state FROM requests WHERE id = ?", (request_id,)).fetchone()
                    if current["state"] != "ready":
                        return self.redirect(path)
                    inserted = db.execute(
                        "INSERT OR IGNORE INTO nexhealth_bookings(request_id, selected_time) VALUES (?, ?)",
                        (request_id, selected)).rowcount
                    if inserted:
                        self.record_confirmation_consent(db, request_id, consent)
                if not inserted:
                    return self.error_page("This appointment or time is already being processed. Open the request to see its status.", 409)
                appointment = sandbox.create(selected, room, patient, f"Empathra sandbox {request_id}")
                with database() as db:
                    db.execute("UPDATE nexhealth_bookings SET appointment_id = ? WHERE request_id = ?",
                               (appointment, request_id))
            if sandbox.verify(appointment, selected):
                slot = datetime.fromisoformat(selected).astimezone(ZoneInfo("America/New_York")).strftime("%Y-%m-%dT%H:%M")
                with database() as db:
                    db.execute("UPDATE requests SET state = 'booked', slot = ?, booked_at = CURRENT_TIMESTAMP WHERE id = ?",
                               (slot, request_id))
                    db.execute("UPDATE nexhealth_bookings SET verified = 1 WHERE request_id = ?", (request_id,))
                self.dispatch_confirmation(request_id)
        except (CheckError, ValueError, TypeError, KeyError, sqlite3.IntegrityError):
            return self.error_page("The booking could not be confirmed. Open the request to check its status before retrying.", 502)
        return self.redirect(path)

    def checkout(self, row, slot, declined):
        route = f'/request/{row["id"]}/book'
        hidden = field("slot", slot) + field("previous", "")
        body = (f'<p>{PROVIDERS[row["provider"]][0]} · {display_slot(slot)}</p>'
                f'<p>Visit {money(DEMO_VISIT_CENTS)} · Test deposit {money(DEMO_DEPOSIT_CENTS)} · '
                f'Illustrative remaining balance {money(DEMO_VISIT_CENTS - DEMO_DEPOSIT_CENTS)}</p>'
                '<p>No card details are needed. No money will move.</p>')
        if declined:
            body += '<p class="notice" role="alert">Test payment declined. Your appointment is unconfirmed.</p>'
        body += ('<div class="actions">' +
                 form(route, f'Pay {money(DEMO_DEPOSIT_CENTS)} in test mode', hidden + field("payment", "success") + self.confirmation_checkbox()) +
                 form(route, "Simulate decline", hidden + field("payment", "decline"), css="secondary") +
                 f'</div><p><a href="/request/{row["id"]}">Choose a different time</a></p>')
        return page("Review test payment", card("Self-pay appointment", body), view="patient", step=2)

    def do_POST(self):
        self.demo = self.session()
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 <= size <= 4096:
                return self.error_page("Invalid form size.", 400)
            data = parse_qs(self.rfile.read(size).decode(), max_num_fields=64, keep_blank_values=True)
        except (ValueError, UnicodeError):
            return self.error_page("Invalid form.", 400)
        path = urlsplit(self.path).path
        if (manage := re.fullmatch(r"/reschedule/([a-zA-Z0-9_-]{43})", path)):
            return self.appointment_reschedule(manage[1], data)
        if path == "/twilio/voice":
            return self.twilio_voice(data)
        if path == "/therapist-demo":
            return self.start_therapist_demo()
        if (preview := re.fullmatch(r"/therapist-demo/([a-zA-Z0-9_-]{43})", path)):
            decision = data.get("decision", [""])
            if decision not in (["approve"], ["decline"]):
                return self.error_page("Choose one review decision.", 400)
            return self.therapist_demo(preview[1], decision=decision[0])
        self.patient = self.patient_session()
        if path == "/practice-access":
            return self.open_practice_access(data)
        if self.patient and not re.fullmatch(
            r"/(?:handoff/[a-zA-Z0-9_-]{43}|request/[a-f0-9]{32}/(?:insurance|choose|book|nex-book|nex-verify|confirmation-text))", path
        ) and not (re.fullmatch(r"/request/[a-f0-9]{32}/(?:approve|decline)", path) and self.practice_access()):
            return self.error_page("This action is reserved for the practice.", 403)
        if (confirmation := re.fullmatch(r"/request/([a-f0-9]{32})/confirmation-text", path)):
            request_id = confirmation[1]
            if not self.patient:
                return self.error_page("Open the link from your text to continue.", 403)
            with database() as db:
                booked = db.execute(
                    "SELECT 1 FROM requests WHERE id = ? AND session = ? AND state = 'booked' AND booked_at IS NOT NULL",
                    (request_id, self.demo)).fetchone()
                if not booked:
                    return self.error_page("This appointment could not be found.", 404)
                self.record_confirmation_consent(db, request_id, data.get("confirm_sms") == ["yes"])
            self.dispatch_confirmation(request_id)
            return self.redirect(f"/request/{request_id}")
        insurance = re.fullmatch(r"/request/([a-f0-9]{32})/insurance", path)
        if (insurance and data.get("plan") == ["Aetna"]
                and os.environ.get("EMPATHRA_STEDI_SANDBOX") == "1"):
            return self.stedi_insurance(insurance[1])
        remote = re.fullmatch(r"/request/([a-f0-9]{32})/(nex-book|nex-verify)", path)
        if remote:
            return self.nex_book(remote[1], data.get("slot", [""])[0], remote[2] == "nex-verify", data.get("confirm_sms") == ["yes"])
        try:
            with database() as db:
                db.execute("BEGIN IMMEDIATE")
                if path == "/start":
                    destination = self.start(db, data.get("scenario", [""])[0])
                elif path == "/remittance/payout":
                    destination = self.create_payout(db, data.get("cutoff", [""])[0])
                elif path == "/phone-intake":
                    destination = self.open_phone_intake(db, data.get("call_sid", [""])[0])
                elif (handoff := re.fullmatch(r"/handoff/([a-zA-Z0-9_-]{43})", path)):
                    token_hash = hashlib.sha256(handoff[1].encode()).hexdigest()
                    text = db.execute(
                        "SELECT call_sid FROM phone_texts WHERE token_hash = ? AND expires >= ? AND status IN ('sending', 'queued')",
                        (token_hash, int(time.time()))).fetchone()
                    destination = None
                    if text:
                        linked = db.execute(
                            """SELECT requests.session FROM requests JOIN phone_intake_links
                               ON phone_intake_links.request_id = requests.id WHERE call_sid = ?""",
                            (text["call_sid"],)).fetchone()
                        if not linked and not self.patient:
                            self.demo = secrets.token_hex(24)
                        destination = self.open_phone_intake(db, text["call_sid"], via_text=True)
                        if destination:
                            db.execute("INSERT OR IGNORE INTO patient_sessions VALUES (?)", (self.demo,))
                            self.patient = True
                            self.record_confirmation_consent(db, destination.rsplit("/", 1)[1], data.get("confirm_sms") == ["yes"])
                else:
                    match = re.fullmatch(r"/request/([a-f0-9]{32})/(insurance|choose|approve|decline|book|acknowledge)", path)
                    destination = self.change(db, match[1], match[2], data) if match else None
        except sqlite3.IntegrityError:
            return self.error_page("That slot was just taken. Go back and pick another time.", 409)
        if destination:
            if (booking := re.fullmatch(r"/request/([a-f0-9]{32})/book", path)):
                self.dispatch_confirmation(booking[1])
            elif (choice := re.fullmatch(r"/request/([a-f0-9]{32})/choose", path)):
                self.dispatch_therapist_alert(choice[1])
            elif path.startswith("/handoff/") and data.get("confirm_sms") == ["yes"]:
                self.dispatch_confirmation(destination.rsplit("/", 1)[1])
            return self.redirect(destination)
        if path.startswith("/handoff/"):
            self.patient = True
            return self.error_page("This link has expired or was opened in another browser. Use the original browser or call the practice.", 409)
        self.error_page("That action is unavailable. Refresh the request and try again.", 409)

    def stedi_insurance(self, request_id):
        with database() as db:
            row = db.execute(
                """SELECT requests.state FROM requests JOIN phone_intake_links
                   ON phone_intake_links.request_id = requests.id
                   WHERE requests.id = ? AND requests.session = ?""", (request_id, self.demo)).fetchone()
            if not row or row["state"] != "intake":
                return self.error_page("This request cannot run an insurance check.", 409)
            cached = db.execute("SELECT outcome FROM stedi_results WHERE request_id = ?",
                                (request_id,)).fetchone()
        result = cached["outcome"] if cached and cached["outcome"] != "unavailable" else check_aetna()
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            destination = self.change(db, request_id, "insurance", {"plan": ["Aetna"]})
            if destination:
                db.execute("""INSERT INTO stedi_results VALUES (?, ?)
                              ON CONFLICT(request_id) DO UPDATE SET outcome = excluded.outcome""",
                           (request_id, result))
        if not destination:
            return self.error_page("The request changed while checking insurance. Reopen it to continue.", 409)
        return self.redirect(destination)

    def twilio_voice(self, data):
        url = os.environ.get("EMPATHRA_TWILIO_VOICE_URL", "")
        token = os.environ.get("TWILIO_AUTH_TOKEN", "")
        number = os.environ.get("EMPATHRA_TWILIO_NUMBER", "")
        if not url.startswith("https://") or not token or not number:
            return self.reply("Voice webhook is disabled.", 503, "text/plain; charset=utf-8")

        parameters = "".join(key + value for key in sorted(data) for value in sorted(set(data[key])))
        digest = hmac.new(token.encode(), (url + parameters).encode(), hashlib.sha1).digest()
        expected = base64.b64encode(digest).decode("ascii")
        signature = self.headers.get("X-Twilio-Signature", "").encode()
        if (not hmac.compare_digest(expected.encode(), signature)
                or data.get("To") != [number] or data.get("Direction") != ["inbound"]):
            return self.reply("Forbidden.", 403, "text/plain; charset=utf-8")

        callers = data.get("From", [])
        caller = callers[0] if len(callers) == 1 else ""
        call_sid = data.get("CallSid", [""])[0]
        if (os.environ.get("EMPATHRA_MEDIA_SERVER") == "1" and os.environ.get("OPENAI_API_KEY")
                and caller in confirmation_sms.demo_callers() and re.fullmatch(r"CA[a-fA-F0-9]{32}", call_sid)):
            with database() as db:
                db.execute(
                    "INSERT OR IGNORE INTO phone_calls(call_sid, grant, expires, caller_number) VALUES (?, ?, ?, ?)",
                    (call_sid, secrets.token_urlsafe(24), int(time.time()) + 60, caller))
                grant = db.execute("SELECT grant FROM phone_calls WHERE call_sid = ?", (call_sid,)).fetchone()["grant"]
            stream_url = "wss://" + urlsplit(url).netloc + "/twilio/media"
            return self.reply(
                '<?xml version="1.0" encoding="UTF-8"?>'
                f'<Response><Connect><Stream url="{esc(stream_url)}">'
                f'<Parameter name="grant" value="{esc(grant)}"/></Stream></Connect>'
                '<Hangup/></Response>',
                mime="text/xml; charset=utf-8",
            )
        return self.reply(
            '<?xml version="1.0" encoding="UTF-8"?>'
            f'<Response><Say>You have reached the {esc(practice_name())} demo line. '
            'Your inbound call connected successfully. Thank you for testing.</Say>'
            '<Hangup/></Response>',
            mime="text/xml; charset=utf-8",
        )

    def open_phone_intake(self, db, call_sid, *, via_text=False):
        if not via_text and db.execute(
                "SELECT 1 FROM phone_texts WHERE call_sid = ? AND status IN ('sending', 'queued') AND expires >= ?",
                (call_sid, int(time.time()))).fetchone():
            return None
        call = db.execute("SELECT intent FROM phone_calls WHERE call_sid = ?", (call_sid,)).fetchone()
        if call is None or call["intent"] not in {"new_client", "reschedule"}:
            return None
        linked = db.execute(
            """SELECT requests.id, requests.session FROM phone_intake_links
               JOIN requests ON requests.id = phone_intake_links.request_id WHERE call_sid = ?""",
            (call_sid,)).fetchone()
        if linked:
            return f'/request/{linked["id"]}' if linked["session"] == self.demo else None
        scenario = "routine" if call["intent"] == "new_client" else "existing"
        destination = self.start(db, scenario)
        if destination:
            db.execute("INSERT INTO phone_intake_links(call_sid, request_id) VALUES (?, ?)",
                       (call_sid, destination.rsplit("/", 1)[1]))
        return destination

    def appointment_reschedule(self, token, data=None):
        path = f"/reschedule/{token}"
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        change = None
        with database() as db:
            if data is not None:
                db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """SELECT requests.*, appointment_links.reschedule_requested, appointment_links.change_text_status,
                          EXISTS(SELECT 1 FROM nexhealth_bookings WHERE request_id = requests.id) AS external
                   FROM appointment_links JOIN requests ON requests.id = appointment_links.request_id
                   WHERE token_hash = ? AND expires > ? AND state = 'booked' AND booked_at IS NOT NULL""",
                (token_hash, int(time.time()))).fetchone()
            now = datetime.now(ZoneInfo("America/New_York")).replace(tzinfo=None)
            if not row or not row["slot"] or datetime.fromisoformat(row["slot"]) <= now:
                return self.reply(page("Reschedule link unavailable", card(
                    "Contact the practice", "<p>This link has expired or the appointment time has passed.</p>"),
                    view="patient"), 404)
            body = (f'<p>{esc(PROVIDERS[row["provider"]][0])}</p>'
                    f'<p class="notice">Current appointment: {display_slot(row["slot"])}.</p>')
            config = self.patient_sms_settings(db, row["id"])
            text_consent = bool(config and data and data.get("confirm_sms") == ["yes"])
            disclosure = (f'<p>{esc(practice_name())} can send one text to the number you called from. '
                          'Message and data rates may apply. Reply STOP to opt out or HELP for help.</p>')
            if row["external"]:
                if data is not None and data.get("action") == ["request"] and not row["reschedule_requested"]:
                    db.execute("""UPDATE appointment_links SET reschedule_requested = COALESCE(reschedule_requested, ?)
                                  WHERE request_id = ?""", (int(time.time()), row["id"]))
                    change = ("requested", row["slot"])
                if row["reschedule_requested"]:
                    body += '<p role="status">The practice has your request. Your current appointment is still scheduled.</p>'
                else:
                    body += '<p>The practice will help you find a new time for this appointment.</p>'
                    if config:
                        body += disclosure + form(path, "Request a change and text me",
                                                  field("action", "request") + field("confirm_sms", "yes"))
                    body += form(path, "Request a change", field("action", "request"), css="secondary" if config else "")
            else:
                occupied = {booking["slot"] for booking in db.execute(
                    "SELECT slot FROM requests WHERE session = ? AND provider = ? AND state = 'booked'",
                    (row["session"], row["provider"]))}
                available = [slot for slot in slots() if slot not in occupied]
                if data is not None:
                    selected = data.get("slot", [""])[0]
                    if data.get("previous") == [row["slot"]] and selected in available:
                        db.execute("UPDATE requests SET slot = ? WHERE id = ?", (selected, row["id"]))
                        change = ("updated", selected)
                    else:
                        body += '<p role="status">That time is no longer available. Choose another time below.</p>'
                elif urlsplit(self.path).query == "updated=1":
                    body += '<p role="status">Your appointment time has been updated.</p>'
                if available:
                    options = "".join(
                        f'<label class="slot-option"><input type="radio" name="slot" required value="{slot}">'
                        f'<span>{display_slot(slot)}</span></label>' for slot in available)
                    fields = (f'<fieldset class="slot-picker"><legend>Choose a new time · Eastern</legend>'
                              f'<div class="slot-grid">{options}</div></fieldset>' + field("previous", row["slot"]))
                    if config:
                        body += (f'<form method="post" action="{path}">' + fields + disclosure +
                                 '<button name="confirm_sms" value="yes">Save new time and text me</button>'
                                 '<button class="secondary" name="confirm_sms" value="no">Save without a text</button></form>')
                    else:
                        body += form(path, "Save new appointment time", fields)
                else:
                    body += '<p>No other times are available. Contact the practice to change your appointment.</p>'
            if change:
                db.execute("UPDATE appointment_links SET change_text_status = ? WHERE request_id = ?",
                           ("sending" if text_consent else None, row["id"]))
        if change:
            action, slot = change
            if text_consent:
                link = f"{confirmation_sms.public_origin()}{path}"
                status, _, _ = confirmation_sms.send_reschedule(
                    config, reschedule_url=link, changed_time=display_slot(slot), requested=action == "requested")
                with database() as db:
                    db.execute("""UPDATE appointment_links SET change_text_status = ?
                                  WHERE request_id = ? AND change_text_status = 'sending' AND EXISTS(
                                      SELECT 1 FROM requests WHERE id = ? AND slot = ?)""",
                               (status, row["id"], row["id"], slot))
            return self.redirect(path + ("?updated=1" if action == "updated" else ""))
        text_status = {
            "queued": "Your text is queued for delivery.", "delivered": "The carrier reported delivery of your text.",
            "failed": "We couldn’t deliver your text.", "unknown": "We couldn’t verify that your text was sent.",
        }.get(row["change_text_status"])
        if text_status:
            body += f'<p role="status">{text_status}</p>'
        return self.reply(page("Reschedule appointment", card("Your demo appointment", body), view="patient"))

    def start_therapist_demo(self):
        token = secrets.token_urlsafe(32)
        request_id = secrets.token_hex(16)
        now = int(time.time())
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""DELETE FROM requests WHERE id IN
                          (SELECT request_id FROM therapist_demo_links WHERE expires <= ?)""", (now,))
            db.execute("DELETE FROM therapist_demo_links WHERE expires <= ?", (now,))
            db.execute("""INSERT INTO requests(id, session, scenario, state, provider)
                          VALUES (?, ?, 'review', 'review', 'james')""", (request_id, secrets.token_hex(24)))
            db.execute("INSERT INTO therapist_demo_links VALUES (?, ?, ?)",
                       (hashlib.sha256(token.encode()).hexdigest(), request_id, now + 3600))
        return self.redirect(f"/therapist-demo/{token}")

    def therapist_demo(self, token, *, decision=None):
        path = f"/therapist-demo/{token}"
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        with database() as db:
            if decision:
                db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """SELECT requests.* FROM therapist_demo_links JOIN requests
                   ON requests.id = therapist_demo_links.request_id
                   WHERE token_hash = ? AND expires > ?""", (token_hash, int(time.time()))).fetchone()
            if row and decision:
                state = "ready" if decision == "approve" else "declined"
                db.execute("UPDATE requests SET state = ? WHERE id = ? AND state = 'review'", (state, row["id"]))
                return self.redirect(path)
        if not row:
            return self.reply(page("Demo link expired", card("Review a sample request",
                                   '<p><a href="/therapist-demo">Start a new demo</a></p>'), view="patient"), 404)

        _, name, need, plan = SCENARIOS[row["scenario"]]
        counselor = PROVIDERS[row["provider"]][0]
        details = (f"<p><strong>Assigned counselor</strong><br>{esc(counselor)}</p>"
                   f"<p><strong>Requested specialty</strong><br>{esc(need)}</p>"
                   f"<p><strong>Payment preference</strong><br>{esc(plan)} · sample plan</p>")
        if row["state"] == "review":
            details += (form(path, "Approve for scheduling", field("decision", "approve")) +
                        form(path, "Request practice follow-up", field("decision", "decline"), css="secondary"))
        elif row["state"] == "ready":
            details += '<p class="notice" role="status">Approved. The sample request is ready for scheduling.</p>'
        else:
            details += '<p class="notice" role="status">Practice follow-up requested. Scheduling remains on hold.</p>'
        if row["state"] != "review":
            details += '<p><a href="/therapist-demo">Start another demo</a></p>'
        return self.reply(page("Review intake request", card(esc(name), details),
                               "Therapist preview with fictional information.", view="patient"))

    def start(self, db, scenario):
        if scenario not in SCENARIOS:
            return None
        request_id = secrets.token_hex(16)
        state = "intake"
        provider = slot = None
        if scenario == "handoff":
            state = "handoff"
        if scenario == "existing":
            provider = "sarah"
            occupied = {row["slot"] for row in db.execute(
                "SELECT slot FROM requests WHERE session = ? AND provider = ? AND state = 'booked'",
                (self.demo, provider))}
            slot = next((value for value in slots() if value not in occupied), None)
            if slot is None:
                return None
            state = "booked"
        db.execute("INSERT INTO requests (id, session, scenario, state, provider, slot) VALUES (?, ?, ?, ?, ?, ?)",
                   (request_id, self.demo, scenario, state, provider, slot))
        return f"/request/{request_id}"

    def change(self, db, request_id, action, data):
        row = db.execute("SELECT * FROM requests WHERE id = ? AND session = ?",
                         (request_id, self.demo)).fetchone()
        if row is None and action in {"approve", "decline"} and self.practice_access():
            row = db.execute("""SELECT requests.* FROM requests JOIN phone_intake_links
                                ON request_id = requests.id WHERE requests.id = ? AND state = 'review'""",
                             (request_id,)).fetchone()
        if row is None:
            return None
        state = row["state"]
        destination = f"/request/{request_id}"
        if state == "intake" and action in {"insurance", "choose"}:
            phone = db.execute("SELECT 1 FROM phone_intake_links WHERE request_id = ?", (request_id,)).fetchone()
        if action == "insurance" and state == "intake":
            plan = data.get("plan", [""])[0]
            if not phone or plan not in DEMO_COVERAGE:
                return None
            db.execute("""INSERT INTO demo_coverage VALUES (?, ?)
                          ON CONFLICT(request_id) DO UPDATE SET plan = excluded.plan""", (request_id, plan))
            return destination
        if action == "choose" and state == "intake":
            provider = data.get("provider", [""])[0]
            if provider not in PROVIDERS:
                return None
            plan = SCENARIOS[row["scenario"]][3]
            next_state = "ready" if row["scenario"] == "routine" and PROVIDERS[provider][3] == plan else "review"
            if phone:
                selection = db.execute("SELECT plan FROM demo_coverage WHERE request_id = ?",
                                       (request_id,)).fetchone()
                if selection is None:
                    return None
                plan = selection["plan"]
                outcome = DEMO_COVERAGE[plan]
                if plan == "Aetna":
                    stedi = db.execute("SELECT outcome FROM stedi_results WHERE request_id = ?",
                                       (request_id,)).fetchone()
                    if stedi:
                        outcome = stedi["outcome"]
                if outcome == "inactive" or (outcome != "self-pay" and PROVIDERS[provider][3] != plan):
                    return None
                next_state = "review" if outcome in {"needs review", "unavailable"} else "ready"
                if self.patient and confirmation_sms.therapist_settings(provider, assigned_only=True):
                    next_state = "review"
            db.execute("UPDATE requests SET provider = ?, state = ? WHERE id = ?",
                       (provider, next_state, request_id))
            if phone and self.patient and next_state == "review" and confirmation_sms.therapist_settings(provider):
                db.execute("INSERT OR IGNORE INTO therapist_alerts(request_id, status) VALUES (?, 'pending')",
                           (request_id,))
            return destination
        transitions = {
            ("review", "approve"): "ready", ("review", "decline"): "declined",
            ("handoff", "acknowledge"): "acknowledged",
        }
        next_state = transitions.get((state, action))
        if next_state:
            db.execute("UPDATE requests SET state = ? WHERE id = ?", (next_state, request_id))
            return "/queue"
        if action == "book" and state in {"ready", "booked"}:
            if self.nex_eligible(db, row) and state == "ready":
                return destination
            if db.execute("SELECT 1 FROM nexhealth_bookings WHERE request_id = ?", (request_id,)).fetchone():
                return destination
            slot = data.get("slot", [""])[0]
            previous = data.get("previous", [""])[0]
            if slot == row["slot"]:
                return destination
            if state == "booked" and (row["scenario"] != "existing" or row["booked_at"] is not None):
                return None
            if slot not in slots() or previous != (row["slot"] or ""):
                return None
            if state == "ready" and self_pay(db, request_id):
                if db.execute("""SELECT 1 FROM requests WHERE session = ? AND provider = ?
                                 AND slot = ? AND state = 'booked'""",
                              (self.demo, row["provider"], slot)).fetchone():
                    return f"{destination}?checkout={slot}"
                payment = data.get("payment", [""])[0]
                if payment != "success":
                    suffix = "&declined=1" if payment == "decline" else ""
                    return f"{destination}?checkout={slot}{suffix}"
                db.execute("INSERT INTO demo_payments (request_id, receipt, amount_cents) VALUES (?, ?, ?)",
                           (request_id, "DEMO-" + secrets.token_hex(5).upper(), DEMO_DEPOSIT_CENTS))
            self.record_confirmation_consent(db, request_id, data.get("confirm_sms") == ["yes"])
            db.execute("UPDATE requests SET slot = ?, state = 'booked', booked_at = CURRENT_TIMESTAMP WHERE id = ?",
                       (slot, request_id))
            return destination
        return None


if __name__ == "__main__":
    initialize()
    host = os.environ.get("EMPATHRA_HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    print(f"Empathra alpha listening on http://{host}:{port}", flush=True)
    ThreadingHTTPServer((host, port), Handler).serve_forever()
