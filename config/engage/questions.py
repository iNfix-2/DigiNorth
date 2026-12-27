"""Starter questions: a small question from a project team that a member can answer in a minute or two, and the team's
reply showing what they did with the answers.

The loop the member-return brief asks for: a member answers -> the lead reviews the answers and records a change (or
"still investigating") -> the people whose answers were used are told, see the result and can give feedback -> the lead
sees that feedback. Answers are seen only by the team that asked. Nobody joins a team or a cohort by answering.
"""
from datetime import timedelta

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from config.accounts.models import Role
from config.dashboard.layout import workspace_context
from config.operations import models as m
from config.operations import policies as p

from .community import tell
from .drafts import WRITABLE, form_for, name_of
from .jobs import is_on
from .models import Answer, Change, ChangeReply, Draft, Follow, Question, Visit
from .projects import cover_name, scoped_projects

INACTIVE_AFTER = timedelta(days=14)


def context_for(request):
    context = workspace_context(request)
    if context is None:
        raise PermissionDenied
    return context


def active_recently(workspace, now=None, recent=None):
    """Signed in or visited in the last two weeks. A lead who hasn't been around has requests passed to the backup.

    recent, when given, is recent_visitors() for a list of people, so a page of projects asks the database once."""
    now = now or timezone.now()
    if not workspace or not workspace.active:
        return False
    login = workspace.identity.user.last_login
    if recent is not None:
        visit = workspace.pk in recent
    else:
        visit = Visit.objects.filter(workspace=workspace, started__gte=now - INACTIVE_AFTER).exists()
    return visit or bool(login and login >= now - INACTIVE_AFTER)


def recent_visitors(people, now=None):
    """The ids of these people who visited in the last two weeks, in one query."""
    now = now or timezone.now()
    ids = {person.pk for person in people if person is not None}
    if not ids:
        return set()
    return set(Visit.objects.filter(workspace_id__in=ids, started__gte=now - INACTIVE_AFTER).values_list("workspace_id", flat=True))


def responder(question):
    """Who replies to answers: the owner, or the backup if the owner hasn't been around."""
    if active_recently(question.owner) or not question.backup_id:
        return question.owner
    return question.backup


def can_run(workspace, question):
    if workspace.role == Role.MANAGEMENT and p.can_manage(workspace, "innovation"):
        return True
    if workspace.pk in (question.owner_id, question.backup_id):
        return True
    project = question.project
    return bool(project and workspace.pk in (project.lead_id, project.mentor_id))


def visible(workspace, question):
    """Members see open questions inside their dates (and for their cohort, in a pilot). The team always sees them."""
    if can_run(workspace, question):
        return True
    if question.project_id and (question.project.scope != workspace.scope or question.project.demo != workspace.identity.development_only):
        return False
    if question.cohort_id and not m.Task.objects.filter(assignee=workspace, cohort_id=question.cohort_id).exists():
        return False
    answered = question.answers.filter(member=workspace).exists()
    return answered or (question.is_live() and is_on("rhythm"))


