import base64
import uuid
from datetime import datetime, timedelta
from io import BytesIO
from zoneinfo import ZoneInfo

from django.core.exceptions import PermissionDenied
from django.db.models import BooleanField, Case, Q, Value, When
from django.core.serializers.json import DjangoJSONEncoder
from django.utils.crypto import salted_hmac
from django.http import Http404
from django.utils import timezone

from . import feed
from .safety import apart
from config.behaviour.features import app_can, feature
from config.behaviour.record import once
from config.dashboard.member_home import pick
from config.engage import community, drafts, first_step, points, questions, models as e
from config.learning import services as s, models as l
from config.operations import models as m, policies as p, services as ops
from config.people import onboarding, views
from config.people.models import Requirement, RequirementCompletion
from config.people.onboarding_views import record
from .api import check, Problem, schema
from .portraits import counterpart_photos, thumbnail
from config.people import actions, forms, models as people
from config.accounts.models import EmailIdentity


def starters(draft):
    """{box: its rows of starter taps} for a Week 1 draft when the switch is on; {} otherwise."""
    if not drafts.starters_on(draft):
        return {}
    rows = {}
    for step in drafts.steps_of(draft):
        for key, *_rest in step["fields"]:
            groups = drafts.starter_groups(key, draft.data or {})
            if groups:
                rows[key] = groups
    return rows


EXAMPLES_LEAD = ("Tap an area, then pick the closest example or write one sentence. That's enough for now: you can add "
                 "more later.")


def examples(draft):
    """Week 1 examples (switch first_pick) for a build that can show them (X-DN-Supports first_pick): one group of
    example problems per area, the app shows the tapped area's. [] otherwise, so older builds see what they always did."""
    if not drafts.examples_on(draft):
        return []
    return [{"area": group["area"], "taps": [tap["text"] for tap in group["taps"]]}
            for group in drafts.example_groups(draft.data or {})]


def parts_with_examples(draft, shown):
    """The parts, with the website's lead on the part that has the area taps when the examples are shown."""
    parts = drafts.steps_of(draft)
    if not shown:
        return parts
    return [{**part, "lead": EXAMPLES_LEAD} if part.get("chips") and part.get("lead") else part for part in parts]


