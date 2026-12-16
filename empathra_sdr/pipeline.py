"""Manual recruitment CRM. No mailbox, message sending or patient data."""
from datetime import date, timedelta
from html import escape
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

STAGES = {
    "new": "Not contacted", "contacted": "Contacted", "responded": "Responded",
    "demo_booked": "Demo booked", "pilot_accepted": "Pilot accepted",
    "active": "Active practice", "closed": "Closed / not proceeding",
}
ACTIONS = {
    "none": "No follow-up", "linkedin": "LinkedIn connection", "email": "Follow-up email (draft manually)",
    "call": "Phone call", "invite": "Final Founding 20 invitation", "demo": "Demo meeting",
    "onboard": "Pilot onboarding",
}
STAGE_ORDER = tuple(STAGES)
DDL = """
CREATE TABLE IF NOT EXISTS sdr_pipeline (
    email TEXT PRIMARY KEY REFERENCES prospects(email) ON DELETE CASCADE,
    stage TEXT NOT NULL CHECK (stage IN ('new','contacted','responded','demo_booked','pilot_accepted','active','closed')),
    owner_name TEXT NOT NULL DEFAULT '',
    linkedin_url TEXT NOT NULL DEFAULT '',
    next_action TEXT NOT NULL DEFAULT 'none' CHECK (next_action IN ('none','linkedin','email','call','invite','demo','onboard')),
    next_due DATE,
    demo_date DATE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""
QUERY = """
SELECT p.practice_name,p.email,p.contact_name,p.business_phone,p.website,
       p.county,p.approved,p.suppressed,
       s.reason AS suppression_reason, x.stage, x.owner_name,x.linkedin_url,
       x.next_action,x.next_due,x.demo_date,
       a.sent_at,a.replied_at,a.failed_at