def audience(question):
    return f"the {question.project.title} team" if question.project_id else "the DigiNorth team"


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def question(request, pk):
    context = context_for(request)
    workspace = context["workspace"]
    item = get_object_or_404(Question.objects.select_related("project", "owner__identity__user", "backup__identity__user"), pk=pk)
    if not visible(workspace, item):
        raise Http404
    mine = item.answers.filter(member=workspace).first()
    if request.method == "POST":
        op = request.POST.get("op", "answer")
        if op == "answer":
            return answer(request, workspace, item, mine)
        if op == "feedback":
            change = get_object_or_404(item.changes, pk=request.POST.get("change"))
            body = request.POST.get("body", "").strip()[:1000]
            if not body:
                messages.error(request, "Write a sentence first.")
            elif not (mine or can_run(workspace, item)):
                raise PermissionDenied
            elif not change.replies.filter(member=workspace, body=body).exists():
                reply = ChangeReply.objects.create(change=change, member=workspace, body=body)
                tell(change.author, f"engage:change-reply:{reply.pk}", f"{name_of(workspace)} replied to your update", body[:300],
                     reverse("question-review", args=[item.pk]) + f"#change-{change.pk}", target=item.pk)
                messages.success(request, f"Thanks. {name_of(change.author)} will see your feedback.")
            return redirect(reverse("question", args=[item.pk]) + f"#change-{change.pk}")
        if op == "follow" and item.project_id:
            follow(workspace, item.project, request.POST.get("on") == "1")
            return redirect("question", pk=item.pk)
        raise Http404
    changes = list(item.changes.prefetch_related("used").select_related("author__identity__user").order_by("-created"))
    for change in changes:
        change.mine = bool(mine and mine in change.used.all())
        change.my_reply = change.replies.filter(member=workspace).order_by("-created").first()
    week1 = (m.Task.objects.filter(assignee=workspace, status__in=WRITABLE).order_by("due").first()
             if workspace.role == Role.MEMBER else None)
    if week1 and form_for(week1) != "week1":
        week1 = None
    next_post = None
    if mine:
        from config.dashboard.member_home import unanswered_post
        next_post = unanswered_post(workspace)
    member_page = workspace.role == Role.MEMBER
    shown = [change for change in changes if mine and (change.mine or change.kind == Change.Kind.LOOKING)]
    return render(request, "member/pages/question.html" if member_page else "engage/question.html", {
        "shown": shown, "cover_name": cover_name(item.project) if item.project_id else "1.svg", "in_portfolio": bool(mine and workspace.portfolio.filter(source="answer", source_id=mine.pk).exists()),
        **context, "heading": item.project.title if item.project_id else "A question from DigiNorth", "active_nav": "Projects",
        "operations_page": True, "intro": "", "item": item, "mine": mine, "options": item.options(), "changes": changes,
        "audience": audience(item), "can_run": can_run(workspace, item), "open": item.is_live() and is_on("rhythm"),
        "week1": week1, "week1_draft": Draft.objects.filter(task=week1, author=workspace).first() if week1 else None,
        "following": bool(item.project_id and Follow.objects.filter(project=item.project, member=workspace).exists()),
        "next_post": next_post, "responder": responder(item),
    })


def answer(request, workspace, item, mine):
    if not (item.is_live() and is_on("rhythm")):
        messages.info(request, "This question has closed. Your earlier answer is kept.")
        return redirect("question", pk=item.pk)
    choice = request.POST.get("choice", "").strip()
    text = request.POST.get("text", "").strip()[:1000] if item.allow_text or not item.options() else ""
    if item.options() and choice not in item.options():
        messages.error(request, "Choose one of the answers.")
        return redirect("question", pk=item.pk)
    if not item.options() and not text:
        messages.error(request, "Write a sentence or two.")
        return redirect("question", pk=item.pk)
    try:
        with transaction.atomic():
            row, created = Answer.objects.update_or_create(question=item, member=workspace, defaults={"choice": choice[:200], "text": text})
    except IntegrityError:
        row, created = Answer.objects.get(question=item, member=workspace), False
    if created:
        who = responder(item)
        if who and who.pk != workspace.pk:
            tell(who, f"engage:answer:{row.pk}", f"{name_of(workspace)} answered “{item.prompt[:80]}”",
                 (choice + (": " if choice and text else "") + text)[:300], reverse("question-review", args=[item.pk]), target=item.pk)
    messages.success(request, f"Shared with {audience(item)}. When they use an idea, you'll see what changed here." if created
                     else "Answer updated.")
    return redirect(reverse("question", args=[item.pk]) + "#after")


def follow(workspace, project, on):
    if on:
        Follow.objects.get_or_create(project=project, member=workspace)
    else:
        Follow.objects.filter(project=project, member=workspace).delete()


@login_required
@require_POST
def follow_project(request, pk):
    context = context_for(request)
    project = get_object_or_404(scoped_projects(context["workspace"]), pk=pk)
    on = request.POST.get("on") == "1"
    follow(context["workspace"], project, on)
    messages.success(request, f"You'll see {project.title}'s updates in your notifications." if on else f"You've stopped following {project.title}.")
    target = request.POST.get("next", "")
    return redirect(target if target.startswith("/") and not target.startswith("//") else reverse("open-projects"))