def work(request, ws, pk, op, write):
    d = request.POST
    task = drafts.my_task(ws, pk)
    task = p.locked_records(ws, "task").get(pk=task.pk)
    if op == "first":
        offered = first_step.can_offer(ws)
        check(offered and offered.pk == pk, "Your Week 1 draft changed. Open My work to review it.")
        who, why = (" ".join(d.get(k, "").split()) for k in ("who", "why"))
        check(0 < len(who) <= first_step.LONGEST and 0 < len(why) <= first_step.LONGEST,
              "Write both answers in 800 characters or fewer each.", 422)
        audience = d.get("audience")
        check(audience in e.FirstStep.Audience.values, "Choose who can see it.", 422)
        first_step.save_first(ws, task, who, why, audience)
        return {"id": pk}
    draft = drafts.open_draft(ws, task)
    step = e.FirstStep.objects.filter(workspace=ws, task=task).first()
    if not write:
        feedback = drafts.latest_feedback(task)
        from config.dashboard.member_pages import WEEK1_LIGHT_SUMMARY, week1_why
        started = any(str(value).strip() for value in (draft.data or {}).values() if not isinstance(value, bool))
        shown_examples = examples(draft)
        if op == "feedback":
            return {
                "recipients": [
                    [r.pk, drafts.name_of(r)]
                    for r in drafts.peers(task, ws) + drafts.facilitators(task, ws)
                ],
                "requests": list(
                    draft.feedback_requests.exclude(state="withdrawn").values(
                        "id", "question", "reply"
                    )
                ),
                "version": draft.version,
            }
        return {
            "id": pk,
            "title": task.title,
            "instructions": task.instructions,
            "due": task.due,
            "reviewer": drafts.name_of(task.reviewer),
            "status": task.status,
            "writable": task.status in drafts.WRITABLE,
            "feedback": feedback.feedback if feedback else "",
            # Who wrote it: an approval can carry a suggestion too, so the app names whose note it is.
            "feedbackBy": (feedback.reviewer.identity.user.first_name or "") if feedback else "",
            "version": draft.version,
            "data": draft.data,
            "parts": parts_with_examples(draft, bool(shown_examples)),
            # Week 1 help, as on the website: taps that start a sentence in a box, for the member to finish. "who" has a
            # row per area; the app shows the row for the area tapped. Builds that don't know them ignore them.
            "starters": starters(draft),
            # Week 1 examples (switch first_pick), only for builds that can show them: whole example problems for "who",
            # one group per area. A tap puts the sentence in the box; it counts as written, a starter never does.
            "examples": shown_examples,
            # What Week 1 asks and why start it now, as the website's My work card says. Empty for other work.
            "summary": WEEK1_LIGHT_SUMMARY if draft.form == "week1" and drafts.light_week1() else "",
            "why": week1_why(task, started),
            "progress": drafts.progress(draft),
            "preview": drafts.as_submission(draft),
            "canShare": bool(step and step.audience == "private" and not step.post_id),
            "post": step.post_id if step else None,
        }
    check(task.status in drafts.WRITABLE)
    check(
        draft.version == int(d["version"]),
        "The website or another phone has a newer draft.",
    )
    if op == "save":
        data = drafts.clean(draft, d)
        first = first_step.can_offer(ws)
        if (
            first
            and first.pk == pk
            and data.get("who", "").strip()
            and data.get("why", "").strip()
        ):
            e.FirstStep.objects.create(workspace=ws, task=task, audience="private")
            once(
                "first_step",
                ws,
                "task",
                pk,
                key=f"first_step:{ws.pk}",
                detail="private",
            )
        saved, current = drafts.save(draft, data, draft.version)
        check(saved)
        return {"id": pk, "version": current.version}
    if op == "share":
        check(
            step
            and not step.post_id
            and step.audience == "private"
            and d.get("confirm") == "yes"
        )
        locked = e.Draft.objects.select_for_update().get(pk=draft.pk)
        check(locked.version == draft.version)
        words = [locked.data.get(k, "").strip() for k in ("who", "why")]
        check(all(words), "Complete both answers.", 422)
        post = first_step.share(ws, step, *words)
        check(post, "Please wait before sharing again.", 429)
        once(
            "first_step_shared_later",
            ws,
            "post",
            post.pk,
            key=f"first_step_shared_later:{ws.pk}",
        )
        return {"id": post.pk}
    if op == "feedback":
        extract, question = d["extract"].strip(), d["question"].strip()
        check(
            0 < len(extract) <= 1500 and 0 < len(question) <= 300,
            "Check your extract and question.",
            422,
        )
        choices = drafts.peers(task, ws) + drafts.facilitators(task, ws)
        recipient = next((r for r in choices if r.pk == int(d["recipient"])), None)
        if not recipient:
            raise PermissionDenied
        check(
            not draft.feedback_requests.filter(
                state="requested", recipient=recipient, question=question
            ).exists()
        )
        item = e.FeedbackRequest.objects.create(
            draft=draft,
            extract=extract,
            question=question,
            recipient=recipient,
            history=[{"to": recipient.pk, "at": timezone.now().isoformat()}],
        )
        drafts.notify_request(item, task, ws)
        return {"id": item.pk}
    if op == "submit":
        locked = e.Draft.objects.select_for_update().get(pk=draft.pk)
        check(locked.version == draft.version and d.get("confirm") == "yes")
        done, total = drafts.progress(locked)
        check(done == total, "Finish every section before handing in.", 422)
        values = {**drafts.as_submission(locked), "evidence": []}
        ops.transact(
            ws,
            uuid.UUID(request.headers["Idempotency-Key"]),
            "task_submit",
            lambda actor: ops.submit(actor, pk, values),
        )
        locked.handed_in = task.submissions.order_by("-version").first().version
        locked.save(update_fields=["handed_in"])
        return {"id": pk}
    raise Http404


