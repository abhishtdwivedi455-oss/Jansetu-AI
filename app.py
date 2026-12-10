"""JanSetu AI prototype: agent prepares, citizen consents, officer approves. Synthetic data only."""
import re, json, time, sqlite3, uuid
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

app = FastAPI(title="JanSetu AI")
db = sqlite3.connect("jansetu.db", check_same_thread=False)
db.executescript("""create table if not exists c(id text primary key, data text);
create table if not exists audit(ts real, cid text, actor text, event text, detail text);""")
STATE = {"connector_down": False, "clock_offset_days": 0}

# Configurable service directory (a real deployment replaces this with department APIs)
DIRECTORY = {
    "Electricity (DISCOM)": {"sla_days": 2, "kw": ["बिजली", "bijli", "electricity", "power cut", "transformer", "ବିଦ୍ୟୁତ", "light nahi"]},
    "Water Supply (PHED)": {"sla_days": 3, "kw": ["पानी", "paani", "pani", "water", "handpump", "ପାଣି"]},
    "Roads (PWD)": {"sla_days": 14, "kw": ["सड़क", "sadak", "road", "pothole", "ରାସ୍ତା"]},
    "Labour & Wages": {"sla_days": 7, "kw": ["मजदूरी", "वेतन", "wages", "salary", "mazdoori", "ଦରମା"]},
    "Food & Ration": {"sla_days": 5, "kw": ["राशन", "ration", "ରାସନ"]},
}
EMERGENCY = ["live wire", "खुला तार", "आग", "fire", "करंट", "shock"]
WORDS = {"एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "सात": 7, "आठ": 8, "नौ": 9, "दस": 10,
         "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ten": 10}
DEV = str.maketrans("०१२३४५६७८९", "0123456789")

def now(): return time.time() + STATE["clock_offset_days"] * 86400
def log(cid, actor, event, detail=""):
    db.execute("insert into audit values (?,?,?,?,?)", (now(), cid, actor, event, detail)); db.commit()
def load(cid):
    r = db.execute("select data from c where id=?", (cid,)).fetchone()
    if not r: raise HTTPException(404, "complaint not found")
    return json.loads(r[0])
def save(c): db.execute("insert or replace into c values (?,?)", (c["id"], json.dumps(c, ensure_ascii=False))); db.commit()

def understand(text: str, location: str):
    t = text.lower().translate(DEV)
    hits = {d: sum(k.lower() in t for k in v["kw"]) for d, v in DIRECTORY.items()}
    ranked = sorted(hits.items(), key=lambda x: -x[1])
    top, n = ranked[0]
    conf = 0.2 if n == 0 else (0.4 if len(ranked) > 1 and ranked[1][1] == n else (0.7 if n == 1 else 0.9))
    days = None
    m = re.search(r"(\d+|" + "|".join(WORDS) + r")\s*(दिन|din|days?)", t)
    if m: days = int(m.group(1)) if m.group(1).isdigit() else WORDS[m.group(1)]
    missing = [] if location.strip() else ["location"]
    if days is None: missing.append("duration")
    emergency = any(k in t for k in EMERGENCY)
    prior = any(k in t for k in ["शिकायत", "complaint", "complained"])
    sla = DIRECTORY[top]["sla_days"]
    priority = "emergency" if emergency else ("high" if days and days > sla else "normal")
    return dict(department=top if n else None, confidence=conf, days=days, missing=missing,
                emergency=emergency, prior_complaint=prior, priority=priority, sla_days=sla)

class Draft(BaseModel):
    client_id: str            # idempotency key: offline retries never create duplicates
    text: str
    location: str = ""
    phone: str = ""
    language: str = "hi"
    assisted_by: str = ""     # CSC / ASHA operator id, if any