# ---- The team's side: review answers and say what changed ---------------------------------------------------------

class ChangeForm(forms.Form):
    kind = forms.ChoiceField(choices=Change.Kind.choices, initial=Change.Kind.CHANGE, widget=forms.RadioSelect, label="What happened")
    summary = forms.CharField(max_length=1000, widget=forms.Textarea(attrs={"rows": 3}), label="What you did with the answers",
                              help_text="For example: we added 'Available, confirmed today' to every listing.")
    sample = forms.CharField(max_length=1500, required=False, widget=forms.Textarea(attrs={"rows": 4}), label="The updated version",
                             help_text="Paste the new wording, or describe the new screen.")
    link = forms.URLField(max_length=500, required=False, label="A link to see it", assume_scheme="https")
    follow_up = forms.CharField(max_length=300, required=False, label="One question for the people who answered",
                                help_text="For example: does this help you decide whether to travel?")


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def review(request, pk):
    context = context_for(request)
    workspace = context["workspace"]
    item = get_object_or_404(Question.objects.select_related("project"), pk=pk)
    if not can_run(workspace, item):
        raise PermissionDenied
    form = ChangeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        used = list(item.answers.filter(pk__in=request.POST.getlist("used")).select_related("member"))
        data = form.cleaned_data
        if data["kind"] == Change.Kind.CHANGE and not used:
            form.add_error(None, "Tick the answers you used, so those people can see what came of them.")
        else:
            with transaction.atomic():
                change = Change.objects.create(question=item, author=workspace, kind=data["kind"], summary=data["summary"],
                                               sample=data["sample"], link=data["link"], follow_up=data["follow_up"])
                change.used.set(used)
            announce(change, used)
            messages.success(request, f"Published. {len(used)} member{'s' if len(used) != 1 else ''} will see what changed and can reply."
                             if used else "Published. Everyone who answered will see that you're still looking into it.")
            return redirect(reverse("question-review", args=[item.pk]) + f"#change-{change.pk}")
    answers = list(item.answers.select_related("member__identity__user").order_by("created"))
    used = set(Change.used.through.objects.filter(answer__question=item).values_list("answer_id", flat=True))
    tally = {}
    for row in answers:
        if row.choice:
            tally[row.choice] = tally.get(row.choice, 0) + 1
    changes = list(item.changes.prefetch_related("replies__member__identity__user", "used").order_by("-created"))
    return render(request, "engage/question_review.html", {
        **context, "heading": "Review contributions", "active_nav": "Projects", "operations_page": True,
        "intro": item.prompt, "item": item, "answers": answers, "used": used, "tally": sorted(tally.items(), key=lambda x: -x[1]),
        "changes": changes, "form": form, "responder": responder(item),
    })


def announce(change, used):
    """Tell the people whose answers were used (or, for 'still investigating', everyone who answered), and followers."""
    item = change.question
    link = reverse("question", args=[item.pk]) + f"#change-{change.pk}"
    team = item.project.title if item.project_id else "The DigiNorth team"
    told = set()
    if change.kind == Change.Kind.CHANGE:
        for row in used:
            told.add(row.member_id)
            tell(row.member, f"engage:change:{change.pk}:{row.member_id}", f"{team} used your suggestion. Can you check the update?",
                 change.summary[:300], link, target=item.pk)
    else:
        for row in item.answers.select_related("member"):
            told.add(row.member_id)
            tell(row.member, f"engage:change:{change.pk}:{row.member_id}", f"{team} is looking into your answers",
                 change.summary[:300], link, target=item.pk)
    if item.project_id:
        for row in Follow.objects.filter(project=item.project).exclude(member_id__in=told).select_related("member"):
            # Followers get it in Notifications only (an "Updates" notice), never an alert email.
            m.Notice.objects.get_or_create(workspace=row.member, event_key=f"follow:change:{change.pk}", defaults={
                "module": "community", "kind": "community", "target": item.pk, "title": f"{team} posted an update"[:160],
                "body": change.summary[:2000], "link": link})


# ---- Weekly questions: draft, preview, schedule, open, close -------------------------------------------------------

