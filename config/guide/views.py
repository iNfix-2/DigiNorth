"""Help that answers in place, the record of what people did with it, and the Guidance page where management edits it."""
import json
import re
from datetime import timedelta
from uuid import uuid4

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from config.accounts.models import Role
from config.dashboard.layout import workspace_context
from config.operations.mail_delivery import allowed as uses_mail
from config.operations.models import SharedMail
from config.operations.shared_mail import ADDRESS

from .journey import checklist, onboarding_for, progress_for
from .models import GuideEvent, GuideProgress, HelpArticle, PageGuide, Suggestion, Term, TourStep
from .pages import TERM, find_guide

KINDS = {"tour_start", "tour_step", "tour_finish", "tour_skip", "welcome_tour", "welcome_later", "help_open", "help_article",
         "palette_open", "palette_go", "fold", "unfold", "guide_auto", "guide_open", "checklist_hide", "checklist_show", "checklist_go", "term"}
STOP = set("a an and are can do does for from get how i in is it me my of on or the to what where which who why with you your".split())


def can_edit(workspace):
    """Guidance is shared by every workspace, so only ecosystem management may change it."""
    return uses_mail(workspace)


def actor(request):
    context = workspace_context(request)
    if context is None:
        raise PermissionDenied
    return context["workspace"]


def words(text):
    return {word.rstrip("s") for word in re.findall(r"[a-z0-9]+", text.lower()) if word not in STOP and len(word) > 1}


def plain(text):
    return TERM.sub(lambda found: found.group(2) or found.group(1).replace("-", " "), text)


def visible_articles(role):
    return HelpArticle.objects.filter(published=True).filter(Q(roles="") | Q(roles__icontains=role))


def article_json(article):
    return {"id": article.pk, "title": article.title, "body": article.body, "faq": article.faq, "video": article.video_url,
            "link": {"label": article.link_label, "url": article.link_url} if article.link_label and article.link_url else None}


def search(role, query, page=""):
    """Articles that share the most words with the question, title words counting double."""
    wanted = words(query)
    scored = []
    for article in visible_articles(role):
        title, rest = words(article.title), words(f"{article.keywords} {article.body}")
        score = 2 * len(wanted & title) + len(wanted & rest) + (1 if page and page in article.pages.split() else 0)
        if wanted & (title | rest):
            scored.append((score, -article.order, article))
    scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
    return [row[2] for row in scored[:8]]


def record(request, workspace, kind, page="", detail="", step=None):
    GuideEvent.objects.create(identity=workspace.identity, role=workspace.role, kind=kind, page=page[:60], detail=detail[:200], step=step)


@never_cache
@login_required
@require_GET
def help_view(request):
    workspace = actor(request)
    page = request.GET.get("page", "")[:60]
    query = request.GET.get("q", "").strip()[:160]
    if query:
        found = search(workspace.role, query, page)
        if request.GET.get("log") != "0":  # The palette asks as people type; only questions asked in the help panel are counted.
            record(request, workspace, "help_search", page, query, len(found))  # The step holds how many answers were found.
        return JsonResponse({"results": [article_json(article) for article in found]})
    guide = find_guide(page, workspace.role)
    articles = visible_articles(workspace.role)
    here = [a for a in articles if page and page in a.pages.split()]
    common = [a for a in articles if a.faq and a not in here]
    progress = progress_for(workspace.identity)
    listing = checklist(workspace, progress, onboarding_for(workspace))
    return JsonResponse({
        "page": {"title": guide.title, "purpose": plain(guide.purpose), "can_do": [line for line in guide.can_do.splitlines() if line.strip()],
                 "next": {"label": guide.next_label, "url": guide.next_url} if guide.next_label and guide.next_url else None} if guide else None,
        "tour": TourStep.objects.filter(tour=page, role__in=[workspace.role, ""]).exists() if page and page != "home" else False,
        "articles": [article_json(article) for article in (here + common)[:10]],
        "videos": [article_json(article) for article in articles.exclude(video_url="")[:6]],
        "checklist": {"done": listing["done"], "total": listing["total"], "url": reverse("dashboard") + "#getting-started"},
        "support": ADDRESS,
    })