def learning(ws, d, op, write):
    if not feature("learning"):
        raise PermissionDenied
    state = s.state(ws)
    plan, match = state["plan"], state["mentorship"]
    if not write:
        return {
            "tracks": list(s.tracks().values("id", "name")),
            "levels": l.Level.choices,
            "plan": {
                "track": plan.track_id,
                "name": plan.track.name,
                "level": plan.level,
                "goal": plan.goal,
                "hours": plan.hours,
            }
            if plan
            else None,
            "waiting": state["waiting"].pk if state["waiting"] else None,
            "profile": state["profile"].status if state["profile"] else "",
            "match": match.pk if match else None,
            "finished": state["finished"],
            "steps": [
                {
                    "id": x.pk,
                    "title": x.title,
                    "why": x.why,
                    "practice": x.practice,
                    "resource": x.resource,
                    "url": x.url,
                    "done": bool(x.mine),
                }
                for x in state["steps"]
            ],
        }
    if op == "plan":
        check(
            d["level"] in l.Level.values and 0 < int(d["hours"]) <= 168,
            "Check your weekly hours and level.",
            422,
        )
        s.save_plan(
            ws,
            s.tracks().get(pk=d["track"]),
            d["level"],
            d.get("goal"),
            int(d["hours"]),
        )
    elif op == "complete":
        step = next((x for x in state["steps"] if x.pk == int(d["step"])), None)
        check(step, "This step is unavailable.", 404)
        share = d.get("share") == "yes"
        check(not share or (match and str(match.pk) == d.get("match")))
        s.finish_step(
            ws, step, note=d.get("note", ""), knew=d.get("knew") == "yes", share=share
        )
    elif op == "ask":
        s.ask_for_mentor(
            ws,
            goal=d["goal"],
            track=plan.track if plan else None,
            topic=d.get("topic"),
            when=d["when"],
        )
    elif op == "withdraw":
        s.withdraw(
            ws,
            l.MentorshipRequest.objects.select_for_update().get(
                learner=ws, pk=d["request"]
            ),
        )
    elif op == "pause":
        s.pause(ws, d["paused"] == "yes")
    elif op == "invite":
        l.MentorProfile.objects.select_for_update().get(member=ws, status="invited")
        s.answer_invite(
            ws,
            d["accept"] == "yes",
            other_topics=d.get("topics"),
            about=d.get("about"),
            capacity=d.get("capacity"),
            availability=d.get("availability"),
        )
    else:
        raise Http404
    return {}


def mentoring(ws, d, pk, op, write, revision=None):
    if not feature("learning"):
        raise PermissionDenied
    rows = l.Mentorship.objects.filter(
        Q(mentor=ws, status__in=["proposed", "active"]) | Q(learner=ws, status="active")
    )
    if not write and not pk:
        matches = list(rows.select_related(
            "request", "mentor__identity__user", "learner__identity__user",
        ))
        people = [s.other(match, ws) for match in matches]
        # Bound portrait work without changing which relationships are listed.
        pictures = counterpart_photos(ws, people[:20])
        photos = {identity: thumbnail(raw) for identity, raw in pictures.items()}
        return {
            "items": [
                {
                    "id": x.pk,
                    "name": s.name_of(person),
                    "photo": photos.get(person.identity_id),
                    "mentor": x.mentor_id == ws.pk,
                    "goal": x.request.goal,
                    "status": x.status,
                    "meeting": x.next_meeting,
                }
                for x, person in zip(matches, people)
            ]
        }
    x = (rows.select_for_update() if write else rows.select_related("request")).get(pk=pk)
    if not write and op == "pulse":
        return {"mark": s.pulse(x)}
    if not write:
        import hashlib

        # Taken before the entries, so a message landing now causes one more read, never a missed one.
        mark = s.pulse(x)
        s.seen(ws, x)
        person = s.other(x, ws)
        picture = counterpart_photos(ws, [person]).get(person.identity_id)
        picture_stamp = hashlib.sha256(picture).hexdigest() if picture else None
        result = {
            "id": x.pk,
            "mentor": x.mentor_id == ws.pk,
            "name": s.name_of(person),
            "goal": x.request.goal,
            "status": x.status,
            "meeting": x.next_meeting,
            "where": x.next_where,
            "entries": [
                {
                    "id": a.pk,
                    "mine": a.author_id == ws.pk,
                    "kind": a.kind,
                    "body": a.body,
                    "created": a.created,
                }
                for a in reversed(list(x.entries.order_by("-pk")[:80]))
            ],
        }
        # Check access before comparing the caller's last view. Bind the revision to
        # the workspace and full projection, including edits, removals and meetings.
        stamp = salted_hmac(
            "mobile.mentorship",
            DjangoJSONEncoder(sort_keys=True).encode([ws.pk, result, picture_stamp]),
            algorithm="sha256",
        ).hexdigest()
        if revision == stamp:
            return {"unchanged": True, "revision": stamp, "mark": mark}
        return {**result, "photo": thumbnail(picture), "revision": stamp, "mark": mark}
    if op == "answer":
        check(d["decision"] in ("accept", "decline"), "Choose a decision.", 422)
        s.answer_match(ws, x, d["decision"] == "accept", d.get("reason"))
    elif op == "entry":
        check(
            d["kind"] in ("note", "question", "plan", "checkin"),
            "Choose an entry type.",
            422,
        )
        return {"id": s.add_entry(ws, x, d["kind"], d["body"]).pk}
    elif op == "meeting":
        when = datetime.strptime(d["when"], "%Y-%m-%dT%H:%M").replace(
            tzinfo=ZoneInfo("Africa/Lagos")
        )
        check(when > timezone.now(), "Choose a future time.", 422)
        s.set_meeting(ws, x, when, d.get("where"))
    elif op == "end" and x.status == "active":
        s.end(ws, x, d.get("reason"))
    else:
        raise Http404
    return {}


