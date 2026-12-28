"""Project contributions are separate from the status of the whole team."""

import re

from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import Http404, QueryDict
from django.urls import reverse
from django.utils import timezone

from config.accounts.access import available_roles
from config.engage import projects, questions, community, models as e
from config.operations.models import ProjectMember
from config.behaviour.features import app_can
from . import project_pages
from .api import check
from .member import question_data, submit_answer
from .models import Studio, Contribution, Revision


def minutes(t):
    check(re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", t), "Enter a WAT time.", 422)
    return int(t[:2]) * 60 + int(t[3:])


def route(d):
    a, b = d["from"].strip(), d["to"].strip()
    check(
        a and b and max(len(a), len(b)) <= 100 and a.casefold() != b.casefold(),
        "Choose two different stops.",
        422,
    )
    times = [d[f"time{i}"] for i in range(4)]
    values = [minutes(t) for t in times]
    check(
        all(y - x >= 2 for x, y in zip(values, values[1:])) and values[-1] <= 1438,
        "Leave at least two minutes between departures. Finish by 23:58.",
        422,
    )
    return {"from": a, "to": b, "times": times}


def lookup(line, query):
    t = minutes(query)
    for departure in line["times"]:
        if minutes(departure) >= t:
            return {
                "query": query,
                "departure": departure,
                "wait": minutes(departure) - t,
            }
    return {"query": query, "tomorrow": line["times"][0]}


def scenario(line, kind):
    check(kind in ["between", "after"], "Choose a check.", 422)
    value = minutes(line["times"][0 if kind == "between" else -1]) + 1
    return lookup(line, f"{value // 60:02d}:{value % 60:02d}")


def roster(work):
    return ProjectMember.objects.filter(
        project=work.studio.project, participant=work.member, ended=None
    ).first()


def allowed(work):
    return (
        work.revoked is None
        and roster(work)
        and available_roles().filter(pk=work.member_id).exists()
    )


def catalogue(request, ws, pk, op, write):
    rows = projects.scoped_projects(ws)
    if not write and pk:
        # The website's project page (app capability team_space).
        return project_pages.page(ws, pk)
    if not write:
        from config.engage.dashboard_links import project_extras

        live, updates, following = project_extras(ws)
        rows = rows.filter(
            Q(pk__in=live)
            | Q(questions__answers__member=ws)
            | Q(opening__closed=None, opening__isnull=False)
            | Q(lead=ws)
            | Q(roster__participant=ws, roster__ended=None)
            | Q(studio__reviewer=ws)
            | Q(opening__backup=ws)
            | Q(join_requests__member=ws)
        ).distinct()
        items = []
        for x in rows.select_related(
            "opening", "studio", "lead__identity__user"
        ).order_by("title")[:80]:
            opening = getattr(x, "opening", None)
            joined = x.roster.filter(participant=ws, ended=None).exists()
            ask = x.join_requests.filter(member=ws).first()
            decision = bool(projects.can_decide(ws, x))
            q = live.get(x.pk)
            contact, _ = projects.contact_for(opening, x)
            items.append(
                {
                    "contact": projects.name_of(contact),
                    "question": question_data(ws, q) if q else None,
                    "update": updates[x.pk].summary if x.pk in updates else "",
                    "id": x.pk,
                    "title": x.title,
                    "objectives": x.objectives,
                    "lead": projects.name_of(x.lead),
                    "needs": opening.looking_for if opening else "",
                    "first": opening.first_task if opening else "",
                    "open": bool(opening and not opening.closed and x.lead_id != ws.pk),
                    "joined": joined,
                    "studio": joined and hasattr(x, "studio"),
                    "kind": x.studio.kind if hasattr(x, "studio") else "",
                    "request": (
                        "pending"
                        if ask.accepted is None
                        else "accepted"
                        if ask.accepted
                        else "declined"
                    )
                    if ask
                    else "",
                    "following": x.pk in following,
                    "requests": [
                        {
                            "id": a.pk,
                            "name": projects.name_of(a.member),
                            "message": a.message,
                        }
                        for a in x.join_requests.filter(decided=None).exclude(member=ws)
                    ]
                    if decision
                    else [],
                }
            )
        reply = {"items": items}
        if app_can("project_start"):
            # The website's catalogue: tabs, tiles, the projects this member leads, Start a project.
            reply.update(project_pages.catalogue(request, ws))
        return reply
    d = request.POST
    if op == "team":
        return project_pages.team(request, ws, pk)
    if op in ("save", "dismiss"):
        return project_pages.choose(ws, pk, "dismiss" if op == "dismiss" else "save" if d.get("on") == "yes" else "unsave")
    x = rows.select_for_update().get(pk=pk)
    if op == "answer":
        item = x.questions.select_for_update().get(pk=d["question"])
        if not questions.visible(ws, item):
            raise Http404
        submit_answer(request, ws, item)
        return {"id": pk}
    if op == "follow":
        questions.follow(ws, x, d["on"] == "yes")
        return {"id": pk}
    check(
        op in ("ask", "withdraw", "accept", "decline"), "Choose a project action.", 422
    )
    params = QueryDict(mutable=True)
    params.update({"op": op, "project": str(pk), "message": d.get("message", "")})
    if op in ("accept", "decline"):
        if not projects.can_decide(ws, x):
            raise PermissionDenied
        row = (
            x.join_requests.select_for_update()
            .exclude(member=ws)
            .get(pk=d["request"], decided=None)
        )
        check(available_roles().filter(pk=row.member_id).exists())
        opening = getattr(x, "opening", None)
        if op == "accept" and opening and opening.capacity:
            check(
                x.roster.filter(ended=None).count() + 1 < opening.capacity,
                "The team is full.",
            )
        params["request"] = str(row.pk)
    if op == "ask":
        old = x.join_requests.filter(member=ws, accepted=False).first()
        if old:
            from config.operations.services import audit

            audit(ws, "project-reapply", pk, {"previous": old.pk}, {})
            old.delete()
    request.POST = params
    projects.act(request, ws)
    words = project_pages.said(request)
    if op == "ask":
        # The website says why a request couldn't be sent (already on the team, the team is full, already asked).
        check(
            x.join_requests.filter(member=ws, decided=None).exists(),
            words or "This team is unavailable.",
        )
    return {"id": pk, "message": words}


def notify(who, revision, text, event):
    community.tell(
        who,
        f"studio:{event}:{revision.pk}",
        text,
        revision.work.studio.project.title,
        reverse("operations:detail", args=["project", revision.work.studio.project_id]),
        target=revision.pk,
    )


def history(work):
    return [
        {
            "id": v.pk,
            "number": v.number,
            "submitted": v.submitted,
            "snapshot": v.snapshot,
            "decision": v.decision,
            "feedback": v.feedback,
            "reviewed": v.reviewed,
            "reviewer": projects.name_of(v.reviewer) if v.reviewer else "",
        }
        for v in work.revisions.order_by("number")
    ]


def dispatch(request, ws, resource, write):
    area, _, tail = resource.partition("/")
    raw, _, op = tail.partition("/")
    if area == "projects" and raw == "start" and write and not op:
        return project_pages.start(request, ws)
    pk = int(raw or 0)
    d = request.POST
    if area == "projects":
        return catalogue(request, ws, pk, op, write)
    pool = Studio.objects.filter(project__in=projects.scoped_projects(ws))
    if area == "reviews":
        queue = Revision.objects.filter(
            work__studio__in=pool, work__studio__reviewer=ws
        ).exclude(work__member=ws)
        if not write:
            return {
                "items": [
                    {
                        "id": v.pk,
                        "title": v.work.studio.project.title,
                        "member": projects.name_of(v.work.member),
                        "history": history(v.work),
                    }
                    for v in queue.filter(decision="").select_related("work")[:40]
                    if allowed(v.work)
                ]
            }
        revision = queue.select_for_update().get(pk=pk)
        work = Contribution.objects.select_for_update().get(pk=revision.work_id)
        check(
            allowed(work)
            and not revision.decision
            and work.revisions.latest("number").pk == pk
        )
        check(
            op in ("approve", "changes") and 0 < len(d["feedback"].strip()) <= 2000,
            "Give feedback.",
            422,
        )
        revision.decision, revision.feedback = op, d["feedback"].strip()
        revision.reviewer, revision.reviewed = ws, timezone.now()
        revision.save(update_fields=["decision", "feedback", "reviewer", "reviewed"])
        work.version += 1
        work.save(update_fields=["version"])
        notify(
            work.member,
            revision,
            "Project approved" if op == "approve" else "Changes requested",
            "review",
        )
        return {"id": pk}
    if area == "showcase" and not write:
        work = Contribution.objects.get(
            pk=pk,
            studio__in=pool,
            completed__isnull=False,
            published_post__isnull=False,
            published_post__hidden=None,
        )
        if not allowed(work):
            raise Http404
        v = work.revisions.get(decision="approve")
        return {
            "title": work.studio.project.title,
            "product": v.snapshot["product"],
            "summary": v.snapshot["summary"],
        }
    if area != "studio":
        raise Http404
    studio = pool.select_for_update().get(project_id=pk)
    participant = studio.project.roster.filter(participant=ws, ended=None).first()
    if not participant:
        raise PermissionDenied
    work = (
        Contribution.objects.select_for_update()
        .filter(studio=studio, member=ws)
        .first()
    )
    if work and work.revoked:
        raise PermissionDenied
    last = work.revisions.order_by("-number").first() if work else None
    if not write:
        return {
            "id": pk,
            "title": studio.project.title,
            "brief": studio.brief,
            "kind": studio.kind,
            "version": work.version if work else 0,
            "draft": work.draft if work else {},
            "history": history(work) if work else [],
            "completed": work.completed if work else None,
            "published": bool(
                work and work.published_post_id and not work.published_post.hidden
            ),
            "reflection": work.reflection if work else "",
        }
    if not work:
        work = Contribution.objects.create(studio=studio, member=ws)
    check(work.version == int(d["version"]))
    draft = work.draft
    if op in ("finish", "visibility"):
        check(last and last.decision == "approve")
        if op == "finish":
            check(
                not work.completed and 0 < len(d["reflection"].strip()) <= 2000,
                "Add your reflection.",
                422,
            )
            work.reflection, work.completed = d["reflection"].strip(), timezone.now()
            e.PortfolioEntry.objects.get_or_create(
                member=ws,
                source="project",
                source_id=participant.pk,
                defaults={
                    "title": studio.project.title,
                    "summary": last.snapshot["summary"][:1000],
                    "verified": "reviewer",
                    "verified_by": last.reviewer,
                    "visibility": "private",
                },
            )
        else:
            check(work.completed)
            post = work.published_post
            if d["publish"] == "yes":
                if not post:
                    work.published_post = e.Post.objects.create(
                        author=ws,
                        kind="showcase",
                        body=f"{studio.project.title}\n{last.snapshot['summary']}",
                    )
                else:
                    check(not post.hidden_by_id, "The team has hidden this post.", 403)
                    post.hidden = None
                    post.save(update_fields=["hidden"])
            elif post:
                post.hidden = timezone.now()
                post.save(update_fields=["hidden"])
    else:
        check(not last or last.decision == "changes")
        if op == "research":
            fields = {k: d[k].strip() for k in ("need", "finding", "criterion")}
            check(
                all(0 < len(x) <= 1000 for x in fields.values()),
                "Complete the research fields.",
                422,
            )
            draft["research"] = fields
        elif op == "build":
            if studio.kind == "shuttle":
                product = route(d)
            else:
                check(0 < len(d["report"].strip()) <= 5000, "Add a report.", 422)
                product = {"report": d["report"].strip()}
            if draft.get("product") != product:
                draft.update(product=product, checks={})
        elif op == "test":
            check(studio.kind == "shuttle" and draft.get("product"))
            draft["checks"][d["check"]] = scenario(draft["product"], d["check"])
        elif op == "submit":
            check(
                studio.reviewer_id != ws.pk
                and available_roles()
                .filter(pk=studio.reviewer_id, scope=ws.scope)
                .exists(),
                "An independent reviewer is required.",
            )
            check(
                draft.get("research")
                and draft.get("product")
                and d.get("confirm") == "yes"
                and 0 < len(d["summary"].strip()) <= 1000,
                "Review your research, work and contribution.",
                422,
            )
            if studio.kind == "shuttle":
                check(
                    draft.get("checks")
                    == {k: scenario(draft["product"], k) for k in ("between", "after")},
                    "Run both checks on the current route.",
                )
            revision = Revision.objects.create(
                work=work,
                number=last.number + 1 if last else 1,
                snapshot={
                    **draft,
                    "summary": d["summary"].strip(),
                    "contributor": ws.pk,
                },
            )
            notify(studio.reviewer, revision, "Project ready for review", "submit")
        else:
            raise Http404
    work.version += 1
    work.save()
    return {"id": work.pk}
