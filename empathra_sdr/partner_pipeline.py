"""Private strategic partnership pipeline. No email delivery, PHI or auto approvals."""
import json
import re
from datetime import date
from html import escape
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4
from pipeline import connection, local_today

STAGES = {"research":"Research", "contacted":"Contacted", "discovery":"Discovery", "pilot":"Pilot agreed", "active":"Active partner", "closed":"Closed"}
KINDS = ("Community","Association","GPO","Alliance","Advisor","Technology")
DDL = """
CREATE TABLE IF NOT EXISTS sdr_partners (
    partner_id TEXT PRIMARY KEY, organization TEXT NOT NULL, category TEXT NOT NULL,
    priority INTEGER NOT NULL CHECK(priority BETWEEN 1 AND 3),
    contact TEXT NOT NULL, contact_url TEXT NOT NULL, source_url TEXT NOT NULL,
    reach TEXT NOT NULL, relationships TEXT NOT NULL, angle TEXT NOT NULL,
    stage TEXT NOT NULL DEFAULT 'research', next_due DATE, notes TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""
SEED = Path(__file__).with_name("partner_seeds.json")

def initialize():
    rows=json.loads(SEED.read_text(encoding="utf-8"))
    with connection() as conn:
        conn.execute(DDL)
        for row in rows:
            conn.execute("""INSERT INTO sdr_partners(partner_id,organization,category,priority,contact,contact_url,source_url,reach,relationships,angle)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(partner_id) DO NOTHING""",row)

def load():
    with connection() as conn:
        return conn.execute("SELECT * FROM sdr_partners ORDER BY priority, CASE partner_id WHEN 'group-practice-exchange' THEN 0 WHEN 'practice-of-practice' THEN 1 WHEN 'lpca-georgia' THEN 2 WHEN 'gamft' THEN 3 WHEN 'green-oak' THEN 4 ELSE 5 END, organization").fetchall()

def e(v):
    return escape(str(v or ""),quote=True)

def https_url(v):
    p=urlsplit(v)
    if p.scheme!="https" or not p.hostname or p.username or p.password or len(v)>1000:
        raise ValueError("Enter a valid HTTPS public source/contact URL.")
    return v

def valid_id(v):
    if not re.fullmatch(r"[a-z0-9-]{1,64}",v):
        raise ValueError("Invalid partner record.")
    return v

def clean(fields,key,maxlen=500,required=False):
    v=fields.get(key,"").strip()
    if len(v)>maxlen or (required and not v):
        raise ValueError("Missing or invalid "+key.replace("_"," ")+".")
    return v

def save(fields):
    pid=valid_id(fields.get("partner_id",""))
    stage=fields.get("stage","")
    if stage not in STAGES: raise ValueError("Invalid stage.")
    try: due=date.fromisoformat(fields["next_due"]) if fields.get("next_due") else None
    except ValueError: raise ValueError("Choose a valid follow-up date.") from None
    if stage=="closed": due=None
    contact=clean(fields,"contact",250,True)
    notes=clean(fields,"notes",2000)
    with connection() as conn:
        result=conn.execute("""UPDATE sdr_partners SET stage=%s,next_due=%s,contact=%s,notes=%s,updated_at=now()
        WHERE partner_id=%s RETURNING partner_id""",(stage,due,contact,notes,pid)).fetchone()
        if not result: raise ValueError("Partner not found.")
    return "Partner progress saved. No outreach sent."

def add(fields):
    name=clean(fields,"organization",160,True)
    category=fields.get("category","")
    if category not in KINDS: raise ValueError("Choose a partner type.")
    contact=clean(fields,"contact",250,True)
    contact_url=https_url(clean(fields,"contact_url",1000,True))
    source=https_url(clean(fields,"source_url",1000,True))
    reach=clean(fields,"reach",300) or "Unverified"
    angle=clean(fields,"angle",700,True)
    with connection() as conn:
        existing=conn.execute("SELECT partner_id FROM sdr_partners WHERE lower(organization)=lower(%s)",(name,)).fetchone()
        if existing: raise ValueError("Partner already exists.")
        conn.execute("""INSERT INTO sdr_partners(partner_id,organization,category,priority,contact,contact_url,source_url,reach,relationships,angle)
        VALUES(%s,%s,%s,2,%s,%s,%s,%s,'Unverified',%s)""",(uuid4().hex,name,category,contact,contact_url,source,reach,angle))
    return "Partner added for research. No outreach sent."

def draft(row):
    org=row["organization"]
    if row["category"]=="Technology":
        ask="I'd like to explore whether there is a supported product partnership or referral path. We would validate demand and technical requirements together before any integration commitment."
    elif row["category"]=="GPO":
        ask="I'd like to understand your vendor evaluation process and whether independent outpatient practices in your network would benefit from a small pilot."
    else:
        ask="I'd welcome a 15-minute conversation about whether a small group of your practice owners could participate in a free, founder-led pilot. We could explore up to five placements from our overall Founding 20, subject to fit and availability."
    openings = {
        "group-practice-exchange":"Your work with group practice owners on the business side of care prompted me to reach out.",
        "practice-of-practice":"I noticed your established practice-owner communities and commercial partner program.",
        "lpca-georgia":"We're based in Georgia, and your work supporting counselors across the state makes LPCA a particularly relevant resource.",
        "gamft":"Your Georgia chapter network and support for marriage and family therapists caught my attention.",
        "green-oak":"Your practice-focused accounting and education work is closely aligned with the operational questions we're exploring.",
        "gpa":"I noticed your member resources for Georgia psychology professionals.",
        "therapy-flow":"Your work helping practices generate inquiries makes me curious about what happens after that first contact.",
        "zynnyme":"Your coaching around practice operations and sustainability caught my attention.",
        "abundance":"I came across your resources for therapists building independent practices.",
        "practice-therapy":"Your conversations with group practice owners about running a practice are especially relevant.",
        "national-council":"I saw your formal partnership program for organizations supporting mental health providers.",
        "mhca":"Your network of behavioral health leaders seems a useful place to learn about larger outpatient operators.",
        "bhgpo":"I noticed your preferred-vendor model specifically for behavioral health providers.",
        "aca":"I came across your Strategic Partner Network and member benefits.",
        "aamft":"I noticed your member benefits and corporate collaboration opportunities.",
        "group-practice-con":"Your focus on the operational needs of scaling group practices is relevant to our work.",
        "simplepractice":"I noticed your efforts to improve access and referrals for independent practices.",
        "therapynotes":"Your group-practice tools and existing referral relationships caught my attention.",
        "sessions-health":"Your practice-management offering for mental health clinicians is relevant to the workflows we're exploring.",
        "jane":"I saw your approval-based integration partner ecosystem.",
    }
    intro=openings.get(row["partner_id"],"I'd like to learn more about your organization and its work with behavioral health practices.")
    return ("Subject: Exploring patient access for "+org+"\n\nHi "+org+" team,\n\n"+intro+"\n\n"
        "I'm Anthony Clark, founder of Empathra Health. We're building Emma, a patient access platform for independent behavioral health practices, starting with the new-patient inquiry and intake experience. We're currently validating the workflow with our Founding 20 pilot.\n\n"
        +ask+"\n\nWould a short conversation next week make sense?\n\nAnthony Clark\nEmpathra Health\nempathra.ai")

def options(vals,selected=None):
    items=vals.items() if isinstance(vals,dict) else ((x,x) for x in vals)
    return ''.join('<option value="'+e(k)+'"'+(' selected' if k==selected else '')+'>'+e(v)+'</option>' for k,v in items)

def render(rows, token, message=""):
    today=local_today()
    stats={k:sum(r["stage"]==k for r in rows) for k in STAGES}
    metrics=''.join('<div class="stat"><span>'+e(v)+'</span><strong>'+str(stats[k])+'</strong></div>' for k,v in STAGES.items())
    due=sorted((r for r in rows if r["next_due"] and r["next_due"]<=today and r["stage"] not in ("closed","active")),key=lambda r:r["next_due"])
    first=[r for r in rows if r["priority"]==1 and r["stage"]=="research"][:5]
    queue=due or first
    queue_html=''.join('<li><a href="#'+e(r["partner_id"])+'">'+e(r["organization"])+'</a> · '+e(r["contact"])+' · '+e(r["next_due"] or "New priority lead")+'</li>' for r in queue)
    sections=[]
    for r in rows:
        pid=e(r["partner_id"])
        sections.append('<details class="lead" id="'+pid+'"><summary><strong>'+e(r["organization"])+'</strong><span>'+e(r["category"])+' · P'+str(r["priority"])+' · '+e(STAGES[r["stage"]])+'</span></summary>'
        '<div class="body"><p><b>Contact:</b> '+e(r["contact"])+' · <a rel="noopener" target="_blank" href="'+e(https_url(r["contact_url"]))+'">Contact route</a> · <a rel="noopener" target="_blank" href="'+e(https_url(r["source_url"]))+'">Source</a></p>'
        '<p><b>Reach:</b> '+e(r["reach"])+'</p><p><b>Existing distribution:</b> '+e(r["relationships"])+'</p><p><b>Partner approach:</b> '+e(r["angle"])+'</p>'
        '<details><summary>Founder outreach draft (review before use)</summary><pre>'+e(draft(r))+'</pre></details>'
        '<form method="post" action="/review/partner"><input type="hidden" name="partner_id" value="'+pid+'"><input type="hidden" name="csrf" value="'+e(token("partner",r["partner_id"]))+'">'
        '<label>Stage<select name="stage">'+options(STAGES,r["stage"])+'</select></label><label>Follow-up due (ET)<input type="date" name="next_due" value="'+e(r["next_due"])+'"></label>'
        '<label>Contact / role<input name="contact" maxlength="250" required value="'+e(r["contact"])+'"></label><label>Notes<textarea name="notes" maxlength="2000">'+e(r["notes"])+'</textarea></label><button>Save progress</button></form></div></details>')
    msg='<p class="notice">'+e(message)+'</p>' if message else ''
    return """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><title>Empathra | Partnerships</title><style>
    *{box-sizing:border-box}body{margin:0;background:#f5f1fa;color:#302052;font:15px/1.5 system-ui,sans-serif}main{max-width:1100px;margin:auto;padding:28px 20px}a{color:#49389f}header{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}header strong{font-size:21px;color:#53338b}nav{display:flex;gap:16px}h1{font-size:32px;margin:30px 0 0}h2{font-size:20px;margin:0 0 10px}p{color:#5d5073}section{background:white;border:1px solid #e7dff0;border-radius:16px;padding:22px;margin:20px 0}.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(125px,1fr));gap:10px}.stat{background:white;border:1px solid #e7dff0;border-radius:12px;padding:14px}.stat span{font-size:13px}.stat strong{display:block;font-size:30px}.lead{border-top:1px solid #eee8f5;padding:14px 0}.lead:target{background:#f4f0fa}summary{cursor:pointer}summary span{display:block;font-size:13px;color:#756786;margin-left:17px}.body{padding:8px 16px}form{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px;align-items:end;margin-top:16px}label{display:grid;gap:5px;font-weight:600;font-size:13px}input,select,textarea{width:100%;min-width:0;padding:9px;border:1px solid #cfc3de;border-radius:8px;background:#fff;font:inherit}button{background:#503c90;color:white;border:0;border-radius:8px;padding:11px;cursor:pointer;font:inherit;font-weight:600}pre{white-space:pre-wrap;background:#faf8fd;padding:14px;border-radius:8px;font:inherit}.notice{padding:14px;background:#e9f4e9;border-radius:8px}
    </style></head><body><main><header><strong>Empathra · SDR Command Center</strong><nav><a href="/">Practice acquisition</a><b>Strategic partnerships</b></nav></header>
    <h1>Partnership pipeline</h1><p>Build distribution for the Founding 20 through qualified alliances, associations, advisors and technology partners. All outreach is manual. Five potential partner-sourced pilot placements are within the overall 20, subject to availability.</p>"""+msg+'<div class="stats">'+metrics+'</div><section><h2>'+("Follow-ups due" if due else "Priority introductions")+'</h2><ol>'+ (queue_html or '<li>No outstanding actions.</li>')+'</ol></section><section><h2>Partner records · '+str(len(rows))+'</h2>'+''.join(sections)+'''</section><section><h2>Add a prospect</h2><form method="post" action="/review/partner-add"><input type="hidden" name="csrf" value="'''+e(token("partner-add"))+'''"><label>Organization<input name="organization" required maxlength="160"></label><label>Category<select name="category">'''+options(KINDS)+'''</select></label><label>Public contact or target role<input name="contact" required maxlength="250"></label><label>Contact URL<input type="url" name="contact_url" required></label><label>Source URL<input type="url" name="source_url" required></label><label>Reach (source-based)<input name="reach" maxlength="300"></label><label>Proposed approach<textarea name="angle" required maxlength="700"></textarea></label><button>Add to research</button></form></section><p>Public business contacts only. No patient information.</p></main></body></html>'''