FROM prospects p
LEFT JOIN sdr_pipeline x ON x.email=p.email
LEFT JOIN suppressions s ON s.email=lower(p.email)
LEFT JOIN LATERAL (
   SELECT min(created_at) FILTER (WHERE action='sent') AS sent_at,
          max(created_at) FILTER (WHERE action='reply') AS replied_at,
          max(created_at) FILTER (WHERE action IN ('bounced','unsubscribed')) AS failed_at
   FROM activity WHERE email=lower(p.email)
) a ON true
ORDER BY p.id DESC
"""

def connection():
    from postgres_sdr import connection as get_connection
    return get_connection()

def initialize():
    with connection() as conn:
        conn.execute(DDL)

def local_today():
    from datetime import datetime
    return datetime.now(ZoneInfo("America/New_York")).date()

def as_local_date(ts):
    if ts is None:
        return None
    if hasattr(ts, "astimezone"):
        return ts.astimezone(ZoneInfo("America/New_York")).date()
    return ts

def suggested_stage(row):
    stage = row.get("stage") or "new"
    if stage == "closed":
        return stage
    if row.get("replied_at") or row.get("suppression_reason") == "reply":
        if STAGE_ORDER.index(stage) < STAGE_ORDER.index("responded"):
            stage = "responded"
    elif row.get("sent_at") and stage == "new":
        stage = "contacted"
    return stage

def blocked(row):
    return bool(row.get("suppressed") or row.get("suppression_reason") or row.get("failed_at") or row.get("replied_at"))

def next_step(row):
    """Initial day-3 suggestion, then use explicitly saved next action."""
    stage = suggested_stage(row)
    if blocked(row) or stage in ("active", "closed"):
        return "none", None
    if row.get("stage") is not None:
        return row.get("next_action") or "none", row.get("next_due")
    if stage == "contacted" and row.get("sent_at"):
        return "linkedin", as_local_date(row["sent_at"]) + timedelta(days=2)
    return "none", None

def practice_key(row):
    host = (urlsplit(row.get("website") or "").hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    # Multiple recipients at one practice do not inflate the funnel.
    return host or (row.get("practice_name") or row.get("email") or "").strip().casefold()

def counts(rows):
    best = {}
    contacted = set()
    for row in rows:
        key = practice_key(row)
        stage = suggested_stage(row)
        if row.get("sent_at") or stage in ("contacted","responded","demo_booked","pilot_accepted","active"):
            contacted.add(key)
        if stage == "closed":
            continue
        idx = STAGE_ORDER.index(stage)
        best[key] = max(idx, best.get(key, 0))
    return {
        "contacted": len(contacted),
        "responded": sum(v >= STAGE_ORDER.index("responded") for v in best.values()),
        "demos": sum(v >= STAGE_ORDER.index("demo_booked") for v in best.values()),
        "accepted": sum(v >= STAGE_ORDER.index("pilot_accepted") for v in best.values()),
        "active": sum(v >= STAGE_ORDER.index("active") for v in best.values()),
    }

def load_pipeline():
    with connection() as conn:
        return conn.execute(QUERY).fetchall()

def valid_linkedin(value):
    if not value:
        return ""
    try:
        parts = urlsplit(value)
        if (parts.scheme != "https" or parts.netloc.lower() not in ("linkedin.com","www.linkedin.com")
                or not parts.path.startswith("/in/") or len(parts.path.strip("/").split("/")) != 2
                or not parts.path[4:].strip("/") or parts.query or parts.fragment):
            raise ValueError
    except ValueError:
        raise ValueError("Use a verified public LinkedIn profile URL (https://www.linkedin.com/in/...).") from None
    return value

def parse_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError("Use a valid calendar date.") from None

def validate(fields):
    address = fields.get("email","").strip().lower()
    stage = fields.get("stage","")
    owner = fields.get("owner_name","").strip()
    linkedin = fields.get("linkedin_url","").strip()
    action = fields.get("next_action","none")
    due = parse_date(fields.get("next_due",""))
    demo = parse_date(fields.get("demo_date",""))
    if not address or "@" not in address or len(address) > 254:
        raise ValueError("Invalid prospect email.")
    if stage not in STAGES or action not in ACTIONS:
        raise ValueError("Invalid stage or next action.")
    if len(owner) > 150 or len(linkedin) > 300:
        raise ValueError("Contact details exceed maximum length.")
    linkedin = valid_linkedin(linkedin)
    if stage in ("active","closed") or action == "none":
        action, due = "none", None
    if action != "none" and due is None:
        raise ValueError("Set a due date for the next action.")
    if stage == "demo_booked" and demo is None:
        raise ValueError("Set a demo date for a booked demo.")
    return address, stage, owner, linkedin, action, due, demo

def save(fields):
    address, stage, owner, linkedin, action, due, demo = validate(fields)
    with connection() as conn:
        row = conn.execute("""SELECT p.email,p.suppressed,s.reason AS suppression_reason,
             EXISTS(SELECT 1 FROM activity WHERE email=p.email AND action IN ('reply','unsubscribed','bounced')) AS failed_at
             FROM prospects p LEFT JOIN suppressions s ON s.email=p.email WHERE p.email=%s FOR UPDATE OF p""",
             (address,)).fetchone()
        if not row:
            raise ValueError("Prospect not found.")
        if blocked(row):
            action, due = "none", None
        conn.execute("""INSERT INTO sdr_pipeline(email,stage,owner_name,linkedin_url,next_action,next_due,demo_date)
            VALUES (%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT(email) DO UPDATE SET stage=excluded.stage,owner_name=excluded.owner_name,
              linkedin_url=excluded.linkedin_url,next_action=excluded.next_action,
              next_due=excluded.next_due,demo_date=excluded.demo_date,updated_at=now()""",
            (address,stage,owner,linkedin,action,due,demo))
    return "Saved pipeline progress. No email was sent."

def e(value):
    return escape(str(value or ""), quote=True)

def options(items, selected):
    return "".join('<option value="'+e(k)+'"'+(' selected' if k == selected else '')+'>'+e(v)+'</option>' for k,v in items.items())

def date_input(name, value):
    return '<input type="date" name="'+name+'" value="'+e(value)+'">'

def contact_form(row, token):
    email = row["email"]
    action, due = next_step(row)
    stage = suggested_stage(row)
    link = valid_linkedin(row.get("linkedin_url") or "")
    owner = row.get("owner_name") or ""
    status = '<span class="suppressed">Outreach stopped</span>' if blocked(row) else ""
    anchor = "lead-" + str(row["email"]).encode().hex()
    profile = (' <a href="'+e(link)+'" target="_blank" rel="noopener noreferrer">LinkedIn</a>') if link else ""
    return (
        '<details class="pipeline-lead" id="'+anchor+'"><summary><strong>'+e(row["practice_name"])+'</strong>'
        '<span class="stage">'+e(STAGES[stage])+'</span>'+status+'</summary>'
        '<p class="sub">'+e(row.get("contact_name"))+' · '+e(email)+' · '+e(row.get("county"))+
        ' · '+e(row.get("business_phone"))+profile+'</p>'
        '<form method="post" action="/review/pipeline" class="pipeline-form">'
        '<input type="hidden" name="email" value="'+e(email)+'"><input type="hidden" name="csrf" value="'+e(token("pipeline",email))+'">'
        '<label>Stage<select name="stage">'+options(STAGES,stage)+'</select></label>'
        '<label>Verified owner / decision-maker<input name="owner_name" maxlength="150" value="'+e(owner)+'" placeholder="Not verified"></label>'
        '<label>Verified LinkedIn profile<input type="url" name="linkedin_url" maxlength="300" value="'+e(link)+'" placeholder="https://www.linkedin.com/in/..."></label>'
        '<label>Next manual action<select name="next_action">'+options(ACTIONS,action)+'</select></label>'
        '<label>Next action due (ET)'+date_input("next_due",due)+'</label>'
        '<label>Demo date (ET)'+date_input("demo_date",row.get("demo_date"))+'</label>'
        '<button class="approve" type="submit">Save progress</button></form></details>'
    )

def call_shortlist(rows, today, limit=10):
    candidates = []
    for row in rows:
        stage = suggested_stage(row)
        if blocked(row) or not row.get("approved") or not row.get("business_phone") or stage not in ("new","contacted"):
            continue
        action,due = next_step(row)
        # Respect a consciously scheduled later action; do not recommend an early call.
        if row.get("stage") is not None and (action != "call" or not due or due > today):
            continue
        candidates.append((0 if action == "call" and due and due <= today else 1,
            0 if row.get("owner_name") else 1, 0 if row.get("sent_at") else 1,
            row["practice_name"], row))
    candidates.sort(key=lambda item: item[:4])
    unique, seen = [], set()
    for item in candidates:
        row = item[-1]
        key = practice_key(row)
        if key not in seen:
            seen.add(key)
            unique.append(row)
    return unique[:limit]

def render_pipeline(rows, token, today=None):
    today = today or local_today()
    funnel = counts(rows)
    stats = "".join('<div class="stat"><div class="label">'+label+'</div><strong>'+str(funnel[key])+'</strong></div>'
        for key,label in (("contacted","Contacted"),("responded","Responded"),("demos","Demo booked or later"),("accepted","Pilot accepted or later"),("active","Active / 20")))
    tasks = []
    for row in rows:
        action,due = next_step(row)
        if due and action != "none":
            tasks.append((due,0 if row.get("owner_name") else 1,row["practice_name"],row,action))
    tasks.sort(key=lambda t:t[:3])
    items = []
    for due,_,name,row,action in tasks:
        anchor = "lead-" + str(row["email"]).encode().hex()
        timing = "Overdue" if due < today else "Today" if due == today else "Upcoming"
        phone = e(row.get("business_phone"))
        items.append('<tr><td><strong>'+e(name)+'</strong><div class="sub">'+e(row.get("owner_name") or row.get("contact_name"))+'</div></td>'
            '<td>'+e(ACTIONS[action])+'</td><td><strong>'+e(timing)+'</strong><div class="sub">'+e(due)+'</div></td><td>'+phone+'</td>'
            '<td><a href="#'+anchor+'">Update below</a></td></tr>')
    queue = ('<table><thead><tr><th>Practice / contact</th><th>Action</th><th>Due (ET)</th><th>Business phone</th><th>Record</th></tr></thead><tbody>'+''.join(items)+'</tbody></table>') if items else '<p class="sub">No follow-up actions scheduled. Set the next action and due date on a practice below.</p>'
    calls = call_shortlist(rows,today)
    call_items = ''.join('<li><strong>'+e(row["practice_name"])+'</strong> · '+e(row.get("owner_name") or row.get("contact_name"))+' · '+e(row.get("business_phone"))+' <a href="#lead-'+str(row["email"]).encode().hex()+'">Update record</a></li>' for row in calls)
    call_html = '<ol class="call-list">'+call_items+'</ol>' if calls else '<p class="sub">No eligible unsuppressed approved contacts in the call shortlist.</p>'
    return (
        '<section class="section"><h2>Acquisition funnel</h2><p class="sub">Distinct practice website domains, not individual recipients. Later stages roll into earlier completed milestones. SMTP acceptance does not prove receipt.</p>'
        '<div class="grid">'+stats+'</div></section>'
        '<section class="section"><h2>Follow-up &amp; daily call list</h2><p class="sub">Suggested first action: LinkedIn on day 3 after recorded SMTP acceptance. Then manually schedule email on day 5, a call on day 8 and a final invitation on day 12 as appropriate. '
        'Replies, suppression and bounce records stop this queue. No automatic messages or calls.</p>'+queue+'<h3>Suggested calls (up to 10)</h3><p class="sub">Approved, unsuppressed practices with published business phones. Existing explicitly scheduled actions take priority; verify the contact and recent replies before calling.</p>'+call_html+'</section>'
        '<section class="section"><h2>Practice conversion records</h2><p class="sub">Update milestones, verified decision-makers, follow-up and demo dates. Use business information only; never enter patient details.</p>'+
        (''.join(contact_form(row,token) for row in rows) or '<p class="sub">No prospects loaded.</p>')+'</section>'
    )
