"""Approved Founding 20 founder-led email. Generates text and HTML; no send logic.

Image assets must be provided as MIME inline attachments by the caller.
Keep all outbound sending disabled until explicit authorization.
"""
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SUBJECT = "A question about your practice"
LOGO_CID = "empathra-logo"
HERO_CID = "empathra-session-hero"


def render(first_name="there", personalization=""):
    name = (first_name or "there").strip()
    if name.lower() in {"team", "practice team", "there"}:
        name = "there"
    template_html = (ROOT / "templates" / "founding20.html").read_text(encoding="utf-8")
    template_text = (ROOT / "templates" / "founding20.txt").read_text(encoding="utf-8")
    values = {
        "{{first_name}}": escape(name, quote=True),
        "{{personalization_html}}": (
            '<p style="margin:0 0 15px">' + escape(personalization.strip()) + '</p>'
        ) if personalization.strip() else "",
        "{{personalization_text}}": personalization.strip() + "\n\n" if personalization.strip() else "",
    }
    for needle, value in values.items():
        template_html = template_html.replace(needle, value)
        template_text = template_text.replace(needle, value if needle != "{{personalization_html}}" else "")
    return SUBJECT, template_text, template_html


def build_mime(first_name="there", personalization="", asset_dir=None):
    """Build draft only; missing images block delivery rather than silently breaking."""
    from email.message import EmailMessage
    from email.utils import make_msgid
    assets = Path(asset_dir) if asset_dir else ROOT / "templates"
    logo = assets / "empathra-logo.jpg"
    hero = assets / "empathra-session-hero.jpg"
    for file in (logo, hero):
        if not file.is_file():
            raise FileNotFoundError(f"Required approved brand image missing: {file.name}")
    subject, plain, html = render(first_name, personalization)
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = "Anthony Clark | Empathra <sales@empathra.ai>"
    msg["Reply-To"] = "sales@empathra.ai"
    msg["List-Unsubscribe"] = "<mailto:sales@empathra.ai?subject=unsubscribe>"
    msg["Message-ID"] = make_msgid(domain="empathra.ai")
    msg.set_content(plain)
    msg.add_alternative(html, subtype="html")
    html_part = msg.get_body(preferencelist=("html",))
    html_part.add_related(logo.read_bytes(), maintype="image", subtype="jpeg", cid="<"+LOGO_CID+">", filename=logo.name, disposition="inline")
    html_part.add_related(hero.read_bytes(), maintype="image", subtype="jpeg", cid="<"+HERO_CID+">", filename=hero.name, disposition="inline")
    return msg
