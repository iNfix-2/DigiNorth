"""What a member's Home shows first: one action, what changed since they last looked, and what's coming up.

The action is the first row of this list that applies (the order comes from the member-return brief):

    0. A required setup step only the member can do (community guidelines)
    1. Work returned for changes              -> View feedback
    2. An unread reply or decision            -> See what changed
    3. Work due within 48 hours or overdue    -> Finish my work
    4. A draft they started                   -> Continue my draft (or Review my work once every section is drafted)
    5. An introduction but no Week 1 draft    -> Use my introduction
    6. Week 1 not started                     -> Share one problem
    7. Approved work not in the portfolio     -> Add to portfolio
    8. Waiting on someone else                -> Help a teammate
    9. An open starter question               -> Answer it
   10. Nothing to do                          -> Explore projects

The rest of Home is built from real records only: what happened (notices, starter questions, project updates,
challenges), the member's open assignment, their next meeting, projects suggested for them and people to meet.
"""
from datetime import timedelta

from django.db.models import Count, Exists, Max, OuterRef, Q
from django.urls import reverse
from django.utils import timezone

from zoneinfo import ZoneInfo

from config.engage.drafts import WRITABLE, first_unfinished, form_for, introduction, one_name, progress, step_done, steps_of
from config.engage.models import (Answer, Challenge, Change, ChangeReply, Comment, Draft, FeedbackRequest, JoinRequest, Post,
                                  Question, Visit)
from config.operations import models as m
from config.operations import policies as p
from config.operations.mail_fields import due_text
from config.operations.templatetags.ui import when

# Notices that are about the member personally: someone replied, decided or asked for them.
PERSONAL = ("community:comment:", "review:", "project-member:", "idea-review:", "engage:")


# Actions that open the member's own writing get the pencil icon on their button.
EDITABLE = ("revision", "due", "draft", "intro", "problem")

# Week 1 section names as Home shows them, and what the next-step card says when that section is the next one to write.
SECTION_NAMES = {"problem": "Identify a problem", "bring": "Skills & learning goals", "feedback": "Feedback & next step"}
NEXT_SECTION = {
    "problem": "Say who faces the problem and why it matters in your Week 1 draft.",
    "bring": "Add your skills and learning goals to your Week 1 draft.",
    "feedback": "Add who gave you feedback and your next step to finish your Week 1 draft.",
}
# The lighter Week 1 (switch week1_light) asks for less, so Home says only what's needed: one sentence, a few words, one step.
NEXT_SECTION_LIGHT = {
    "problem": "Tap an area and write one sentence about a problem you've seen.",
    "bring": "Say what you'd like to learn, in a few words.",
    "feedback": "Write one small next step. Then you can submit your Week 1.",
}


def action(kind, title, detail, url, label, minutes, why=""):
    return {"kind": kind, "title": title, "detail": detail, "url": url, "label": label, "minutes": minutes, "why": why,
            "editable": kind in EDITABLE}


def week_label(task):
    """'Week 1' for 'Week 1: Problem mapping', else empty."""
    head, sep, _rest = task.title.partition(":")
    return head.strip() if sep and head.strip().lower().startswith("week") else ""


def work_name(task):
    """'Problem mapping' for 'Week 1: Problem mapping', else the whole title."""
    head, sep, rest = task.title.partition(":")
    return rest.strip() if sep and rest.strip() and head.strip().lower().startswith("week") else task.title


def due_label(moment):
    """'Due 15 Jan 2027, 5 pm WAT'."""
    local = timezone.localtime(moment)
    return f"Due {local.day} {local:%b %Y}, {clock(local)} {local.tzname()}"


def clock(local, meridiem=True):
    text = f"{local.hour % 12 or 12}" + (f":{local:%M}" if local.minute else "")
    return f"{text} {'am' if local.hour < 12 else 'pm'}" if meridiem else text


def draft_url(task):
    return reverse("work-draft", args=[task.pk]) if not task.report else reverse("operations:detail", args=["task", task.pk])


def personal_unread(workspace):
    query = Q()
    for prefix in PERSONAL:
        query |= Q(event_key__startswith=prefix)
    return workspace.operations_notices.filter(query, read__isnull=True).order_by("-created", "-pk")


def live_questions(workspace):
    """Starter questions this member can answer now: open, inside their dates, for everyone or for their cohort."""
    from config.engage.jobs import is_on
    if not is_on("rhythm"):
        return Question.objects.none()
    now = timezone.now()
    cohorts = set(m.Task.objects.filter(assignee=workspace, cohort__isnull=False).values_list("cohort_id", flat=True))
    rows = (Question.objects.filter(status=Question.Status.OPEN, opens__lte=now)
            .filter(Q(closes__isnull=True) | Q(closes__gt=now))
            .filter(Q(cohort__isnull=True) | Q(cohort_id__in=cohorts))
            .filter(Q(project__isnull=True) | Q(project__scope=workspace.scope, project__demo=workspace.identity.development_only))
            .exclude(answers__member=workspace).select_related("project").order_by("opens", "pk"))
    return rows


def unanswered_post(workspace):
    """A recent question or first post from someone else that nobody has replied to yet."""
    since = timezone.now() - timedelta(days=21)
    from config.engage.points import posts_for
    rows = (posts_for(workspace).filter(hidden=None, created__gte=since).exclude(author__identity_id=workspace.identity_id)
            .annotate(replies=Count("comments", filter=Q(comments__hidden=None))).filter(replies=0).defer("image")
            .select_related("author__identity__user").order_by("-created"))
    return rows.filter(kind=Post.Kind.QUESTION).first() or rows.first()