@app.post("/api/draft")
def draft(d: Draft):
    r = db.execute("select data from c where id=?", (d.client_id,)).fetchone()
    if r: return json.loads(r[0])
    u = understand(d.text, d.location)
    c = dict(id=d.client_id, created=now(), language=d.language, location=d.location, phone=d.phone,
             text=d.text, assisted_by=d.assisted_by, understanding=u, consent=False, incident=None)
    if u["emergency"]:
        c["status"] = "human_alert"; log(c["id"], "agent", "EMERGENCY keyword, skipped queue, human alerted")
    elif u["confidence"] < 0.6 or u["department"] is None:
        c["status"] = "needs_human"; log(c["id"], "agent", "low confidence, routed to human intake", f"conf={u['confidence']}")
    elif u["missing"]:
        c["status"] = "needs_info"; log(c["id"], "agent", "asked follow-up", ",".join(u["missing"]))
    else:
        c["status"] = "awaiting_consent"; log(c["id"], "agent", "draft ready, read-back sent", f"{u['department']} conf={u['confidence']}")
    c["summary"] = (f"{u['department'] or 'Unknown'}: issue at {d.location or '?'} for {u['days'] or '?'} days"
                    f"{', earlier complaint ignored' if u['prior_complaint'] else ''}. Priority: {u['priority']}.")
    save(c); return c

def file_complaint(c):
    if STATE["connector_down"]:
        c["status"] = "queued"; log(c["id"], "system", "connector down, queued for retry"); return
    key = (c["understanding"]["department"], c["location"].strip().lower())
    same = [json.loads(r[0]) for r in db.execute("select data from c")]
    twins = [x for x in same if x["id"] != c["id"] and x.get("incident") and x["incident"]["key"] == list(key)]
    inc = twins[0]["incident"]["id"] if twins else "INC-" + uuid.uuid4().hex[:4].upper()
    c["incident"] = {"id": inc, "key": list(key)}
    c["status"] = "filed"; c["ticket"] = "TKT-" + uuid.uuid4().hex[:6].upper(); c["filed_at"] = now()
    log(c["id"], "system", f"filed via simulated connector {c['ticket']}", f"incident {inc}")

@app.post("/api/{cid}/consent")
def consent(cid: str, yes: bool):
    c = load(cid)
    if c["status"] not in ("awaiting_consent", "needs_info"): raise HTTPException(409, "not awaiting consent")
    c["consent"] = yes
    if not yes:
        c["status"] = "cancelled"; c["phone"] = ""; c["text"] = ""; log(cid, "citizen", "declined, personal data erased")
    else:
        log(cid, "citizen", "consented to filing"); file_complaint(c)
    save(c); return c

@app.post("/api/{cid}/withdraw")
def withdraw(cid: str):
    c = load(cid); c.update(phone="", text="", status="withdrawn", consent=False)
    log(cid, "citizen", "withdrew consent (STOP), personal data erased"); save(c); return c

class Act(BaseModel): action: str  # approve | resolve | reassign
@app.post("/api/{cid}/officer")
def officer(cid: str, a: Act):
    c = load(cid)
    if a.action not in ("approve", "resolve", "reassign"): raise HTTPException(400, "bad action")
    c["status"] = {"approve": "in_progress", "resolve": "resolved", "reassign": "reassigned"}[a.action]
    log(cid, "officer", a.action, "human approval before closing"); save(c); return c

@app.post("/api/admin/connector")
def connector(down: bool): STATE["connector_down"] = down; return STATE

@app.post("/api/admin/sweep")
def sweep(fast_forward_days: int = 0):
    """Retries queued filings and escalates cases that passed their SLA."""
    STATE["clock_offset_days"] += fast_forward_days
    for (raw,) in db.execute("select data from c").fetchall():
        c = json.loads(raw)
        if c["status"] == "queued":
            file_complaint(c); save(c)
        if c["status"] in ("filed", "in_progress") and (now() - c["filed_at"]) / 86400 > c["understanding"]["sla_days"]:
            c["status"] = "escalated"; log(c["id"], "system", "SLA breached, escalated to supervisor"); save(c)
    return STATE

def view(c):  # officers never see the full phone number
    p = c["phone"]; return {**c, "phone": (p[:2] + "XXXXXX" + p[-2:]) if len(p) > 4 else "", "text": c["text"]}
@app.get("/api/cases")
def cases(): return [view(json.loads(r[0])) for r in db.execute("select data from c order by rowid desc")]
@app.get("/api/audit")
def audit_log():
    return [dict(ts=r[0], cid=r[1], actor=r[2], event=r[3], detail=r[4]) for r in db.execute("select * from audit order by rowid desc limit 40")]
@app.get("/")
def home(): return FileResponse("static/index.html")