# Bound feed transfers and decoded bitmap memory independently of the original.
FEED_JPEG_BYTES = 64 * 1024


def feed_thumbnail(raw):
    from PIL import Image

    try:
        with Image.open(BytesIO(raw), formats=("JPEG",)) as source:
            if source.width * source.height > 1600 * 1600:
                raise ValueError("Picture exceeds stored dimensions")
            picture = source.convert("RGB")
            for edge, quality in ((480, 75), (400, 65), (320, 55)):
                picture.thumbnail((edge, edge))
                output = BytesIO()
                picture.save(output, format="JPEG", quality=quality)
                if output.tell() <= FEED_JPEG_BYTES:
                    return output.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        pass
    raise Http404


def posts(request, ws, pk, op, write):
    d = request.POST
    if write and pk and op == "delete":
        return feed.delete(ws, pk)
    if not write and not op and app_can("feed_filters"):
        # The website's Community: filters, pinned posts first, starters and its words (mobile/feed.py).
        return feed.thread(ws, pk) if pk else feed.feed(request, ws)
    rows = points.posts_for(ws).select_related("author__identity__user").defer("image")
    if not write and not op:
        rows = rows.annotate(has_image=Case(
            When(image__isnull=False, then=Value(True)),
            default=Value(False),
            output_field=BooleanField(),
        ))
    if not write:
        if op == "picture":
            image = rows.filter(pk=pk).values_list("image", flat=True).first()
            if not image or len(image) > community.IMAGE_LIMIT:
                raise Http404
            size = request.GET.get("size")
            check(size in (None, "thumb"), "Choose a supported picture size.", 400)
            if size == "thumb":
                image = feed_thumbnail(image)
            return {"jpeg": base64.b64encode(image).decode("ascii")}
        before = request.GET.get("before")
        if before:
            rows = rows.filter(pk__lt=int(before))
        if pk:
            rows = [rows.get(pk=pk)]
        else:
            rows = rows.order_by("-pk")[:15]
        return {
            "items": [
                {
                    "id": x.pk,
                    "author": points.name_of(x.author),
                    "body": x.body,
                    "has_image": x.has_image,
                    "created": x.created,
                    "mine": x.author_id == ws.pk,
                    "kind": x.kind,
                    "cheers": x.cheers.count(),
                    "cheered": x.cheers.filter(member=ws).exists(),
                    "count": apart(x.comments.filter(hidden=None), ws).count(),
                    "comments": [
                        {
                            "author": points.name_of(c.author),
                            "body": c.body,
                            "id": c.pk,
                            "mine": c.author_id == ws.pk,
                        }
                        for c in apart(x.comments.filter(hidden=None), ws).select_related(
                            "author__identity__user"
                        )[:100]
                    ]
                    if pk
                    else [],
                    "showcase": x.contribution_id
                    if hasattr(x, "contribution_id")
                    else getattr(getattr(x, "contribution", None), "pk", None),
                }
                for x in rows
            ]
        }
    if not pk:
        if app_can("feed_filters"):
            return feed.create(request, ws, d)
        check(d.get("kind") in ("question", "update"), "Choose a post type.", 422)
        post = community.create_post(request, ws)
        check(post, "Check your post or wait before posting again.", 422)
        return {"id": post.pk}
    post = rows.get(pk=pk)
    if op == "reply":
        body = d["body"].strip()
        check(0 < len(body) <= 1500, "Write a reply up to 1,500 characters.", 422)
        check(
            e.Comment.objects.filter(
                author=ws, created__gte=timezone.now() - timedelta(hours=1)
            ).count()
            < community.COMMENTS_PER_HOUR,
            "Please wait before replying again.",
            429,
        )
        starts = community.reply_starters()
        check(
            not starts or body not in {row["text"].strip() for row in starts},
            "Finish the sentence in your own words, then post it.",
            422,
        )
        first = bool(starts) and post.author_id != ws.pk and not post.comments.exclude(author_id=post.author_id).exists()
        comment = community.add_reply(post, ws, body)
        return {
            "id": comment.pk,
            "message": f"Thanks. {points.name_of(post.author)} will get a notice that you replied." if first else "Reply posted.",
        }
    if op == "cheer":
        # As on the website: the author is told once that someone cheered, never about their own cheer.
        community.cheer(post, ws, d.get("on") == "yes")
        return {}
    done = feed.act(ws, post, op, d)
    if done is not None:
        return done
    raise Http404