def pick(workspace, progress_row=None, now=None):
    """The one action for the top of Home."""
    now = now or timezone.now()
    if progress_row:
        # Only an access step comes before real work: agreeing to the community guidelines. Profile details and other
        # setup steps wait in the onboarding panel lower down, so they never hide the member's first contribution.
        from config.people.models import Requirement
        guidelines = Requirement.Source.GUIDELINES
        mine = next((step for step in progress_row.get("steps", []) if step["required"] and not step["done"] and step["can_complete"]
                     and step.get("source") == guidelines), None)
        if mine:
            return action("setup", mine["title"], mine["description"] or "Read and agree to how we treat each other here.",
                          reverse("people:index", fragment="onboarding"), "Read and agree", 3,
                          "Everyone agrees to these before taking part.")
    tasks = m.Task.objects.filter(assignee=workspace, demo=workspace.identity.development_only)
    returned = tasks.filter(status=m.Task.Status.REVISION).order_by("due", "pk").first()
    if returned:
        review = m.WorkReview.objects.filter(submission__task=returned).order_by("-created", "-pk").first()
        said = review.feedback.strip()[:180] if review and review.feedback.strip() else "Your reviewer asked for a change. Your answers are saved."
        from config.engage.drafts import kind_review
        return action("revision", "One change to make" if kind_review() else "Add what’s missing", said,
                      draft_url(returned) + "#feedback", "Make the change" if kind_review() else "View feedback", 3,
                      "Your last answer is already filled in.")
    notice = personal_unread(workspace).first()
    if notice:
        title, detail = notice_copy(notice)
        return action("notice", title, detail, reverse("notice-open", args=[notice.pk]), "See what changed", 2, "")
    open_blockers = m.Blocker.objects.filter(task=OuterRef("pk"), resolved__isnull=True)
    editable = tasks.filter(status__in=WRITABLE).exclude(Exists(open_blockers))
    soon = editable.filter(due__isnull=False, due__lte=now + timedelta(hours=48)).order_by("due", "pk").first()
    if soon:
        return action("due", "Finish my work", f"{soon.title} · due {due_text(soon.due)}", draft_url(soon), "Finish my work", 15,
                      "It's due soon. Your draft saves as you go.")
    first = application_card(workspace, editable) or first_win_card(workspace, now)
    if first:
        return first
    started = (Draft.objects.filter(author=workspace, task__in=editable).select_related("task").order_by("task__due", "-updated").first())
    if started and started.data:
        done, total = progress(started)
        why = f"Due {due_text(started.task.due)}." if started.task.due else ""
        if done >= total and not started.task.report:
            return action("ready", "Your draft is ready to check", f"All {total} sections of {work_name(started.task)} are drafted. "
                          "Read it through, then submit it for review.", reverse("work-draft-preview", args=[started.task.pk]),
                          "Review my work", 3, why)
        index = first_unfinished(started)
        if started.form == "week1":
            step = steps_of(started)[index]
            if step.get("next_first") and done == total - 1:
                title, detail = "One sentence left in your Week 1", "Part 3 only needs your next step: one sentence, then hand it in."
            elif step.get("light"):
                title = "One part left in your Week 1" if done == total - 1 else "Continue your problem map"
                detail = NEXT_SECTION_LIGHT.get(step["key"], "")
            else:
                title, detail = "Continue your problem map", NEXT_SECTION.get(step["key"], "")
            if one_name() and not (step.get("next_first") and done == total - 1):
                # Switch week1_names: the card says which part is next, by the name the writing page's tabs use.
                title = "One part left in your Week 1" if done == total - 1 else "Continue your Week 1"
                detail = f"Next: {step['name']}. {detail}".strip()
        else:
            title, detail = "Continue your draft", f"{started.task.title} · {done} of {total} sections drafted"
        return action("draft", title, detail, draft_url(started.task) + (f"?step={index}" if not started.task.report else ""),
                      "Continue my draft", 3, why)
    if wants_hello(workspace):
        hello = action("hello", "Say hello to the community", "One line is enough. We started it from what you told us: change "
                       "anything you like, then post it.", reverse("community-feed"), "Post my hello", 1, "")
        hello["text"] = hello_text(workspace)
        return hello
    week1 = next((task for task in editable.order_by("due", "pk") if form_for(task) == "week1"), None)
    intro = introduction(workspace) if week1 else None
    if week1 and intro:
        return action("intro", "Use my introduction", "You already wrote about yourself in Community. Copy the lines you want into "
                      "your Week 1 draft: your post stays as it is.", draft_url(week1) + "?step=0", "Use my introduction", 5,
                      f"Week 1 is due {due_text(week1.due)}." if week1.due else "")
    if week1:
        from config.engage.first_step import can_offer
        if can_offer(workspace):
            # Release 1: the first step is two short answers right here, and the member chooses who sees them.
            from config.behaviour.record import once
            once("first_card_shown", workspace, "task", week1.pk, key=f"first_card_shown:{workspace.pk}:{timezone.localdate(now)}")
            return action("first-share", "What’s one problem you’ve noticed?",
                          "Two short answers are enough. They become part 1 of your Week 1, and you can change them later.",
                          reverse("first-step"), "Save my first step", 2, "")
        return action("problem", "What could you help solve?", "Start with one problem you’ve seen at school or in your community.",
                      draft_url(week1), "Share one problem", 3, "Only you can see your draft until you submit it.")
    from config.engage.portfolio import suggestions
    approved = next((row for row in suggestions(workspace) if row["why"] == "Approved work"), None)
    if approved:
        return action("portfolio", "Add your approved work to your portfolio", f"{approved['title']} was approved. Record what you did "
                      "so you can show it later.", f"{reverse('portfolio')}?add={approved['source']}&id={approved['id']}",
                      "Add to portfolio", 2, "Only you see it until you choose to share it.")
    waiting = (tasks.filter(status__in=(m.Task.Status.SUBMITTED, m.Task.Status.REVIEW)).exists()
               or JoinRequest.objects.filter(member=workspace, decided=None).exists()
               or FeedbackRequest.objects.filter(draft__author=workspace, state=FeedbackRequest.State.REQUESTED).exists())
    if waiting:
        question = live_questions(workspace).first()
        if question:
            return action("help", "Help a teammate", question.prompt, reverse("question", args=[question.pk]), "Answer it", question.minutes,
                          "While you wait for a reply, your answer can help another team.")
        post = unanswered_post(workspace)
        if post:
            return action("help", "Help a teammate", "A teammate is waiting for a first reply. Read their post and share a suggestion.", reverse("community-post", args=[post.pk]),
                          "Reply", 3, "Nobody has replied yet.")
    question = live_questions(workspace).first()
    if question:
        who = f"The {question.project.title} team will see your answer." if question.project_id else ""
        return action("question", question.prompt, who or "One answer helps a real project, and you’ll see what they do with it.",
                      reverse("question", args=[question.pk]), "Answer it", question.minutes, "")
    meeting = p.records(workspace, "meeting").filter(cancelled=False, starts__gte=now).order_by("starts").first()
    return action("explore", "Explore projects", "See which teams are looking for people, and try a small task before you join.",
                  reverse("open-projects"), "Explore projects", 5,
                  f"Next meeting: {meeting.title}, {when(meeting.starts)}." if meeting else "")


