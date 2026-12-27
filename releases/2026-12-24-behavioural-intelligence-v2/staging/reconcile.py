"""Reconciliation: independent counts (raw SQL, none of the dashboard's code) against the dashboard and the assistant.

Runs only on the pseudonymised parity copy (bi_parity on 127.0.0.1:3398). Writes review/reconciliation.csv and
review/reconciliation-trace.txt. Run with: manage.py shell < this file.
"""
import csv, json, os
from collections import defaultdict
from datetime import timedelta, timezone as tz

from django.conf import settings
from django.db import connection
from django.test import Client
from django.test.utils import override_settings

db = settings.DATABASES["default"]
assert db["NAME"] == "bi_parity" and str(db["PORT"]) == "3398", "not the parity copy"

from config.accounts.models import RoleAssignment
from config.behaviour.bi import scope as S
from config.engage import models as E
from config.operations import models as O
from config.people import models as P

OUT = os.path.join(os.path.dirname(os.path.abspath(settings.BASE_DIR)), "review")
WAT = tz(timedelta(hours=1))      # Nigeria keeps UTC+1 all year
GAP = timedelta(minutes=30)
T = lambda m: m._meta.db_table
C = lambda m, f: m._meta.get_field(f).column


def q(sql, params=()):
    with connection.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


# ---- The dashboard and the assistant, through the real views ------------------------------------------------------
manager = next(w for w in RoleAssignment.objects.select_related("identity__user") if S.can_use(w))
client = Client()
client.force_login(manager.identity.user)
session = client.session
session["active_workspace_id"] = manager.pk
session.save()
with override_settings(ALLOWED_HOSTS=["testserver", "127.0.0.1", "localhost"]):
    d = client.get("/dashboard/intelligence/api/data/").json()
    start = d["period"]["start"]; end = d["period"]["end"]

    def ask(question, page="home"):
        r = client.post("/dashboard/intelligence/api/ask/", data=json.dumps({"q": question, "page": page, "mode": 0, "params": {}}),
                        content_type="application/json")
        return r.json()

    a_interest = ask("Why are members losing interest?")
    a_reply = ask("Who needs a reply?", "follow")
    a_returned = ask("Did replies bring people back?")

from django.utils.dateparse import parse_datetime
S0, S1 = parse_datetime(start), parse_datetime(end)
window = f"{S0.astimezone(WAT):%d %b %H:%M} – {S1.astimezone(WAT):%d %b %H:%M} WAT (end excluded)"

# ---- Independent counts ------------------------------------------------------------------------------------------
RA, ID, MS = "accounts_roleassignment", None, None
ra = T(RoleAssignment)
ident = RoleAssignment._meta.get_field("identity").related_model
id_t = T(ident)
mem_t = T(P.Membership)
coh_coord = O.Cohort._meta.get_field("coordinators").remote_field.through
test_q = f"(i.development_only = 1 OR LOWER(i.email) LIKE '%%@m.digi02.org')"
staff = {r[0] for r in q(f"SELECT DISTINCT r.identity_id FROM {ra} r JOIN {id_t} i ON i.id = r.identity_id "
                         f"WHERE r.active = 1 AND r.role IN ('management','ambassador') AND NOT {test_q}")}
coord_col = [f.column for f in coh_coord._meta.fields if f.related_model is RoleAssignment][0]
staff |= {r[0] for r in q(f"SELECT DISTINCT r.identity_id FROM {T(coh_coord)} c JOIN {ra} r ON r.id = c.{coord_col}")}
eligible = {r[0] for r in q(f"SELECT r.id FROM {ra} r JOIN {id_t} i ON i.id = r.identity_id "
                            f"WHERE r.role = 'member' AND r.active = 1 AND NOT {test_q} "
                            f"AND r.identity_id IN (SELECT identity_id FROM {mem_t} WHERE status = 'active')") }
eligible = {w for w in eligible if q(f"SELECT identity_id FROM {ra} WHERE id = %s", (w,))[0][0] not in staff}
ids = ",".join(str(i) for i in eligible) or "0"

events = []          # (member, start, end, visible)
seen = set()
for ws, page, started, seconds in q(f"SELECT workspace_id, page, started, seconds FROM {T(E.Visit)} WHERE workspace_id IN ({ids}) "
                                    f"AND started >= %s AND started < %s ORDER BY started, id", (S0, S1)):
    key = (ws, page, started.replace(microsecond=0))
    if key in seen:
        continue
    seen.add(key)
    events.append((ws, started, started + timedelta(seconds=min(seconds or 0, 3600)), False))
visible_sql = [
    (E.Post, "author_id", "created", "AND hidden_id IS NULL" if "hidden_id" in [f.column for f in E.Post._meta.fields] else "AND hidden IS NULL"),
    (E.Comment, "author_id", "created", "AND hidden_id IS NULL" if "hidden_id" in [f.column for f in E.Comment._meta.fields] else "AND hidden IS NULL"),
    (E.Cheer, "member_id", "created", ""),
    (O.Registration, "participant_id", "responded", ""),
    (E.Answer, "member_id", "created", ""),
]
for model, who, when, extra in visible_sql:
    for m, at in q(f"SELECT {who}, {when} FROM {T(model)} WHERE {who} IN ({ids}) AND {when} >= %s AND {when} < %s {extra}", (S0, S1)):
        events.append((m, at, at, True))
for model, who, when, extra in [(E.Contribution, "workspace_id", "at", "AND kind = 'draft'"), (O.Submission, "author_id", "created", ""),
                                (E.JoinRequest, "member_id", "created", "")]:
    for m, at in q(f"SELECT {who}, {when} FROM {T(model)} WHERE {who} IN ({ids}) AND {when} >= %s AND {when} < %s {extra}", (S0, S1)):
        events.append((m, at, at, False))