def question_data(ws, q):
    answer = q.answers.filter(member=ws).first()
    return {
        "id": q.pk,
        "prompt": q.prompt,
        "detail": q.detail,
        "choices": q.options(),
        "text": q.allow_text or not q.options(),
        "choice": answer.choice if answer else "",
        "response": answer.text if answer else "",
    }


def submit_answer(request, ws, item):
    d = request.POST
    check(item.is_live() and questions.is_on("rhythm"), "This question has closed.")
    options = item.options()
    check(
        d.get("choice") in options if options else bool(d.get("text", "").strip()),
        "Choose or write an answer.",
        422,
    )
    check(
        len(d.get("text", "")) <= 1000,
        "Keep your answer under 1,000 characters.",
        422,
    )
    questions.answer(request, ws, item, item.answers.filter(member=ws).first())


# ---- What a member saves from the website's Home, for app builds that draw it (capability home_blocks) ---------------

def start_about(request, ws, d):
    """One About you answer, or Skip."""
    from config.dashboard.member_pages import answer_about
    check(feature("about_you"), "This question isn't asked any more.", 404)
    problem = answer_about(ws, d.get("key", ""), d.get("op") == "skip", d.getlist("choice"))
    check(not problem, problem or "", 422)
    return {}


def start_first(request, ws, d):
    """The one-sentence first step (switch first_win): saved only for the member, or put aside with Not now, or kept
    private after the offer to share it. The same rules as the website's card (engage.first_step)."""
    what = d.get("do", "")
    check(what == "share" or first_step.first_win(), "This step has changed. Refresh Home.", 404)
    if what == "skip":
        number = len(first_step.skips(ws)) + 1
        if number <= first_step.SKIPS:
            once("first_skip", ws, key=f"first_skip:{ws.pk}:{number}", detail=str(number))
        return {}
    if what == "keep":
        once("first_keep", ws, key=f"first_keep:{ws.pk}")
        return {}
    if what == "share":
        post, problem = first_step.share_now(ws)
        check(post, problem or "", 409 if problem and problem.startswith("There's nothing") else 422)
        return {"id": post.pk}
    check(not e.FirstStep.objects.filter(workspace=ws).exists(), "Your first step is already saved.", 409)
    task = first_step.can_offer(ws)
    check(task, "Part 1 of your Week 1 draft already has your words, so nothing was changed.", 409)
    who = " ".join(d.get("who", "").split())[:first_step.LONGEST]
    check(who and who not in first_step.BARE, "Finish the sentence in your own words, then save it.", 422)
    area = d.get("area", "") if d.get("area", "") in first_step.AREAS else ""
    first_step.save_first(ws, task, who, "", e.FirstStep.Audience.PRIVATE, area)
    return {"id": task.pk}