def application_card(workspace, editable):
    """Start from my application (switch from_application, website): a member who described a problem when they applied,
    and hasn't written part 1 of Week 1, is pointed to their own words to start from. None otherwise."""
    from config.engage.drafts import application_words, part_one_empty
    week1 = next((task for task in editable.order_by("due", "pk") if form_for(task) == "week1"), None)
    if week1 is None:
        return None
    draft = Draft.objects.filter(task=week1, author=workspace).first()
    if draft and not part_one_empty(draft):
        return None
    words = application_words(workspace)
    if not words:
        return None
    line = words["who"].split("\n")[0].strip()
    quoted = line if len(line) <= 90 else line[:90].rsplit(" ", 1)[0] + "\u2026"
    return action("application", "Start Week 1 from your application",
                  f"When you applied, you wrote: \u201c{quoted}\u201d Use it as part 1 and change anything you like.",
                  draft_url(week1) + "?step=0", "Use my application", 2,
                  f"Week 1 is due {due_text(week1.due)}." if week1.due else "")


def first_win_card(workspace, now):
    """First win (switch first_win, website): the private one-sentence first step comes before the hello, and once it's
    saved the member is offered to share it as their hello. None when neither applies."""
    from config.engage import first_step as fs
    if workspace.role != "member" or not fs.first_win():
        return None
    step = fs.share_offer(workspace, now)
    if step:
        card = action("first-saved", "Saved. That’s the first part of your Week 1.",
                      "Want ideas from other members? Share it as your hello. Change anything you like before it goes up.",
                      reverse("community-feed"), "Post my hello", 1, "")
        card["text"] = fs.hello_with(workspace, step)
        return card
    week1 = fs.offer_now(workspace, now)
    if week1 is None:
        return None
    from config.behaviour.record import once
    once("first_card_shown", workspace, "task", week1.pk, key=f"first_card_shown:{workspace.pk}:{timezone.localdate(now)}",
         detail="light")
    card = action("first-light", "What’s one problem you’ve noticed?",
                  "Tap an area, then finish the sentence. Only you can see it until you choose to share it.",
                  reverse("first-step"), "Save it, only for me", 2, "")
    card.update(fs.light_form(workspace))
    if card["examples"]:
        # Week 1 examples (switch first_pick): picking a problem they recognise is easier than thinking of one.
        card["detail"] = "Tap an area, then pick the closest example or write your own. Only you can see it until you choose to share it."
    return card


def feature_on(key):
    from config.behaviour.features import feature
    return feature(key)


def skipped(key):
    from config.behaviour.models import Event
    return Event.objects.filter(key=key).exists()


def wants_hello(workspace):
    """Easy start: a member who has never posted is offered a one-line hello first, unless they chose Not now."""
    from config.behaviour.features import for_web
    return (for_web("say_hello") and not Post.objects.filter(author=workspace).exists()
            and not skipped(f"hello_skip:{workspace.pk}"))


def short_school(name):
    """'Air Force Institute of Technology (AFIT), Kaduna' reads better as 'AFIT' in a hello."""
    name = (name or "").strip()
    if "(" in name and ")" in name.split("(", 1)[1]:
        return name.split("(", 1)[1].split(")", 1)[0].strip() or name
    return name.split(",")[0].strip()


def words_of(text):
    return [word.strip() for word in (text or "").replace(";", ",").split(",") if word.strip()]


def hello_text(workspace):
    """A first line built only from what the member told us, for them to change. It is never posted for them."""
    from config.learning.services import application_for
    from config.people.models import Profile
    user = workspace.identity.user
    first = user.first_name.strip() or (user.get_full_name().split() or [""])[0]
    app = application_for(workspace)
    profile = Profile.objects.filter(identity=workspace.identity).first()
    course = ((app.field if app else "") or (profile.department if profile else "")).strip()
    school = short_school((app.institution if app else "") or (profile.institution if profile else ""))
    interests = [word.lower() for word in words_of(profile.interests if profile else "")][:2]
    line = f"Hi everyone, I'm {first}" if first else "Hi everyone"
    if course:
        line += f". I study {course}" + (f" at {school}" if school else "")
    elif school:
        line += f" from {school}"
    line += "."
    if interests:
        line += f" I'm interested in {' and '.join(interests)}."
    return line


# Easy start: what the long registration form used to ask, now one tap question at a time on Home, saved on the profile.
LEVELS = ("100 level", "200 level", "300 level", "400 level", "500 level", "Final year", "Postgraduate", "Graduated", "Not a student")
SKILLS = ("Coding", "Design", "Writing", "Electronics", "Data and spreadsheets", "Photos and video", "Research",
          "Speaking and organising", "Nothing yet, I'm here to learn")