@never_cache
@login_required
@require_POST
def event(request):
    """One thing someone did with the guidance. Some of them also change what they see next time."""
    workspace = actor(request)
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        return JsonResponse({"error": "Send JSON."}, status=400)
    kind = str(data.get("kind", ""))
    if kind not in KINDS:
        return JsonResponse({"error": "Unknown event."}, status=400)
    page, detail = str(data.get("page", ""))[:60], str(data.get("detail", ""))[:200]
    step = data.get("step") if isinstance(data.get("step"), int) and 0 <= data.get("step") < 1000 else None
    progress, _ = GuideProgress.objects.get_or_create(identity=workspace.identity)
    now = timezone.now().isoformat()
    changed = []
    if kind in ("welcome_tour", "welcome_later") and not progress.welcomed:
        progress.welcomed = timezone.now()
        changed.append("welcomed")
    if kind in ("tour_finish", "tour_skip") and re.fullmatch(r"[a-z0-9-]{1,60}", detail):
        progress.tours = {**progress.tours, detail: {"finished" if kind == "tour_finish" else "skipped": now, "step": step}}
        changed.append("tours")
    if kind in ("fold", "unfold") and page:
        folded = [key for key in progress.folded if key != page]
        progress.folded = (folded + [page])[-200:] if kind == "fold" else folded
        changed.append("folded")
    if kind in ("checklist_hide", "checklist_show"):
        progress.checklist_hidden = kind == "checklist_hide"
        changed.append("checklist_hidden")
    if changed:
        progress.save(update_fields=changed)
    record(request, workspace, kind, page, detail, step)
    return JsonResponse({"ok": True})


@never_cache
@login_required
@require_POST
def report(request):
    """A problem report goes to the shared DigiNorth inbox as an ordinary email, so the team can reply from Mail."""
    workspace = actor(request)
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        return JsonResponse({"error": "Send JSON."}, status=400)
    text = str(data.get("message", "")).strip()[:4000]
    if len(text) < 5:
        return JsonResponse({"error": "Say a little more about what went wrong."}, status=400)
    since = timezone.now() - timedelta(hours=1)
    if GuideEvent.objects.filter(identity=workspace.identity, kind="problem", created__gte=since).count() >= 5:
        return JsonResponse({"error": "You have sent several reports in the last hour. Please wait a while, or email us."}, status=429)
    page, where = str(data.get("page", ""))[:60], str(data.get("url", ""))[:300]
    name = workspace.identity.user.get_full_name() or workspace.identity.email
    body = (f"{text}\n\n---\nFrom: {name} <{workspace.identity.email}>\nRole: {workspace.get_role_display()} · {workspace.get_scope_display()}\n"
            f"Page: {where or page}\nSent from Help and guidance on {timezone.localtime():%d %b %Y, %H:%M}")
    SharedMail.objects.create(key=uuid4(), folder="inbox", address=workspace.identity.email, recipients=[ADDRESS],
                              subject=f"Problem report: {text.splitlines()[0][:80]}", body=body)
    record(request, workspace, "problem", page, text[:200])
    return JsonResponse({"ok": True, "message": f"Thank you. The DigiNorth team will reply to {workspace.identity.email}."})


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def draft(request):
    """A half-finished form, kept with the account so it can be finished later on any device."""
    workspace = actor(request)
    key = request.GET.get("key", "") if request.method == "GET" else ""
    progress = progress_for(workspace.identity)
    if request.method == "GET":
        return JsonResponse({"draft": progress.drafts.get(key[:200])})
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        return JsonResponse({"error": "Send JSON."}, status=400)
    key, values = str(data.get("key", ""))[:200], data.get("values")
    if not key:
        return JsonResponse({"error": "Missing key."}, status=400)
    drafts = {k: v for k, v in progress.drafts.items() if k != key}
    if isinstance(values, dict) and values:
        values = {str(k)[:80]: str(v)[:8000] for k, v in list(values.items())[:60]}
        if len(json.dumps(values)) > 40000:
            return JsonResponse({"error": "This draft is too long to keep."}, status=400)
        drafts[key] = {"values": values, "step": data.get("step") if isinstance(data.get("step"), int) else 0, "saved": timezone.now().isoformat()}
    progress.drafts = dict(list(drafts.items())[-20:])
    if progress.pk:
        progress.save(update_fields=["drafts"])
    else:
        progress.save()
    return JsonResponse({"ok": True})