def start_hello(request, ws, d):
    """The member's hello from Home: their words as they left them, posted by them. With first_step, the private first
    step it was offered with is now shared, as that post."""
    wish = " ".join(d.get("wish", "").split())[:300].rstrip(" .")
    body = d.get("body", "").rstrip()
    check(body.strip(), "Write your hello first.", 422)
    if wish:
        body += f" One thing I'd like to learn or build here is {wish}."
    fields = request.POST.copy()
    fields.setlist("body", [body])
    fields.setlist("kind", ["update"])
    request.POST = fields
    post = community.create_post(request, ws)
    check(post, "Check your post or wait before posting again.", 422)
    once("post_starter", ws, "post", post.pk, key=f"post_starter:{post.pk}", detail="hello")
    if d.get("first_step") == "1":
        first_step.link_hello(ws, post)
    return {"id": post.pk}


def start_hello_skip(request, ws, d):
    once("hello_skipped", ws, key=f"hello_skip:{ws.pk}")
    return {}


START = {"about": start_about, "first": start_first, "hello": start_hello, "hello-skip": start_hello_skip}


def dispatch(request, ws, resource, write):
    d = request.POST
    route, _, rest = resource.partition("/")
    key, _, op = rest.partition("/")
    notices = m.Notice.objects.filter(workspace=ws)
    if route == "profile":
        identity = EmailIdentity.objects.select_for_update().get(pk=ws.identity_id)
        profile = views.profile_for(ws)
        form = forms.ProfileForm(
            d if write else None,
            instance=profile,
            initial={
                "first_name": identity.user.first_name,
                "last_name": identity.user.last_name,
            },
        )
        if not write:
            return {"fields": schema(form)}
        if not form.is_valid():
            raise Problem(422, "Check your details.", fields=form.errors)
        profile, _ = people.Profile.objects.get_or_create(identity=identity)
        actions.save_profile(ws, identity, profile, form.cleaned_data)
        return {}
    if route == "learning":
        return learning(ws, d, key, write)
    if route == "home" and write and key in START:
        return START[key](request, ws, d)
    pk = int(key or 0)
    if route == "questions":
        rows = e.Question.objects
        item = (rows.select_for_update() if write else rows).get(pk=pk)
        if item.project_id and (item.project.scope != ws.scope or item.project.demo != ws.identity.development_only):
            raise Http404
        if not questions.visible(ws, item):
            raise Http404
        if write:
            submit_answer(request, ws, item)
            return {"id": pk}
        return {
            **question_data(ws, item),
            "audience": questions.audience(item),
            "open": item.is_live() and questions.is_on("rhythm"),
        }
    if route == "feedback":
        rows = e.FeedbackRequest.objects.filter(recipient=ws, state="requested")
        if not write:
            return {"items": list(rows.values("id", "extract", "question")[:40])}
        item = rows.select_for_update().get(pk=pk)
        check(
            d.get("op", "reply") == "reply" and 0 < len(d["reply"].strip()) <= 1500,
            "Write a reply.",
            422,
        )
        drafts.reply(request, pk)
        item.refresh_from_db()
        check(item.state == "replied")
        return {"id": pk}
    if route == "work" and pk:
        return work(request, ws, pk, op, write)
    if route == "mentorships":
        return mentoring(ws, d, pk, op, write, request.GET.get("revision"))
    if route == "posts":
        return posts(request, ws, pk, op, write)
    if route == "home" or route == "onboarding":
        member = views.memberships(ws).get(identity=ws.identity)
        info = onboarding.onboarding(member, views.profile_for(ws), ws.scope, actor=ws)
        if not write:
            made = None
            if app_can("home_blocks"):
                from .home import blocks
                next_action, made = blocks(ws, info)
            else:
                next_action = pick(ws, info)
            if next_action and next_action["kind"] == "first-share":
                first = first_step.can_offer(ws)
                if first:
                    next_action["destination"] = f"draft:{first.pk}:0"
                    next_action["firstTask"] = first.pk
            reply = {
                "action": next_action,
                "steps": info["steps"],
                "unread": notices.filter(read=None).count(),
            }
            if made is not None:
                reply["blocks"] = made
            return reply
        step = next(
            (x for x in info["steps"] if x["id"] == pk and x["can_complete"]), None
        )
        check(
            step
            and step["source"]
            in (Requirement.Source.GUIDELINES, Requirement.Source.ORIENTATION)
            and int(d["version"]) == step["version"]
            and d.get("confirm") == "yes"
        )
        RequirementCompletion.objects.update_or_create(
            member=member,
            requirement_id=pk,
            defaults={
                "actor": ws,
                "version": step["version"],
                "completed_at": timezone.now(),
            },
        )
        record(
            ws,
            "onboarding_completed",
            member.pk,
            current={"requirement": pk, "version": step["version"]},
        )
        return {}
    if route == "work" and not write:
        tasks = list(
            p.records(ws, "task")
            .filter(assignee=ws)
            .exclude(status="draft")
            .order_by("due", "pk")
            .select_related("cohort__version__program")[:50]
        )
        from config.dashboard.member_pages import WEEK1_LIGHT_SUMMARY, week1_why
        # Reading Home must not start a new draft or change the next action.
        saved = {
            row.task_id: row
            for row in e.Draft.objects.filter(author=ws, task__in=tasks)
        }
        items = []
        for task in tasks:
            row = saved.get(task.pk) or e.Draft(form=drafts.form_for(task), data={})
            item = {"id": task.pk, "title": task.title, "status": task.status, "due": task.due}
            if task.status in drafts.WRITABLE and not task.report:
                item["progress"] = drafts.progress(row)
            # As the website's My work card says it: what Week 1 asks, and why start before the programme begins.
            if drafts.form_for(task) == "week1" and drafts.light_week1():
                item["summary"] = WEEK1_LIGHT_SUMMARY
            started = any(str(value).strip() for value in (row.data or {}).values() if not isinstance(value, bool))
            why = week1_why(task, started)
            if why:
                item["why"] = why
            items.append(item)
        return {"items": items}
    if route == "notices":
        if write:
            notice = notices.get(pk=pk)
            notices.filter(pk=pk, read=None).update(read=timezone.now())
            return {"id": notice.pk}
        items = []
        for notice in notices.order_by("-created")[:50]:
            destination = ""
            if notice.event_key.startswith("studio:"):
                from .models import Revision

                v = Revision.objects.filter(pk=notice.target).first()
                if v:
                    destination = (
                        "reviews"
                        if v.work.studio.reviewer_id == ws.pk
                        else f"studio:{v.work.studio.project_id}"
                    )
            elif "feedback:" in notice.event_key:
                destination = "feedback"
            elif notice.event_key.startswith("engage:brainbreak:"):
                # The daily Brain Break reminder: builds that draw Brain Break open today's puzzle; others open Home.
                from . import brainbreak

                destination = "brainbreak:today" if brainbreak.available(ws) else "home"
            elif notice.event_key.startswith("community:challenge:"):
                # A challenge's number is not a post's. Builds in the stores open a post with that number ("not found"),
                # so send them to Community, where challenges are, until the app has a challenge screen.
                destination = "community"
            items.append(
                {
                    "id": notice.pk,
                    "title": notice.title,
                    "link": notice.link,
                    "target": notice.target,
                    "kind": notice.kind,
                    "created": notice.created,
                    "read": notice.read,
                    "destination": destination,
                }
            )
        return {"items": items}
    if route == "ideas":
        if not write:
            return {
                "items": list(
                    m.Idea.objects.filter(created_by=ws, scope=ws.scope).values(
                        "id", "title", "problem", "solution", "status"
                    )
                )
            }
        item = m.Idea(
            scope=ws.scope,
            demo=ws.identity.development_only,
            created_by=ws,
            title=d["title"],
            problem=d["problem"],
            solution=d["solution"],
        )
        item.full_clean()
        item.save()
        return {"id": item.pk}
    if route == "events":
        rows = p.records(ws, "meeting").filter(
            status="scheduled", cancelled=False, starts__gt=timezone.now()
        )
        if not write:
            return {
                "items": [
                    {
                        "id": x.pk,
                        "title": x.title,
                        "starts": x.starts,
                        "ends": x.ends,
                        "location": x.location,
                        "about": x.description or x.purpose,
                        "online": x.online_url,
                        "flyer": x.flyer_url,
                        "flyer_small": x.flyer_small_url,
                        "registered": x.registrations.filter(
                            participant=ws, confirmed=True
                        ).exists(),
                    }
                    for x in rows.order_by("starts")[:30]
                ]
            }
        event = p.locked_records(ws, "meeting").get(pk=rows.get(pk=pk).pk)
        yes = d["attend"] == "yes"
        m.Registration.objects.update_or_create(
            meeting=event,
            participant=ws,
            defaults={
                "response": "accepted" if yes else "declined",
                "confirmed": yes,
                "responded": timezone.now(),
            },
        )
        return {"id": pk}
    raise Http404
