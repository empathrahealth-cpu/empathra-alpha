"""Protected single-contact review actions; never delivers email."""
import hashlib
import hmac
import html
import json
import os
from urllib.parse import parse_qs

from postgres_sdr import import_records, set_approval, connection, send_approved, dry_run
from suppression import suppress

MAX_BODY = 65536


def csrf_token(action, email=""):
    secret = os.getenv("SDR_ADMIN_PASSWORD", "")
    if not secret:
        raise RuntimeError("Review dashboard password missing")
    payload = ("empathra-sdr-review-v1|" + action + "|" + email.lower()).encode("utf-8")
    return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def verify_csrf(submitted, action, email=""):
    return isinstance(submitted, str) and hmac.compare_digest(
        submitted, csrf_token(action, email)
    )


def action_form(action, address, label):
    if action not in ("approve", "suppress"):
        raise ValueError("Invalid action")
    addr = html.escape(address, quote=True)
    token = csrf_token(action, address)
    confirm = ('<label class="confirm"><input type="checkbox" name="confirmed" value="yes" required> '
               'I verified this contact and its public source</label>'
               if action == "approve" else "")
    cssclass = "danger" if action == "suppress" else "approve"
    return (
        '<form method="post" action="/review/' + action + '" class="inline">'
        '<input type="hidden" name="email" value="' + addr + '">'
        '<input type="hidden" name="csrf" value="' + token + '">'
        + confirm +
        '<button type="submit" class="' + cssclass + '">' + html.escape(label) + '</button></form>'
    )


def importer_form():
    token = csrf_token("import")
    return (
        '<section class="section"><h2>Import verified practices</h2>'
        '<p class="sub">Paste a JSON array of publicly verified business contacts. '
        'Imported practices are always unapproved. No emails will be sent. '
        'Do not include patient information or guessed addresses.</p>'
        '<form method="post" action="/review/import">'
        '<input type="hidden" name="csrf" value="' + token + '">'
        '<label for="research"><strong>Research JSON</strong></label>'
        '<textarea id="research" name="research" rows="6" maxlength="60000" '
        'placeholder="[{&quot;practice_name&quot;:&quot;...&quot;,&quot;email&quot;:&quot;...&quot;,&quot;website&quot;:&quot;https://...&quot;,&quot;source_url&quot;:&quot;https://...&quot;,&quot;contact_name&quot;:&quot;Practice team&quot;,&quot;personalization&quot;:&quot;...&quot;,&quot;business_phone&quot;:&quot;...&quot;,&quot;county&quot;:&quot;Gwinnett&quot;}]"></textarea>'
        '<div><button type="submit" class="approve">Import to review queue</button></div></form>'
        '<p class="sub">Required: practice name, public email, website, source URL, '
        'contact name, factual personalization, business phone, and county '
        '(Gwinnett, Hall, or Forsyth). Existing contacts are not overwritten.</p></section>'
    )


def launch_form():
    """Manual one-click batch; never scheduled or sent on approval."""
    preview = dry_run()
    if not preview:
        return ('<p class="sub">No approved, unsuppressed contacts are eligible '
                'for a first send.</p>')
    cards = "".join(
        '<li><strong>' + html.escape(row["practice_name"]) +
        '</strong> · ' + html.escape(row["email"]) +
        ' <span class="sub">(' + html.escape(row.get("mailbox_type", "individual-address review")) + ')</span></li>'
        for row in preview
    )
    token = csrf_token("send")
    return (
        '<p class="sub">Only these approved, unsuppressed individual-style mailboxes will be attempted. Shared practice inboxes are excluded. '
        'Maximum five per day. The sending process checks replies before delivery. '
        'An attempted recipient will not be retried automatically.</p>'
        '<ol>' + cards + '</ol>'
        '<form method="post" action="/review/send">'
        '<input type="hidden" name="csrf" value="' + token + '">'
        '<label class="confirm"><input type="checkbox" name="confirmed" value="yes" required> '
        'Send this first batch of no more than five business outreach emails</label>'
        '<button type="submit" class="approve">Send first five approved emails</button>'
        '</form>'
    )


def parse_body(payload):
    if len(payload) > MAX_BODY:
        raise ValueError("Request too large")
    try:
        fields = parse_qs(payload.decode("utf-8", errors="strict"), keep_blank_values=True,
                          strict_parsing=True, max_num_fields=10)
    except (UnicodeError, ValueError) as exc:
        raise ValueError("Malformed review request") from exc
    if any(len(v) != 1 for v in fields.values()):
        raise ValueError("Duplicate form parameters")
    return {key: values[0] for key, values in fields.items()}


def process_action(route, fields):
    if route == "/review/send":
        if not verify_csrf(fields.get("csrf"), "send"):
            raise PermissionError("Invalid launch token")
        if fields.get("confirmed") != "yes":
            raise PermissionError("Explicit launch confirmation required")
        sent = send_approved()
        return "SMTP accepted " + str(len(sent)) + " approved outreach emails. Delivery and replies require follow-up verification."
    if route == "/review/import":
        if not verify_csrf(fields.get("csrf"), "import"):
            raise PermissionError("Invalid review token")
        try:
            records = json.loads(fields.get("research", ""))
        except json.JSONDecodeError as exc:
            raise ValueError("Invalid research JSON") from exc
        count = import_records(records)
        return "Imported " + str(count) + " new unapproved practices"
    if route not in ("/review/approve", "/review/suppress"):
        raise LookupError("Unknown review action")
    action = route.rsplit("/", 1)[-1]
    address = fields.get("email", "").strip().lower()
    if not address or len(address) > 254:
        raise ValueError("Invalid review email")
    if not verify_csrf(fields.get("csrf"), action, address):
        raise PermissionError("Invalid review token")
    if action == "approve":
        if fields.get("confirmed") != "yes":
            raise PermissionError("Contact verification checkbox required")
        set_approval(address)
        return "Approved one contact: " + address
    with connection() as conn:
        suppress(conn, address, "manual")
    return "Suppressed contact: " + address