class QuestionForm(forms.ModelForm):
    class Meta:
        model = Question
        fields = ("project", "prompt", "detail", "choices", "allow_text", "minutes", "owner", "backup", "cohort", "day", "opens", "closes")
        widgets = {"detail": forms.Textarea(attrs={"rows": 2}), "choices": forms.Textarea(attrs={"rows": 3}),
                   "opens": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
                   "closes": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")}
        labels = {"prompt": "The question", "minutes": "Minutes it takes", "owner": "Who replies", "backup": "Backup if they're away",
                  "cohort": "Only for this cohort", "day": "Day in the weekly rhythm"}

    def __init__(self, *args, workspace=None, **kwargs):
        super().__init__(*args, **kwargs)
        from .points import people
        projects = scoped_projects(workspace)
        if not (workspace.role == Role.MANAGEMENT and p.can_manage(workspace, "innovation")):
            projects = projects.filter(Q(lead=workspace) | Q(mentor=workspace))
            self.fields["project"].required = True
        self.fields["project"].queryset = projects.order_by("title")
        team = people(workspace).filter(role__in=(Role.MANAGEMENT, Role.AMBASSADOR, Role.MEMBER)).select_related("identity__user")
        for key in ("owner", "backup"):
            self.fields[key].queryset = team
            self.fields[key].label_from_instance = lambda row: f"{name_of(row)} · {row.get_role_display()}"
        self.fields["cohort"].queryset = m.Cohort.objects.filter(scope=workspace.scope).order_by("title")


def runnable(workspace):
    rows = Question.objects.select_related("project", "owner__identity__user").annotate(answered=Count("answers", distinct=True))
    if workspace.role == Role.MANAGEMENT and p.can_manage(workspace, "innovation"):
        return rows.filter(Q(project__isnull=True) | Q(project__scope=workspace.scope))
    return rows.filter(Q(owner=workspace) | Q(backup=workspace) | Q(project__lead=workspace) | Q(project__mentor=workspace)).distinct()


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def lead(request, pk=None):
    """The team's list of questions, with the weekly editor. Only project leads and the DigiNorth team see it."""
    context = context_for(request)
    workspace = context["workspace"]
    mine = runnable(workspace)
    if not mine.exists() and not (workspace.role == Role.MANAGEMENT and p.can_manage(workspace, "innovation")) \
            and not scoped_projects(workspace).filter(Q(lead=workspace) | Q(mentor=workspace)).exists():
        raise PermissionDenied
    item = get_object_or_404(mine, pk=pk) if pk else None
    if request.method == "POST" and request.POST.get("op") in ("open", "close", "draft"):
        target = get_object_or_404(mine, pk=request.POST.get("question"))
        target.status = {"open": Question.Status.OPEN, "close": Question.Status.CLOSED, "draft": Question.Status.DRAFT}[request.POST["op"]]
        if request.POST["op"] == "close" and not target.closes:
            target.closes = timezone.now()
        target.save(update_fields=["status", "closes"])
        word = {"open": "is open: members see it from its opening time", "close": "is closed. Answers are kept",
                "draft": "is back to draft. Only the team can see it"}[request.POST["op"]]
        messages.success(request, f"“{target.prompt[:60]}” {word}.")
        return redirect("question-lead")
    form = QuestionForm(request.POST or None, instance=item, workspace=workspace,
                        initial=None if item else {"owner": workspace, "opens": timezone.localtime().replace(second=0, microsecond=0)})
    if request.method == "POST" and form.is_valid():
        row = form.save(commit=False)
        if not row.pk:
            row.created_by = workspace
        row.save()
        messages.success(request, "Saved as a draft. Preview it, then open it when you're ready." if row.status == Question.Status.DRAFT
                         else "Saved.")
        return redirect("question-lead")
    paused = not is_on("rhythm")
    return render(request, "engage/question_lead.html", {
        **context, "heading": "Weekly questions", "active_nav": "Projects", "operations_page": True,
        "intro": "Small questions your team asks members. You own the question, the reply and the result.",
        "rows": mine.order_by("status", "opens"), "form": form, "item": item, "paused": paused,
        "can_pause": workspace.role == Role.MANAGEMENT,
    })