ABOUT = (
    {"key": "level", "field": "academic_level", "prompt": "Which level are you in?", "options": LEVELS, "many": False,
     "who": "Only the DigiNorth team sees this."},
    {"key": "skills", "field": "skills", "prompt": "What can you already do? Tap any that fit.", "options": SKILLS, "many": True,
     "who": "Shown on your member card, so teams can find you."},
    {"key": "interests", "field": "interests", "prompt": "What would you like to learn or build? Tap any.", "options": None, "many": True,
     "who": "Shown on your member card. We use it to suggest projects and people."},
)


def about_questions():
    from .member_pages import INTERESTS
    return [{**row, "options": row["options"] or INTERESTS} for row in ABOUT]


def about_card(workspace):
    """The next unanswered, unskipped About you question, or None. Answered means the profile field already has words."""
    if not feature_on("about_you"):
        return None
    from config.people.models import Profile
    profile = Profile.objects.filter(identity=workspace.identity).first()
    rows = about_questions()
    left = [row for row in rows if not (getattr(profile, row["field"], "") if profile else "").strip()
            and not skipped(f"about_skip:{workspace.pk}:{row['key']}")]
    if not left:
        return None
    row = left[0]
    return {**row, "number": rows.index(row) + 1, "total": len(rows)}


def last_visit(workspace, now=None):
    """When they were last here before this sitting (a gap of an hour or more counts as a new visit)."""
    now = now or timezone.now()
    previous = Visit.objects.filter(workspace=workspace, started__lt=now - timedelta(hours=1)).order_by("-started").first()
    return previous.started if previous else None


def since(workspace, now=None):
    """Real things that happened since their last visit. Empty on a first visit, when Home shows 'Explore DigiNorth'."""
    now = now or timezone.now()
    before = last_visit(workspace, now)
    if before is None:
        return {"first": True, "rows": []}
    rows = []
    for notice in workspace.operations_notices.filter(created__gt=before).order_by("-created")[:4]:
        rows.append({"title": notice.title, "when": notice.created, "url": reverse("notice-open", args=[notice.pk]),
                     "unread": notice.read is None})
    from config.engage.points import posts_for
    posts = posts_for(workspace).filter(created__gt=before, hidden=None).exclude(author=workspace).count()
    if posts:
        rows.append({"title": f"{posts} new post{'s' if posts != 1 else ''} in Community", "when": None,
                     "url": reverse("community-feed"), "unread": True})
    return {"first": False, "rows": rows, "before": before}


def coming_up(workspace, now=None, limit=3):
    """Next meetings, each with the member's own reply, so Home can say 'Confirm attendance' or 'You're going'."""
    now = now or timezone.now()
    meetings = list(p.records(workspace, "meeting").filter(cancelled=False, starts__gte=now).order_by("starts")[:limit])
    replies = {row.meeting_id: row for row in m.Registration.objects.filter(meeting__in=meetings, participant=workspace)}
    rows = []
    for meeting in meetings:
        reply = replies.get(meeting.pk)
        going = bool(reply and reply.response == m.Registration.Response.ACCEPTED)
        answered = bool(reply and reply.response != m.Registration.Response.PENDING)
        rows.append({
            "meeting": meeting, "going": going, "answered": answered,
            "response": reply.get_response_display() if answered else "",
            "url": reverse("operations:detail", args=["meeting", meeting.pk]),
            "confirm": reverse("operations:action", args=["meeting", "register", meeting.pk]),
            "change": reverse("operations:action", args=["meeting", "respond", meeting.pk]) if reply else "",
        })
    return rows