by = defaultdict(list)
for e in events:
    by[e[0]].append(e)
active = set(by)
returning = {m for m, es in by.items() if len({e[1].astimezone(WAT).date() for e in es}) >= 2}
contributors = {m for m, es in by.items() if any(e[3] for e in es)}
sessions = 0
for m, es in by.items():
    es.sort(key=lambda e: e[1]); cur_end = None
    for _, s, e_, _v in es:
        if cur_end is None or s - cur_end > GAP:
            sessions += 1; cur_end = e_
        else:
            cur_end = max(cur_end, e_)

# Open first replies: member posts in the last 14 days with no reply by someone else yet.
now = parse_datetime(d["generated"]) if d.get("generated") else S1
hidden_p = "hidden_id" if "hidden_id" in [f.column for f in E.Post._meta.fields] else "hidden"
hidden_c = "hidden_id" if "hidden_id" in [f.column for f in E.Comment._meta.fields] else "hidden"
posts = q(f"SELECT id, author_id FROM {T(E.Post)} WHERE author_id IN ({ids}) AND {hidden_p} IS NULL AND created >= %s AND created <= %s",
          (now - timedelta(days=14), now))
open_posts = [p for p, a in posts if not q(f"SELECT 1 FROM {T(E.Comment)} WHERE post_id = %s AND author_id <> %s AND {hidden_c} IS NULL "
                                           f"AND created <= %s LIMIT 1", (p, a, now))]
support_open = q(f"SELECT COUNT(*) FROM behaviour_followup WHERE kind = 'support' AND status <> 'resolved' AND member_id IN ({ids})")[0][0]

# ---- Dashboard and assistant values ------------------------------------------------------------------------------
k = {m["key"]: m for m in d["kpis"]}
def rows_of(ans):
    out = {}
    for item in ans.get("rows") or ans.get("items") or []:
        if isinstance(item, dict) and "label" in item:
            out[item["label"]] = item.get("value")
    return out
ai = rows_of(a_interest)
def pick(rows, *names):
    for n in names:
        if n in rows:
            return rows[n]
    return "not given"

rows = [
    ("Member roster", "Eligible members: active member workspace with an active membership, not staff, not a test account",
     len(eligible), d["eligible"] if isinstance(d["eligible"], int) else len(d["eligible"]), pick(ai, "Eligible members")),
    ("Visits and actions", "Active: at least one qualifying event in the window", len(active), k["active"]["num"], pick(ai, "Visited")),
    ("Visits and actions", "Returning: activity on two or more WAT dates", len(returning), k["returning"]["num"], "not given"),
    ("Posts, replies, cheers, meeting responses, answers", "Contributors: at least one visible action", len(contributors),
     k["contributors"]["num"], pick(ai, "Contributed")),
    ("Visits and actions", "Sessions: a new session after a 30-minute gap", sessions, k["sessions"]["num"], "not given"),
    ("Community posts", "Member posts in the last 14 days still waiting for a reply from someone else", len(open_posts),
     d["queueSummary"]["first_open"], a_reply.get("count", "see answer text")),
    ("Follow-up queue", "Open support follow-ups", support_open, d["queueSummary"]["open"] - d["queueSummary"]["first_open"], "not given"),
]
with open(os.path.join(OUT, "reconciliation.csv"), "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["source", "definition", "window", "independent count", "dashboard value", "assistant value", "gap"])
    for src, definition, ind, dash, assistant in rows:
        same = str(ind) == str(dash) and (assistant in ("not given", "see answer text") or str(assistant) == str(ind))
        gap = "0" if same else f"check: {ind} / {dash} / {assistant}"
        w.writerow([src, definition, window, ind, dash, assistant, gap])
        print(f"{definition[:60]:60} independent {ind:>4} dashboard {dash!s:>4} assistant {assistant!s:>10}  gap {gap}")

# ---- One traced example ------------------------------------------------------------------------------------------
trace = []
if open_posts:
    pid = open_posts[0]
    author, created = q(f"SELECT author_id, created FROM {T(E.Post)} WHERE id = %s", (pid,))[0]
    name = d["people"].get(str(author), {}).get("name") if isinstance(d.get("people"), dict) else None
    trace.append(f"Event: post {pid} by workspace {author} ({name}) at {created.astimezone(WAT):%d %b %H:%M} WAT, no reply from anyone else yet.")
    feed = [e for e in d.get("feed", []) if e.get("member") == author]
    trace.append(f"Activity feed: {len(feed)} entries for this member in the window; latest: {feed[0]['label'] if feed else 'none'}.")
    seg = "contributed" if author in contributors else "visited" if author in active else "novisit"
    trace.append(f"Participation mix: independent segment '{seg}'; dashboard lists the member under "
                 f"{[s for s, v in d['segs'].items() if author in v]}.")
    q_item = next((i for i in d["queue"] if i.get("post") == pid), None)
    trace.append(f"Follow-ups: item {q_item['id'] if q_item else 'missing'}, state {q_item['state'] if q_item else '-'}, "
                 f"{q_item['hours'] if q_item else '-'}h waiting, owner {q_item['owner'] if q_item else '-'}.")
    names = json.dumps(a_reply)[:4000]
    trace.append(f"Assistant 'Who needs a reply?': names this member: {bool(name and name in names)}.")
with open(os.path.join(OUT, "reconciliation-trace.txt"), "w") as fh:
    fh.write("\n".join(trace) + "\n")
print("\n".join(trace))
print("answer keys:", sorted(a_interest.keys()))
