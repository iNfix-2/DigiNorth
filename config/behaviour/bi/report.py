"""The reporting service: one Snapshot per request, used by the dashboard, its drill-downs, the CSV and the assistant.

A Snapshot is made for one manager scope and one Period. Every figure it hands out says what it counted (definition,
numerator, denominator, window, time zone, as-of time, sources), so a number on screen, in a CSV row and in an
assistant answer is the same number. Nothing here writes to the database.
"""
from collections import Counter, defaultdict
from datetime import timedelta

from django.urls import NoReverseMatch, reverse
from django.utils import timezone

from .. import populations as pop
from . import events as E
from .period import WAT, label_for, local, midnight

COLORS = ("purple", "orange", "blue", "teal")


# Short names for long email-type labels, so the counts stay readable on a phone.
SHORT_MAIL_LABELS = {"alert": "Personal alerts"}

def pct(n, d):
    return None if not d else round(100 * n / d, 1)


def fmt_pct(n, d):
    value = pct(n, d)
    return "—" if value is None else f"{value:g}%"


def metric(key, label, value, *, num=None, den=None, den_label="", definition="", period=None, sources=(), selection=None, note=""):
    return {"key": key, "label": label, "value": value, "num": num, "den": den, "den_label": den_label, "pct": pct(num, den) if num is not None else None,
            "definition": definition, "window": period.label if period else "", "tz": "WAT", "sources": list(sources),
            "selection": selection, "note": note}


def time_label(moment, today=None):
    lt = local(moment)
    return lt.strftime("%H:%M")


def day_label(day):
    return f"{day.day} {day:%b}"


def safe_reverse(name, *args):
    try:
        return reverse(name, args=args)
    except NoReverseMatch:
        return ""