# The Guidance page: what management can change, and how people use it.
EDITABLE = {
    "pages": (PageGuide, ("key", "role", "title", "purpose", "can_do", "next_label", "next_url"), "Page explanations", "page explanation"),
    "tours": (TourStep, ("tour", "role", "order", "target", "title", "text"), "Tours", "tour stop"),
    "articles": (HelpArticle, ("title", "body", "keywords", "pages", "roles", "faq", "video_url", "link_label", "link_url", "order", "published"),
                 "Help articles", "help article"),
    "terms": (Term, ("key", "name", "meaning"), "Terms", "term"),
    "suggestions": (Suggestion, ("key", "situation", "title", "detail", "label", "minutes"), "Next-step wording", "next-step wording"),
}


def editor(request):
    context = workspace_context(request)
    if context is None or not can_edit(context["workspace"]):
        raise PermissionDenied
    return context


@never_cache
@login_required
@require_GET
def manage(request):
    context = editor(request)
    since = timezone.now() - timedelta(days=90)
    events = GuideEvent.objects.filter(created__gte=since)
    tour_steps = (events.filter(kind="tour_step", detail="welcome").values("step").annotate(people=Count("identity", distinct=True)).order_by("step"))
    started = events.filter(kind="tour_start", detail="welcome").values("identity").distinct().count()
    finished = events.filter(kind="tour_finish", detail="welcome").values("identity").distinct().count()
    skipped = events.filter(kind="tour_skip", detail="welcome").values("step").annotate(people=Count("identity", distinct=True)).order_by("step")
    unanswered = (events.filter(kind="help_search", step=0).values("detail").annotate(times=Count("pk")).order_by("-times")[:12])
    asked = (events.filter(kind="help_search").values("detail").annotate(times=Count("pk")).order_by("-times")[:12])
    problems = events.filter(kind="problem").select_related("identity__user").order_by("-created")[:20]
    counts = {key: model.objects.count() for key, (model, *_rest) in EDITABLE.items()}
    return render(request, "guide/manage.html", {**context, "heading": "Guidance", "active_nav": "Insights", "operations_page": True,
        "intro": "What the workspace says to help people, and how they use it. Changes show straight away.",
        "stats": [("Started the welcome tour", started, "", ""), ("Finished it", finished, "", ""),
                  ("Help searches", events.filter(kind="help_search").count(), "", ""),
                  ("Searches with no answer", events.filter(kind="help_search", step=0).count(), "", ""),
                  ("Problem reports", events.filter(kind="problem").count(), "", "")],
        "tour_steps": list(tour_steps), "skipped": list(skipped), "unanswered": unanswered, "asked": asked, "problems": problems,
        "sections": [(key, label, counts[key]) for key, (_, _, label, _) in EDITABLE.items()], "welcomed": GuideProgress.objects.exclude(welcomed=None).count()})


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def manage_list(request, kind, pk=None):
    context = editor(request)
    if kind not in EDITABLE:
        raise Http404
    model, fields, label, noun = EDITABLE[kind]
    item = get_object_or_404(model, pk=pk) if pk else None
    Form = forms.modelform_factory(model, fields=fields, widgets={"purpose": forms.Textarea(attrs={"rows": 3}),
                                                                   "text": forms.Textarea(attrs={"rows": 3}),
                                                                   "meaning": forms.Textarea(attrs={"rows": 3}),
                                                                   "detail": forms.Textarea(attrs={"rows": 3})})
    form = Form(request.POST or None, instance=item)
    if request.method == "POST" and request.POST.get("action") == "remove" and item:
        item.delete()
        messages.success(request, f"The {noun} was removed.")
        return redirect("guide-manage-list", kind=kind)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        messages.success(request, f"Saved. People see the new {noun} straight away.")
        return redirect("guide-manage-edit", kind=kind, pk=saved.pk)
    rows = model.objects.all()
    query = request.GET.get("q", "").strip()[:120]
    if query:
        text_fields = [name for name in fields if name in ("key", "title", "name", "tour", "situation", "keywords", "purpose", "body", "text")]
        match = Q()
        for name in text_fields:
            match |= Q(**{f"{name}__icontains": query})
        rows = rows.filter(match)
    return render(request, "guide/manage_list.html", {**context, "heading": label, "active_nav": "Insights", "operations_page": True,
        "kind": kind, "noun": noun, "rows": rows[:300], "form": form, "item": item, "query": query,
        "sections": [(key, name, model.objects.count()) for key, (model, _, name, _) in EDITABLE.items()]})