def this_week(workspace):
    """The member's open assignment, how far the draft has got and when it's due."""
    task = (m.Task.objects.filter(assignee=workspace, demo=workspace.identity.development_only, status__in=(*WRITABLE, m.Task.Status.SUBMITTED, m.Task.Status.REVIEW))
            .order_by("due", "pk").first())
    if not task:
        return None
    draft = Draft.objects.filter(task=task, author=workspace).first()
    done, total = progress(draft) if draft else (0, 3 if form_for(task) == "week1" else 1)
    return {"task": task, "done": done, "total": total, "due": due_text(task.due), "url": draft_url(task),
            "submitted": task.status in (m.Task.Status.SUBMITTED, m.Task.Status.REVIEW),
            "percent": 100 * done // total if total else 0}


# ---- The panels around the next step -------------------------------------------------------------------------------------

def notice_copy(notice):
    """Title and one line for the next-step card when the action is an unread notice."""
    if notice.event_key.startswith("engage:change:"):
        first = notice.title.split(". ")[0].rstrip(".")
        return first, "See what changed and share your feedback."
    return notice.title, (notice.body.strip()[:160] if notice.body.strip() else "Open it to see what happened.")


def ago(moment, now):
    """'Now', '18m', '3h', '2d': the short time in activity rows."""
    seconds = max(0, (now - moment).total_seconds())
    if seconds < 60:
        return "Now"
    if seconds < 3600:
        return f"{int(seconds // 60)}m"
    if seconds < 86400:
        return f"{int(seconds // 3600)}h"
    return f"{int(seconds // 86400)}d"


def first_line(text, size=120):
    line = next((part.strip() for part in (text or "").splitlines() if part.strip()), "")
    return line if len(line) <= size else line[:size - 1].rstrip() + "…"


def _key_pk(key, prefix, part=0):
    try:
        return int(key[len(prefix):].split(":")[part])
    except (ValueError, IndexError):
        return None


def notice_row(notice):
    """An activity row for one of the member's notices: who did it, what happened, and where it opens."""
    key = notice.event_key
    row = {"actor": None, "verb": "", "subject": "", "tail": "", "headline": notice.title, "excerpt": first_line(notice.body),
           "when": notice.created, "url": reverse("notice-open", args=[notice.pk]), "icon": "message-circle", "tone": "",
           "unread": notice.read is None, "key": key}
    if key.startswith("review:"):
        review = m.WorkReview.objects.filter(pk=_key_pk(key, "review:")).select_related("reviewer", "submission__task").first()
        if review:
            task = review.submission.task
            name = week_label(task) or task.title
            row["actor"] = review.reviewer
            row["headline"] = (f"{name} needs more detail" if review.status == m.Task.Status.REVISION
                               else f"{name} was approved" if review.status == m.Task.Status.APPROVED else row["headline"])
            row["excerpt"] = first_line(review.feedback) or row["excerpt"]
            row["icon"] = "pencil-line" if review.status == m.Task.Status.REVISION else "check"
            row["tone"] = "" if review.status == m.Task.Status.REVISION else "green"
    elif key.startswith("engage:change:"):
        change = Change.objects.filter(pk=_key_pk(key, "engage:change:")).select_related("author").first()
        row["headline"], row["excerpt"] = notice_copy(notice)
        row["icon"], row["tone"] = "layers", "purple"
        if change:
            row["actor"] = change.author
    elif key.startswith("community:comment:"):
        comment = Comment.objects.filter(pk=_key_pk(key, "community:comment:")).select_related("author").first()
        if comment:
            row.update(actor=comment.author, verb="replied to", subject="your post", headline="", excerpt=first_line(comment.body))
    elif key.startswith("engage:change-reply:"):
        reply = ChangeReply.objects.filter(pk=_key_pk(key, "engage:change-reply:")).select_related("member").first()
        if reply:
            row.update(actor=reply.member, excerpt=first_line(reply.body) or row["excerpt"])
    elif key.startswith("engage:answer:"):
        answer = Answer.objects.filter(pk=_key_pk(key, "engage:answer:")).select_related("member").first()
        if answer:
            row.update(actor=answer.member, excerpt=first_line(answer.text or answer.choice) or row["excerpt"])
    elif key.startswith("community:challenge:"):
        challenge = Challenge.objects.filter(pk=_key_pk(key, "community:challenge:")).select_related("created_by").first()
        if challenge:
            row.update(actor=challenge.created_by, verb="posted a weekly challenge", headline="", excerpt=challenge.title,
                       icon="trophy", tone="green")
    return row


def activity(workspace, now=None, limit=3):
    """What happened that this member can act on or would want to see, newest first.

    Heading: 'Explore DigiNorth' on a first visit; 'Since your last visit' when something happened since then;
    otherwise 'Recent activity' (the last two weeks), so the heading never claims rows are new when they are not.
    """
    now = now or timezone.now()
    before = last_visit(workspace, now)
    window = now - timedelta(days=14)
    rows = [notice_row(notice) for notice in workspace.operations_notices.filter(created__gte=window).order_by("-created", "-pk")[:12]]
    announced = {_key_pk(row["key"], "community:challenge:") for row in rows if row["key"].startswith("community:challenge:")}
    for question in live_questions(workspace).filter(opens__gte=window).select_related("owner").order_by("-opens")[:6]:
        project = question.project.title if question.project_id else ""
        rows.append({"actor": question.owner, "verb": "asked a question" + (" in" if project else ""), "subject": project, "tail": "",
                     "headline": "", "excerpt": question.prompt, "when": question.opens, "url": reverse("question", args=[question.pk]),
                     "icon": "message-circle", "tone": "", "unread": False, "key": ""})
    from config.engage.points import posts_for
    for post in (posts_for(workspace).filter(hidden=None, created__gte=window).exclude(author=workspace)
                 .select_related("author", "project").defer("image").order_by("-created")[:8]):
        if post.project_id:
            verb, subject, tail, icon, tone = "shared a", post.project.title, " update", "layers", "purple"
        elif post.kind == Post.Kind.QUESTION:
            verb, subject, tail, icon, tone = "asked in", "Community", "", "message-circle", ""
        else:
            verb, subject, tail, icon, tone = "posted in", "Community", "", "message-circle", ""
        rows.append({"actor": post.author, "verb": verb, "subject": subject, "tail": tail, "headline": "",
                     "excerpt": first_line(post.body), "when": post.created, "url": reverse("community-post", args=[post.pk]),
                     "icon": icon, "tone": tone, "unread": False, "key": ""})
    for challenge in (Challenge.objects.filter(starts__lte=now, ends__gt=now, starts__gte=window).exclude(pk__in=announced)
                      .select_related("created_by").order_by("-starts")[:2]):
        rows.append({"actor": challenge.created_by, "verb": "posted a weekly challenge", "subject": "", "tail": "", "headline": "",
                     "excerpt": challenge.title, "when": challenge.starts, "url": reverse("challenge", args=[challenge.pk]),
                     "icon": "trophy", "tone": "green", "unread": False, "key": ""})
    rows.sort(key=lambda row: row["when"], reverse=True)
    if before is None:
        title, shown = "Explore DigiNorth", rows[:limit]
    else:
        fresh = [row for row in rows if row["when"] > before]
        title, shown = ("Since your last visit", fresh[:limit]) if fresh else ("Recent activity", rows[:limit])
    faces(workspace, [row["actor"] for row in shown if row["actor"]])
    for row in shown:
        row["ago"] = ago(row["when"], now)
        person = row["actor"]
        row["name"] = person_name(person) if person else ""
        row["photo"] = getattr(person, "face_url", "") if person else ""
        row["initials"] = initials_of(row["name"] or row["headline"])
    return {"title": title, "rows": shown, "first": before is None}


def person_name(person):
    user = person.identity.user
    return user.get_full_name().strip() or user.first_name or "A member"


def initials_of(text):
    return "".join(part[0].upper() for part in text.split()[:2] if part[:1].isalnum()) or "DN"


def faces(workspace, people):
    """Give each person a face_url when this member may see their photo (in their community, with a photo, not hidden)."""
    from config.engage import points as P
    from config.engage.community import left_directory, photo_owners
    people = [person for person in people if person is not None]
    if not people:
        return people
    visible = set(P.people(workspace).filter(pk__in={person.pk for person in people}).values_list("pk", flat=True))
    hidden = left_directory()
    photos = photo_owners([person.identity_id for person in people])
    for person in people:
        allowed = person.pk in visible and person.identity_id in photos and (person.identity_id not in hidden or person.pk == workspace.pk)
        person.face_url = reverse("member-photo", args=[person.pk]) if allowed else ""
    return people


def progress_card(workspace):
    """The member's open assignment as Home's 'My progress' card: sections, how many are drafted, and the deadline."""
    statuses = (*WRITABLE, m.Task.Status.SUBMITTED, m.Task.Status.REVIEW)
    task = (m.Task.objects.filter(assignee=workspace, demo=workspace.identity.development_only, status__in=statuses)
            .order_by("due", "pk").first())
    if not task:
        return None
    draft = Draft.objects.filter(task=task, author=workspace).first()
    writable = task.status in WRITABLE
    if draft:
        steps, data = steps_of(draft), draft.data or {}
    else:
        from config.engage.drafts import FORMS
        steps, data = FORMS.get(form_for(task), FORMS["general"]), {}
    done_flags = [step_done(step, data) for step in steps]
    current = next((n for n, done in enumerate(done_flags) if not done), None) if writable else None
    base = draft_url(task)
    # Switch week1_names: each part keeps the name its tab has on the writing page, and there's one count, parts written.
    names = (draft.form if draft else form_for(task)) == "week1" and one_name()
    sections = [{"title": step["name"] if names else step["title"] if step.get("next_first") else SECTION_NAMES.get(step["key"], step["name"]),
                 "complete": done_flags[n], "current": n == current,
                 "url": base + (f"?step={n}" if writable and not task.report else "")} for n, step in enumerate(steps)]
    done, total = sum(done_flags), len(steps)
    count = (f"{done} of {total} part{'s' if total != 1 else ''} written" if names
             else f"{done} of {total} section{'s' if total != 1 else ''} drafted")
    if task.status == m.Task.Status.SUBMITTED:
        status = "Submitted · waiting for review"
    elif task.status == m.Task.Status.REVIEW:
        status = "Under review"
    elif task.status == m.Task.Status.REVISION:
        from config.engage.drafts import kind_review
        status = f"{'One change to make' if kind_review() else 'Changes requested'} · {count if names else f'{done} of {total} drafted'}"
    else:
        status = count
    return {"task": task, "week": week_label(task), "title": work_name(task), "status": status, "sections": sections,
            "percent": 100 * done // total if total else 0, "finished": done == total, "one_count": names,
            "deadline": due_label(task.due) if task.due else "", "url": base}


def meeting_card(workspace, now=None):
    """The next meeting as Home's 'Coming up' card, with the member's own reply."""
    rows = coming_up(workspace, now, limit=1)
    if not rows:
        return None
    row = rows[0]
    meeting = row["meeting"]
    try:
        zone = ZoneInfo(meeting.timezone_name or "Africa/Lagos")
    except Exception:
        zone = timezone.get_current_timezone()
    start, end = meeting.starts.astimezone(zone), meeting.ends.astimezone(zone)
    same_half = (start.hour < 12) == (end.hour < 12) and start.date() == end.date()
    begin = f"{start.hour % 12 or 12}:{start:%M}" + ("" if same_half else f" {'am' if start.hour < 12 else 'pm'}")
    finish = f"{end.hour % 12 or 12}:{end:%M} {'am' if end.hour < 12 else 'pm'}"
    place = meeting.location.strip()
    if meeting.format == m.Meeting.Format.VIRTUAL:
        location = "Online"
    else:
        location = " · ".join(part for part in (place, "Hybrid" if meeting.format == m.Meeting.Format.HYBRID else "") if part)
    return {"meeting": meeting, "month": f"{start:%b}".upper(), "day": f"{start:%d}", "name": meeting.title,
            "time": f"{start:%a}, {begin} – {finish} {start.tzname()}", "location": location, "url": row["url"],
            "going": row["going"], "answered": row["answered"], "response": row["response"],
            "rsvp": row["change"] if row["answered"] and row["change"] else row["confirm"]}


COVERS = 4


def projects_for(workspace, now=None, limit=2):
    """The top project suggestions as cards. Projects have no picture yet, so each gets one of the illustrated covers."""
    from config.engage.recommend import recommend
    cards = []
    for row in recommend(workspace, limit=limit, now=now):
        project, opening = row["project"], row["opening"]
        roles = [line.strip() for line in (opening.roles or "").splitlines() if line.strip()]
        summary = first_line(opening.looking_for, 90) or first_line(project.objectives, 90)
        cards.append({"project": project, "name": project.title, "summary": summary, "tag": roles[0] if roles else project.stage.name,
                      "minutes": row["minutes"], "url": reverse("project-page", args=[project.pk]), "saved": row["saved"], "cover_name": f"{project.pk % COVERS + 1}.svg",
                      "reason": row["reason"]})
    if len(cards) < limit:
        # Not enough matches: fill with other teams that are open to new people (never ones they said 'Not for me' to).
        from config.engage.models import Dismissal, Opening
        from config.engage.projects import scoped_projects
        skip = {card["project"].pk for card in cards}
        skip |= set(Dismissal.objects.filter(member=workspace, kind="project").values_list("target", flat=True))
        skip |= set(m.ProjectMember.objects.filter(participant=workspace, ended=None).values_list("project_id", flat=True))
        skip |= set(workspace.join_requests.values_list("project_id", flat=True))
        saved = set(Dismissal.objects.filter(member=workspace, kind="saved").values_list("target", flat=True))
        for opening in (Opening.objects.filter(closed=None, project__in=scoped_projects(workspace)).exclude(project__lead=workspace)
                        .exclude(project_id__in=skip).select_related("project__stage").order_by("-opened")[:limit - len(cards)]):
            project = opening.project
            roles = [line.strip() for line in (opening.roles or "").splitlines() if line.strip()]
            cards.append({"project": project, "name": project.title, "tag": roles[0] if roles else project.stage.name,
                          "summary": first_line(opening.looking_for, 90) or first_line(project.objectives, 90), "minutes": None,
                          "url": reverse("project-page", args=[project.pk]), "saved": project.pk in saved,
                          "cover_name": f"{project.pk % COVERS + 1}.svg", "reason": "Open to new members"})
    return cards


def collaborators(workspace, limit=4):
    """Up to four people in the member's community who have a photo and haven't left the directory."""
    from config.engage import points as P
    from config.engage.community import left_directory, photo_owners
    people = list(P.people(workspace).exclude(identity=workspace.identity).select_related("identity__user"))
    hidden = left_directory()
    photos = photo_owners([person.identity_id for person in people])
    seen, chosen = set(), []
    recent = dict(Visit.objects.filter(workspace__in=people).values_list("workspace_id").annotate(last=Max("started")))
    for person in sorted(people, key=lambda row: recent.get(row.pk) or timezone.now() - timedelta(days=3650), reverse=True):
        if person.identity_id in photos and person.identity_id not in hidden and person.identity_id not in seen:
            seen.add(person.identity_id)
            person.face_url = reverse("member-photo", args=[person.pk])
            chosen.append(person)
        if len(chosen) == limit:
            break
    return chosen


def first_steps(workspace, progress=None):
    """Release 1's progress line: the first things that matter, each ticked only when the records show it happened."""
    from config.behaviour.features import feature
    from config.engage.models import FirstStep
    if not feature("first_share"):
        return None
    step = FirstStep.objects.filter(workspace=workspace).select_related("post").first()
    posts = Post.objects.filter(author=workspace, hidden=None)
    shared = posts.exists()
    replied = Comment.objects.filter(post__in=posts, hidden=None).exclude(author=workspace).exists()
    handed = m.Task.objects.filter(assignee=workspace, submissions__isnull=False).exists()
    if one_name() and not handed:
        # Switch week1_names: until Week 1 is handed in, My progress counts only its parts.
        return None
    private = bool(step and step.audience == FirstStep.Audience.PRIVATE and not step.post_id)
    from config.engage.first_step import first_win
    if first_win():
        # First win: the line starts with a step that really is done (they were approved), then follows the new order:
        # a private problem first, then sharing it, a reply, and handing in.
        problem = bool(step) or Draft.objects.filter(author=workspace, form="week1").exclude(data={}).exists() or handed
        rows = [
            {"title": "You joined DigiNorth", "done": True, "note": ""},
            {"title": "Note one problem you’ve noticed", "done": problem,
             "note": "Saved privately in your Week 1. Share it when you’re ready, to get replies." if private and not shared else ""},
            {"title": "Say hello in one line", "done": shared, "note": ""},
            {"title": "Get a reply from someone", "done": replied, "note": "" if replied or not shared else "Waiting for replies"},
            {"title": "Hand in Week 1", "done": handed, "note": ""},
        ]
        return {"rows": rows, "done": sum(row["done"] for row in rows), "total": len(rows), "share_later": private}
    if feature("say_hello"):
        problem = bool(step) or Draft.objects.filter(author=workspace, form="week1").exclude(data={}).exists() or handed
        rows = [
            {"title": "Say hello in one line", "done": shared, "note": ""},
            {"title": "Get a reply from someone", "done": replied, "note": "" if replied or not shared else "Waiting for replies"},
            {"title": "Note one problem you’ve noticed", "done": problem,
             "note": "Saved privately in your Week 1. Share it when you’re ready, to get replies." if private and not shared else ""},
            {"title": "Hand in Week 1", "done": handed, "note": ""},
        ]
        return {"rows": rows, "done": sum(row["done"] for row in rows), "total": len(rows), "share_later": private}
    rows = [
        {"title": "Share a problem you’ve noticed", "done": shared,
         "note": "Saved privately in your Week 1. Share it when you’re ready, to get replies." if private and not shared else ""},
        {"title": "Get a reply from someone", "done": replied, "note": "" if replied or not shared else "Waiting for replies"},
        {"title": "Draft all three parts of Week 1", "done": bool(progress and progress.get("finished")) or handed, "note": ""},
        {"title": "Hand in Week 1", "done": handed, "note": ""},
    ]
    return {"rows": rows, "done": sum(row["done"] for row in rows), "total": len(rows), "share_later": private}


def learning_card(workspace):
    """Release 2: the member's next learning step and their mentor, or an invitation to start. None when switched off."""
    from config.behaviour.features import feature
    if not feature("learning"):
        return None
    from config.learning import services
    found = services.state(workspace)
    found["mentor_name"] = services.name_of(found["mentorship"].mentor) if found["mentorship"] else ""
    found["asks"] = [{"match": row, "name": services.name_of(row.learner)} for row in found["invites"]]
    return found


# ---- Switch for_you_today: up to three real things that name this member, above everything else ---------------------
# Only real records: an unread reply, a request waiting for their answer, a meeting today, Week 1 they started. When
# there's nothing, Home says so and offers the next step; nothing is made up to fill the space.

FOR_YOU = 3
HOME_BLOCKS = ("for-you", "next-step", "waiting", "rota", "about", "activity", "projects", "progress", "learning", "meeting", "people",
               "brainbreak", "quiet")


def for_you(workspace, action=None, now=None):
    from config.behaviour.features import for_web
    if not for_web("for_you_today"):
        return None
    now = now or timezone.now()
    before = last_visit(workspace, now)
    if before is None:
        return None     # a first visit has its own first step
    def page(url):
        return url.split("#")[0].split("?")[0]

    shown = {page(action["url"])} if action and action.get("url") else set()
    rows = []

    def add(icon, text, label, url, quote=""):
        if page(url) not in shown and len(rows) < FOR_YOU:
            shown.add(page(url))
            rows.append({"icon": icon, "text": text, "quote": quote, "label": label, "url": url})

    for notice in (workspace.operations_notices.filter(read=None, event_key__startswith="community:comment:",
                                                       created__gte=now - timedelta(days=14)).order_by("-created")[:FOR_YOU]):
        comment = Comment.objects.filter(pk=_key_pk(notice.event_key, "community:comment:")).select_related("author__identity__user").first()
        if comment:
            where = "your post" if "your post" in notice.title else "a post you replied to"
            add("message-circle", f"{person_name(comment.author)} replied to {where}", "Read it",
                reverse("notice-open", args=[notice.pk]), first_line(comment.body, 80))
    for row in (JoinRequest.objects.filter(project__lead=workspace, decided=None, invited_by=None)
                .select_related("member__identity__user", "project").order_by("created")[:FOR_YOU]):
        add("user-round-plus", f"{person_name(row.member)} asked to join {row.project.title}", "Answer",
            reverse("open-projects") + "#requests", first_line(row.message, 80))
    for row in (FeedbackRequest.objects.filter(recipient=workspace, state=FeedbackRequest.State.REQUESTED)
                .select_related("draft__author__identity__user").order_by("created")[:FOR_YOU]):
        add("message-square", f"{person_name(row.draft.author)} asked for your feedback", "Answer",
            reverse("feedback-reply", args=[row.pk]), first_line(row.question, 80))
    from config.learning.models import Mentorship
    for row in Mentorship.objects.filter(mentor=workspace, status=Mentorship.Status.PROPOSED).select_related("learner__identity__user")[:FOR_YOU]:
        add("handshake", f"{person_name(row.learner)} would like you as their mentor", "Answer", reverse("learn-mentorship", args=[row.pk]))
    today = timezone.localdate(now)
    for row in coming_up(workspace, now, limit=2):
        start = timezone.localtime(row["meeting"].starts)
        if start.date() == today:
            add("calendar-days", f"{row['meeting'].title} is today at {clock(start)}", "See the details", row["url"])
    week = this_week(workspace)
    if week and not week["submitted"] and 0 < week["done"] < week["total"]:
        add("clipboard-list", f"{week_label(week['task']) or 'Your work'} is {week['done']} of {week['total']} done", "Finish it", week["url"])
    return {"rows": rows, "since": timezone.localtime(before)}


def my_rota(workspace):
    from config.engage.responders import my_rota as card
    return card(workspace)


def waiting_on(workspace):
    from config.engage.answers import waiting_on as rows
    return rows(workspace)


def brain_break(workspace):
    """Today's Brain Break for Home (switch brain_break), below the main action so urgent work stays first."""
    from config.brainbreak.engine import can_play
    if not can_play(workspace):
        return None
    from config.brainbreak.daily import card
    return card(workspace)


# ---- Switch home_one_step (quick fix 3 of the 1 January audit): Home leads with one step until part 1 is saved -------
# Members who came back and never wrote saw the next step among a puzzle, a question about themselves and Learn, each a
# full card with its own button. Until part 1 of Week 1 is saved, those three become short rows under the step. A person
# waiting for the member (a mentor request) keeps its full card. Website only; the phone app keeps its own Home.

def one_step(workspace):
    """Is Home in 'one step' mode: switch on, Week 1 open for writing and its part 1 not saved yet?"""
    from config.behaviour.features import for_web
    if not for_web("home_one_step"):
        return False
    tasks = m.Task.objects.filter(assignee=workspace, demo=workspace.identity.development_only, status__in=WRITABLE)
    week1 = next((task for task in tasks.order_by("due", "pk") if form_for(task) == "week1" and not task.report), None)
    if not week1:
        return False
    draft = Draft.objects.filter(task=week1, author=workspace).first()
    return not (draft and step_done(steps_of(draft)[0], draft.data or {}))


def quiet_rows(found):
    """Brain Break, About you and Learn as one-line rows, for one_step mode. Only what Home would show anyway."""
    rows = []
    bb = found.get("brainbreak")
    if bb:
        rows.append({"key": "brainbreak", "icon": "lightbulb", "title": "Brain Break",
                     "note": "Done for today" if bb["solved"] else f"Today: {bb['game'].title}", "url": bb["url"]})
    about = found.get("about")
    if about:
        rows.append({"key": "about", "icon": "user-round", "title": "About you",
                     "note": f"Question {about['number']} of {about['total']} · tap to answer", "about": about})
    learn = found.get("learning")
    waiting = learn and (learn.get("asks") or (learn.get("profile") and learn["profile"].status == "invited"))
    if learn and not waiting:
        plan, step = learn.get("plan"), learn.get("next")
        rows.append({"key": "learning", "icon": "book-open", "title": "Keep learning" if plan else "Learn with DigiNorth",
                     "note": step.title if plan and step else "Short, free steps, and a mentor if you want one",
                     "url": reverse("learn") if plan else reverse("learn-plan")})
    return rows


def home(workspace, progress_row=None, now=None):
    now = now or timezone.now()
    progress = progress_card(workspace)
    action = pick(workspace, progress_row, now)
    found = {"action": action, "for_you": for_you(workspace, action, now), "activity": activity(workspace, now), "progress": progress,
             "firsts": first_steps(workspace, progress), "learning": learning_card(workspace), "about": about_card(workspace),
             "meeting": meeting_card(workspace, now), "projects": projects_for(workspace, now), "people": collaborators(workspace),
             "waiting": waiting_on(workspace), "rota": my_rota(workspace), "brainbreak": brain_break(workspace),
             "quiet": [], "quiet_keys": ()}
    if one_step(workspace):
        found["quiet"] = quiet_rows(found)
        found["quiet_keys"] = tuple(row["key"] for row in found["quiet"])
    return found