class Snapshot:
    def __init__(self, scope, period, now=None):
        self.scope = scope
        self.period = period
        self.now = now or period.cutoff
        self.ids = set(scope.member_ids)
        self.staff = pop.staff_identities()
        self.events = E.collect(self.ids, period.start, period.end, self.staff)
        self.sessions = E.sessionise(self.events)
        self.by_member = defaultdict(list)
        for ev in self.events:
            self.by_member[ev.member].append(ev)
        self.sessions_of = defaultdict(list)
        for s in self.sessions:
            self.sessions_of[s.member].append(s)
        self.days_of = {m: {E.wat_day(e.at) for e in evs} for m, evs in self.by_member.items()}
        active = set(self.by_member)
        contributors = {m for m, evs in self.by_member.items() if any(e.visible for e in evs)}
        returning = {m for m, days in self.days_of.items() if len(days) >= 2}
        self.segs = {
            "contributed": contributors, "visited": active - contributors, "novisit": self.ids - active,
            "active": active, "returning": returning, "eligible": set(self.ids),
        }
        self.single_day = period.first == period.last
        self._people = None

    # ---- people ---------------------------------------------------------------------------------------------------

    def people(self, extra=()):
        """Display details for everyone this snapshot can show: names, initials, cohort and a permitted photo link."""
        if self._people is not None and not set(extra) - set(self._people):
            return self._people
        from config.accounts.models import RoleAssignment
        from config.operations.models import Enrollment
        from config.people.models import Membership, Profile
        wanted = set(self.ids) | set(extra) | set(self._people or {})
        rows = list(RoleAssignment.objects.filter(pk__in=wanted).select_related("identity__user"))
        identities = {r.identity_id for r in rows}
        with_photo = set(Profile.objects.filter(identity_id__in=identities, photo__isnull=False).values_list("identity_id", flat=True))
        membership = dict(Membership.objects.filter(identity_id__in=identities).order_by("pk").values_list("identity_id", "pk"))
        cohorts = {}
        for identity, title in Enrollment.objects.filter(member__identity_id__in=identities).order_by("created").values_list("member__identity_id", "cohort__title"):
            cohorts.setdefault(identity, title)
        visible = set()
        try:
            from config.people.access import visible_members
            visible = set(visible_members(self.scope.workspace).filter(pk__in=membership.values()).values_list("pk", flat=True))
        except Exception:   # noqa: BLE001 - a missing photo is shown as initials
            visible = set()
        out = {}
        for r in rows:
            name = (r.identity.user.get_full_name() or r.identity.email.split("@")[0]).strip()
            words = [w for w in name.replace("-", " ").split() if w]
            initials = "".join(w[0] for w in words[:2]).upper() or "?"
            mpk = membership.get(r.identity_id)
            photo = safe_reverse("people:member_photo", mpk) if (r.identity_id in with_photo and mpk in visible) else ""
            out[r.pk] = {"id": r.pk, "name": name, "initials": initials, "photo": photo, "color": COLORS[r.pk % 4],
                         "cohort": cohorts.get(r.identity_id, ""), "staff": r.identity_id in self.staff,
                         "role": r.get_role_display() if hasattr(r, "get_role_display") else r.role}
        self._people = out
        return out

    # ---- Overview ---------------------------------------------------------------------------------------------------

    def kpis(self):
        p, segs = self.period, self.segs
        n_el, n_act, n_ret, n_con, n_ses = len(self.ids), len(segs["active"]), len(segs["returning"]), len(segs["contributed"]), len(self.sessions)
        six = self.buckets(6)
        spark = {k: [b[k] for b in six] for k in ("visitors", "returning_so_far", "contributors", "sessions")}
        per = None if not n_act else round(n_ses / n_act, 1)
        return [
            metric("active", "Active members", n_act, num=n_act, den=n_el, den_label="eligible members", period=p, selection="active",
                   definition="Eligible members with at least one recorded visit or action in the window.",
                   sources=["engage.Visit", "engage.Post", "engage.Comment", "engage.Cheer", "operations.Registration"]) | {"spark": spark["visitors"]},
            metric("returning", "Returning members", None if self.single_day else n_ret, num=None if self.single_day else n_ret, den=n_act,
                   den_label="active members", period=p, selection="returning",
                   definition="Active members with activity on two or more different WAT dates in the window.",
                   note="Needs two observed days" if self.single_day else "") | {"spark": spark["returning_so_far"]},
            metric("contributors", "Contributors", n_con, num=n_con, den=n_act, den_label="active members", period=p, selection="contributed",
                   definition="Active members who posted, replied, cheered or responded to a meeting in the window.") | {"spark": spark["contributors"]},
            metric("sessions", "Total sessions", n_ses, num=n_ses, den=n_act, den_label="active members", period=p,
                   definition="Groups of a member's events with no gap over 30 minutes, counted once at their first event.") | {"spark": spark["sessions"], "per": per},
        ]

    def buckets(self, hours=6):
        """Sessions (by first event) and visible actions (at their own time) in each interval of the window."""
        bounds = self.period.buckets(hours)
        out = []
        starts = [s.start for s in self.sessions]
        seen_before = {}
        for i, (a, b) in enumerate(bounds):
            sess = [s for s in self.sessions if a <= s.start < b]
            evs = [e for e in self.events if a <= e.at < b]
            visible = [e for e in evs if e.visible]
            visitors = {e.member for e in evs}
            day = local(a).date()
            ret = {m for m in visitors if any(d < day for d in self.days_of.get(m, ()))}
            la, lb = local(a), local(b)
            end_label = lb.strftime("%H:%M") if b == self.period.end and b != midnight(lb.date()) else (lb - timedelta(minutes=1)).strftime("%H:%M")
            if hours >= 24:
                label = day_label(la.date()) + (" · partial" if self.period.day_partial(la.date()) else "")
            else:
                label = f"{day_label(la.date())}, {la:%H:%M} – {end_label}"
            out.append({"i": i, "start": a.isoformat(), "end": b.isoformat(), "day": day.isoformat(), "dayLabel": day_label(la.date()),
                        "hour": la.strftime("%H:%M"), "label": label, "partial": (b - a) < timedelta(hours=hours) if hours < 24 else self.period.day_partial(la.date()),
                        "sessions": len(sess), "visible": len(visible), "visitors": len(visitors), "returning_so_far": len(ret),
                        "contributors": len({e.member for e in visible}), "session_ids": [s.pk for s in sess],
                        "members": sorted(visitors)})
        return out

    def recent(self, limit=4):
        return [self.session_row(s) for s in sorted(self.sessions, key=lambda s: s.start, reverse=True)[:limit]]

    def session_row(self, s):
        h = s.headline
        today = local(self.now).date()
        lt = local(h.at if h else s.start)
        return {"id": s.pk, "member": s.member, "start": s.start.isoformat(), "day": lt.date().isoformat(),
                "time": lt.strftime("%H:%M"), "when": lt.strftime("%H:%M") if lt.date() == today else f"{day_label(lt.date())} · {lt:%H:%M}",
                "short": lt.strftime("%H:%M") if lt.date() == today else day_label(lt.date()),
                "label": h.label, "category": h.category if h.category in E.CATEGORIES else "Other", "icon": h.icon,
                "visible": len(s.visible), "count": len(s.events), "source": s.source,
                "events": [{"label": e.label, "time": local(e.at).strftime("%H:%M"), "category": e.category, "visible": e.visible,
                            "icon": e.icon, "kind": e.kind} for e in s.events[:40]], "more": max(0, len(s.events) - 40)}

    def feed(self):
        return [self.session_row(s) for s in sorted(self.sessions, key=lambda s: (s.start, s.pk), reverse=True)]

    def member_stats(self):
        out = {}
        for m in self.ids:
            evs = self.by_member.get(m, [])
            last = evs[-1] if evs else None
            out[m] = {"sessions": len(self.sessions_of.get(m, [])), "days": len(self.days_of.get(m, ())), "visible": sum(e.visible for e in evs),
                      "last": {"label": last.label, "when": f"{day_label(local(last.at).date())} · {local(last.at):%H:%M}"} if last else None,
                      "status": "contributed" if m in self.segs["contributed"] else "visited" if m in self.segs["visited"] else "novisit",
                      "returning": m in self.segs["returning"]}
        return out

    def timeline(self, member):
        rows = []
        for s in sorted(self.sessions_of.get(member, []), key=lambda s: s.start, reverse=True):
            rows.append(self.session_row(s))
        return rows

    # ---- Retention ----------------------------------------------------------------------------------------------------

    def retention(self):
        p = self.period
        dates = p.days
        active = self.segs["active"]
        dist = Counter(min(len(self.days_of[m]), 7) for m in active)
        top = min(7, len(dates))
        by_days = [{"days": d, "label": (f"{d}+ days" if d == 7 and len(dates) > 7 else f"{d} day{'s' if d > 1 else ''}"),
                    "n": dist.get(d, 0), "members": sorted(m for m in active if min(len(self.days_of[m]), 7) == d)} for d in range(1, top + 1)] if active else []
        daily = []
        for day in dates:
            ids = sorted({e.member for e in self.events if E.wat_day(e.at) == day})
            daily.append({"day": day.isoformat(), "label": day_label(day) + (" · partial" if p.day_partial(day) else ""), "n": len(ids), "members": ids})
        return {"visitors": len(active), "returning": None if self.single_day else len(self.segs["returning"]),
                "byDays": by_days, "daily": daily, "day7": self.day7()}

    def day7(self):
        """Day-seven retention for members whose first observed visit since tracking began was on WAT date D and whose
        whole D+7 is observed before the cutoff. Members first seen on the partial first tracking day are left out."""
        from config.engage.models import Visit
        tracked = self.period.tracked_from
        if not tracked:
            return {"value": None, "state": "not_tracked", "text": "Visits are not tracked yet."}
        first_full = local(tracked).date() + timedelta(days=1)
        first_seen = {}
        for w, at in Visit.objects.filter(workspace_id__in=self.ids, started__gte=tracked, started__lt=self.now).order_by("started").values_list("workspace_id", "started"):
            first_seen.setdefault(w, local(at).date())
        last_complete = local(self.now).date() - timedelta(days=1)   # the last WAT date fully observed
        cohort = {w: d for w, d in first_seen.items() if d >= first_full and d + timedelta(days=7) <= last_complete}
        first_measurable = first_full + timedelta(days=8)
        if not cohort:
            return {"value": None, "state": "insufficient_time", "eligible": 0, "anchor": first_full.isoformat(),
                    "text": f"Needs a full week: the first members can be measured on {day_label(first_measurable)} {first_measurable.year}."}
        days = defaultdict(set)
        for w, at in Visit.objects.filter(workspace_id__in=list(cohort), started__gte=tracked, started__lt=self.now).values_list("workspace_id", "started"):
            days[w].add(local(at).date())
        back = [w for w, d in cohort.items() if d + timedelta(days=7) in days[w]]
        return {"value": pct(len(back), len(cohort)), "num": len(back), "den": len(cohort), "state": "measured", "members": sorted(back),
                "text": f"{len(back)} of {len(cohort)} members visited again on day seven."}

    # ---- Funnels ------------------------------------------------------------------------------------------------------

    def activation(self, observed):
        """Eligible -> visited -> contributed -> posted in the community, since tracking began (observed snapshot)."""
        from config.engage.models import Post
        o = observed
        authors = set(Post.objects.filter(author_id__in=self.ids, hidden=None, created__gte=o.period.start, created__lt=o.period.end)
                      .values_list("author_id", flat=True))
        return [
            {"label": "Active accounts", "n": len(o.ids), "members": sorted(o.ids), "selection": "eligible",
             "text": f"Eligible members at the cutoff: real members with an active membership, without staff and test accounts."},
            {"label": "Visited DigiNorth", "n": len(o.segs["active"]), "members": sorted(o.segs["active"]), "selection": "active",
             "text": f"At least one recorded visit or action since tracking began. {len(o.segs['novisit'])} had none."},
            {"label": "Made a visible contribution", "n": len(o.segs["contributed"]), "members": sorted(o.segs["contributed"]), "selection": "contributed",
             "text": f"A post, reply, cheer or meeting response. {len(o.segs['visited'])} visitors did none of these."},
            {"label": "Posted in the community", "n": len(authors & o.segs["contributed"]), "members": sorted(authors & o.segs["contributed"]),
             "selection": "posters", "text": "Distinct members who shared at least one post."},
        ]

    def applications(self):
        from config.accounts.models import Role, RoleAssignment
        from config.operations.models import Enrollment
        from config.people.intake import application_state
        from config.people.models import ApplicantIntake, Membership, MemberActivityEvent
        from config.people.portal import idea_later, steps
        from .constants import IDEA_SKIP_LIVE as skip_live
        rows = (ApplicantIntake.objects.filter(application=None).exclude(identity__development_only=True)
                .select_related("identity"))
        for domain in pop.TEST_DOMAINS:
            rows = rows.exclude(email__iendswith="@" + domain)
        out, groups = [], Counter()
        last_seen = dict(MemberActivityEvent.objects.order_by("intake_id", "at").values_list("intake_id", "at"))
        for row in rows.order_by("pk"):
            draft = row.draft or {}
            confirmed = list(row.confirmed or [])
            flow = steps(draft)
            current = next((s for s in flow if s not in confirmed), "review")
            idea = draft.get("idea") or {}
            later = idea_later(draft)
            wrote = bool(idea) and not later and any(str(v).strip() for v in idea.values())
            last = max([d for d in (last_seen.get(row.pk), row.requested) if d])
            pdf_required = last < skip_live
            state = application_state(row)
            enrolled = bool(row.identity_id) and Enrollment.objects.filter(member__identity_id=row.identity_id).exists()
            if "idea" not in flow:
                stage = "no_idea_step"
            elif later:
                stage = "skipped"
            elif current == "idea":
                stage = "questions"
            elif wrote:
                stage = "no_pdf"
            else:
                stage = "past_idea"
            groups[stage] += 1
            review = "no_reminder" if state in ("settled", "account") or enrolled else "review"
            out.append({"id": row.pk, "name": row.name or "Applicant", "step": current, "stage": stage, "state": state, "enrolled": enrolled,
                        "pdf_required": pdf_required, "review": review, "started": local(row.requested).strftime("%d %b %Y")})
        idea_related = [r for r in out if r["stage"] in ("questions", "no_pdf")]
        no_pdf = [r for r in out if r["stage"] == "no_pdf"]
        return {"rows": out, "groups": dict(groups),
                "stages": [
                    {"label": "Unfinished applications", "n": len(out), "ids": [r["id"] for r in out],
                     "text": "Everyone who started the application form and has not sent it, without test addresses. This includes approved people who no longer need it."},
                    {"label": "Reached an idea-related step", "n": len(idea_related), "ids": [r["id"] for r in idea_related],
                     "text": f"Of the {len(out)}, {len(idea_related)} are at the idea questions or wrote an idea and stopped before sending. "
                             f"{groups.get('skipped', 0)} chose to skip the idea for now."},
                    {"label": "Idea written, no PDF", "n": len(no_pdf), "ids": [r["id"] for r in no_pdf],
                     "text": f"{len(no_pdf)} wrote an idea but did not send. The PDF was required for {sum(r['pdf_required'] for r in no_pdf)} of them when they last "
                             f"worked on it; since {local(skip_live):%d %b %H:%M} WAT it is optional. {groups.get('questions', 0)} are still at the questions."},
                ],
                "questions": [r["id"] for r in out if r["stage"] == "questions"],
                "no_reminder": sum(r["review"] == "no_reminder" for r in out), "to_review": sum(r["review"] == "review" for r in out),
                "skip_live": local(skip_live).isoformat()}

    # ---- Community ----------------------------------------------------------------------------------------------------

    def community(self, observed):
        from config.engage.models import Cheer, Comment, Post, Question
        from config.accounts.models import RoleAssignment
        o = observed.period
        posts = list(Post.objects.filter(author_id__in=self.ids, hidden=None, created__gte=o.start, created__lt=o.end).values_list("pk", "author_id"))
        staff_ws = set(RoleAssignment.objects.filter(identity_id__in=self.staff).values_list("pk", flat=True))
        comments = list(Comment.objects.filter(hidden=None, created__gte=o.start, created__lt=o.end).values_list("author_id", "post__author_id"))
        member_replies = [(a, b) for a, b in comments if a in self.ids]
        peer = [(a, b) for a, b in member_replies if b in self.ids and a != b]
        to_staff = [(a, b) for a, b in member_replies if b in staff_ws]
        self_replies = [(a, b) for a, b in member_replies if a == b]
        staff_replies = [(a, b) for a, b in comments if a in staff_ws and b in self.ids]
        cheerers = set(Cheer.objects.filter(member_id__in=self.ids, created__gte=o.start, created__lt=o.end).values_list("member_id", flat=True))
        questions = list(Question.objects.order_by("opens").values("pk", "prompt", "status", "owner_id", "opens"))
        return {"posts": len(posts), "authors": len({a for _, a in posts}), "author_ids": sorted({a for _, a in posts}),
                "member_replies": len(member_replies), "peer": len(peer), "helpers": len({a for a, _ in peer}), "to_staff": len(to_staff),
                "self": len(self_replies), "staff_replies": len(staff_replies), "cheerers": len(cheerers), "cheerer_ids": sorted(cheerers),
                "questions": [{"id": q["pk"], "prompt": q["prompt"], "status": q["status"], "owner": q["owner_id"],
                               "opens": local(q["opens"]).strftime("%d %b %Y") if q["opens"] else ""} for q in questions],
                "open_questions": sum(q["status"] == "open" for q in questions), "total_questions": len(questions)}

    # ---- Work -----------------------------------------------------------------------------------------------------------

    def work(self, observed):
        from config.engage.drafts import WEEK1, step_done
        from config.engage.models import Contribution, Draft, JoinRequest, Opening, Post, Challenge
        from config.operations.models import Submission, Task
        tasks = list(Task.objects.filter(assignee_id__in=self.ids, demo=False, title__istartswith="week 1")
                     .values_list("pk", "assignee_id", "status", "due", "title"))
        drafts = {(d.task_id, d.author_id): d for d in Draft.objects.filter(task_id__in=[t[0] for t in tasks])}
        handed = set(Submission.objects.filter(task_id__in=[t[0] for t in tasks]).values_list("task_id", flat=True))
        states, people = Counter(), defaultdict(list)
        due = None
        for pk, assignee, status, task_due, title in tasks:
            draft = drafts.get((pk, assignee))
            done = [s["key"] for s in WEEK1 if step_done(s, (draft.data if draft else {}) or {})]
            if pk in handed or status in ("submitted", "review", "approved"):
                state = "handed_in"
            elif status == "revision":
                state = "revision"
            elif done:
                state = "drafted"
            elif draft:
                state = "opened"
            else:
                state = "not_started"
            states[state] += 1
            people[state].append(assignee)
            if task_due and (due is None or task_due < due):
                due = task_due
        o = observed.period
        saved = Contribution.objects.filter(workspace_id__in=self.ids, kind="draft", at__gte=o.start, at__lt=o.end).count()
        openings = Opening.objects.filter(closed=None)
        now = self.now
        challenge = Challenge.objects.filter(starts__lte=now).order_by("-ends").first()
        entries = Post.objects.filter(challenge=challenge, hidden=None).count() if challenge else 0
        joins = JoinRequest.objects.filter(member_id__in=self.ids)
        project_events = [e for e in observed.events if e.category == "Projects"]
        labels = {"not_started": "Not started", "opened": "Opened, nothing drafted", "drafted": "Draft saved", "revision": "Revision requested", "handed_in": "Handed in"}
        return {"assigned": len(tasks), "states": [{"key": k, "label": labels[k], "n": states.get(k, 0), "members": sorted(people.get(k, []))} for k in labels],
                "not_started": states.get("not_started", 0), "drafts_saved": saved,
                "due": local(due).strftime("%d %B %Y").lstrip("0") if due else "", "openings": openings.count(),
                "joins": joins.count(), "joins_window": joins.filter(created__gte=o.start, created__lt=o.end).count(),
                "challenge": challenge.title if challenge else "", "entries": entries,
                "project_sessions": len({e.session for e in project_events}), "project_members": sorted({e.member for e in project_events})}

    # ---- Communications -------------------------------------------------------------------------------------------------

    def mail(self, observed):
        from config.engage.models import Email
        from config.engage.jobs import is_on
        o = observed.period
        rows = list(Email.objects.filter(created__gte=o.start, created__lt=o.end).values_list("kind", "status", "workspace_id", "clicked", "sent", "created"))
        member_rows = [r for r in rows if r[2] in self.ids]
        delivered_states = ("accepted", "delivered")
        kinds = Counter(r[0] for r in member_rows)
        by_kind = []
        for kind, label in Email.Kind.choices:
            sent = [r for r in member_rows if r[0] == kind and r[4]]
            if not sent and not kinds.get(kind):
                continue
            by_kind.append({"kind": kind, "label": SHORT_MAIL_LABELS.get(kind, label), "full": label, "created": kinds.get(kind, 0), "sent": len(sent),
                            "delivered": sum(r[1] in delivered_states for r in sent), "clicks": sum(1 for r in sent if r[3]),
                            "failed": sum(r[1] in ("bounced", "failed") for r in sent), "recipients": len({r[2] for r in sent})})
        by_kind.sort(key=lambda r: -r["sent"])
        session_sources = Counter(s.source for s in observed.sessions if s.source)
        led = sum(session_sources.values())
        recent = self.recent_campaign(member_rows)
        return {"created": len(member_rows), "sent": sum(1 for r in member_rows if r[4]), "delivered": sum(1 for r in member_rows if r[4] and r[1] in delivered_states),
                "recipients": len({r[2] for r in member_rows if r[4]}), "clicks": sum(1 for r in member_rows if r[3]),
                "byKind": by_kind, "sessions": len(observed.sessions), "led": led,
                "sources": [{"kind": k, "label": E.EMAIL_SOURCES.get(k, k).capitalize(), "n": n} for k, n in session_sources.most_common()],
                "news": is_on("news"), "recent": recent,
                "opens_tracked": False}

    def recent_campaign(self, rows):
        """The latest one-day batch of the same kind to ten or more members in the last 7 days, if there is one."""
        batches = defaultdict(list)
        for r in rows:
            if r[4] and self.now - r[4] <= timedelta(days=7):
                batches[(r[0], local(r[4]).date())].append(r)
        best = max(batches.items(), key=lambda kv: (kv[0][1], len(kv[1])), default=None)
        if not best or len(best[1]) < 10:
            return None
        (kind, day), batch = best
        first = min(r[4] for r in batch)
        hours = int((self.now - first).total_seconds() // 3600)
        return {"kind": kind, "day": day_label(day), "sent": len(batch), "delivered": sum(r[1] in ("accepted", "delivered") for r in batch),
                "clicks": sum(1 for r in batch if r[3]), "hours": hours}

    # ---- Guides (friction and release) ------------------------------------------------------------------------------------

    def guides(self, start=None, end=None):
        from config.guide.models import GuideEvent
        from config.accounts.models import RoleAssignment
        start, end = start or self.period.start, end or self.period.end
        identities = dict(RoleAssignment.objects.filter(pk__in=self.ids).values_list("identity_id", "pk"))
        rows = list(GuideEvent.objects.filter(identity_id__in=list(identities), created__gte=start, created__lt=end).values_list("kind", "identity_id", "detail"))
        auto = [r for r in rows if r[0] == "guide_auto"]
        per_member = Counter(identities[r[1]] for r in auto)
        sessions = [s for s in self.sessions if start <= s.start < end]
        return {"automatic": len(auto), "manual": sum(r[0] in ("guide_open", "help_open") for r in rows),
                "dismissed": sum(r[0] == "fold" for r in rows), "never_again": sum(r[0] == "fold" and r[2] == "once" for r in rows),
                "sessions": len(sessions), "per_session": round(len(auto) / len(sessions), 2) if sessions else None,
                "max_member": max(per_member.values(), default=0), "members": sorted(per_member)}


def build(scope, params=None, now=None):
    from . import period as P
    now = now or timezone.now()
    tracked = pop.tracking_start()
    p = P.build(params or {}, now=now, tracked_from=tracked)
    return Snapshot(scope, p, now)


def observed(scope, now=None, tracked=None):
    """Everything since visit tracking began: the fixed scope of the Analyse and Improve pages."""
    from . import period as P
    now = now or timezone.now()
    tracked = tracked or pop.tracking_start()
    start = tracked or now
    first = local(start).date()
    p = P.Period(start=start, end=now, cutoff=now, first=first, last=local(now).date(), key="observed", tracked_from=tracked)
    return Snapshot(scope, p, now)
