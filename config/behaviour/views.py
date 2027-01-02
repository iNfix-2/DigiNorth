"""Behavioural intelligence: management only. Aggregates by default; the only named people are on the existing
follow-up and reply pages these link to, which management already sees."""
from datetime import timedelta

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from config.engage.views import manager
from config.operations import services as s

from . import measures
from . import populations as pop
from .features import FEATURES, feature, set_feature, states
from .models import Finding, Report

TABS = (("overview", "Overview"), ("release1", "Release 1"), ("community", "Community"), ("communication", "Emails"),
        ("friction", "Friction"), ("journeys", "Journeys"), ("register", "Research register"), ("reports", "Reports"),
        ("switches", "Switches"), ("brainbreak", "Brain Break"))
PERIODS = (7, 14, 30)
RELEASE = "Release 1"


def insights_switches():
    return ("brain_break", "bb_remind", "bb_suggest", "team_first")


def release_finding():
    return Finding.objects.filter(kind=Finding.Kind.RELEASE, release=RELEASE).order_by("pk").first()


@never_cache
@login_required
@require_safe
def index(request):
    context = manager(request)
    tab = request.GET.get("tab", "overview")
    tab = tab if tab in dict(TABS) else "overview"
    try:
        days = int(request.GET.get("days", "7"))
    except ValueError:
        days = 7
    days = days if days in PERIODS else 7
    now = timezone.now()
    start, end = now - timedelta(days=days), now
    data = {"tab": tab, "tabs": TABS, "days": days, "periods": PERIODS, "start": start, "end": end,
            "tracking": pop.tracking_start(), "holiday": pop.in_holiday(now), "partial": bool(pop.tracking_start() and start < pop.tracking_start())}
    if tab == "overview":
        data.update(counts=pop.counts(start, end), populations=pop.POPULATIONS, attention=measures.attention(now),
                    funnel=measures.funnel(now), latest=Report.objects.first())
    elif tab == "release1":
        finding = release_finding()
        data.update(r1=measures.release1(start, end, now), finding=finding, checkpoints=measures.checkpoints(finding, now),
                    switches=[row for row in states() if row["key"] in FEATURES])
    elif tab == "community":
        data.update(c=measures.community(start, end))
    elif tab == "communication":
        data.update(mail=measures.communication(start, end))
    elif tab == "friction":
        data.update(f=measures.friction(start, end))
    elif tab == "journeys":
        data.update(j=measures.journeys(now), retention=measures.retention(now))
    elif tab == "register":
        status = request.GET.get("status", "")
        rows = Finding.objects.all()
        if status in Finding.Status.values:
            rows = rows.filter(status=status)
        data.update(findings=rows, statuses=Finding.Status.choices, status=status)
    elif tab == "reports":
        data.update(reports=Report.objects.all()[:60])
    elif tab == "brainbreak":
        from config.brainbreak import insights
        data.update(bb=insights.summary(start, end), bb_switches=[row for row in states() if row["key"] in insights_switches()])
    elif tab == "switches":
        from config.engage.responders import coverage
        data.update(switches=states(), coverage=coverage())
    return render(request, "behaviour/index.html", {
        **context, **data, "heading": "Behaviour", "active_nav": "Insights", "operations_page": True,
        "intro": "What members do, where they stop, and whether our changes help. Members only, never staff or test accounts.",
    })


@login_required
@require_POST
def switch(request, key):
    context = manager(request)
    if key not in FEATURES:
        raise Http404
    on = request.POST.get("on") == "1"
    back = reverse("behaviour") + "?tab=switches"
    if key == "reply_promise" and on:
        from config.engage.responders import coverage
        cover = coverage()
        if not cover["all"]:
            messages.error(request, f"Not turned on: {cover['gaps']} of the next 14 days have no agreed responder and backup. "
                                    "Members would be promised something nobody has agreed to do.")
            return redirect(back)
    before = feature(key)
    set_feature(key, on, context["workspace"])
    s.audit(context["workspace"], "behaviour_switch", 0, before={"key": key, "on": before}, after={"key": key, "on": on},
            reason=request.POST.get("reason", "")[:300])
    messages.success(request, f"{FEATURES[key][1]}: {'on' if on else 'off'}. It applies from the next page anyone opens.")
    return redirect(back)


class FindingForm(forms.ModelForm):
    class Meta:
        model = Finding
        fields = ("reference", "kind", "title", "discovered", "observation", "evidence", "population", "hypothesis", "intervention",
                  "priority", "status", "release", "switch", "baseline", "success", "deployed", "results", "lessons", "next_action")
        widgets = {"discovered": forms.DateInput(attrs={"type": "date"}), "deployed": forms.DateTimeInput(attrs={"type": "datetime-local"}),
                   **{name: forms.Textarea(attrs={"rows": 3}) for name in ("observation", "evidence", "hypothesis", "intervention",
                                                                          "baseline", "success", "results", "lessons", "next_action")}}


def next_reference():
    numbers = [int(ref[3:]) for ref in Finding.objects.filter(reference__startswith="RR-").values_list("reference", flat=True) if ref[3:].isdigit()]
    return f"RR-{(max(numbers) + 1 if numbers else 1):03d}"


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def finding(request, pk=None):
    context = manager(request)
    row = get_object_or_404(Finding, pk=pk) if pk else None
    form = FindingForm(request.POST or None, instance=row, initial=None if row else {"reference": next_reference()})
    if request.method == "POST" and form.is_valid():
        before = {f: str(getattr(row, f)) for f in ("status", "priority", "results")} if row else {}
        saved = form.save(commit=False)
        if not row:
            saved.created_by = context["workspace"]
        saved.save()
        s.audit(context["workspace"], "finding_save" if row else "finding_add", saved.pk, before=before,
                after={f: str(getattr(saved, f)) for f in ("reference", "status", "priority", "results")})
        messages.success(request, f"{saved.reference} saved.")
        return redirect(reverse("behaviour") + "?tab=register")
    return render(request, "behaviour/finding.html", {
        **context, "form": form, "row": row, "heading": row.reference if row else "New register entry", "active_nav": "Insights",
        "operations_page": True, "intro": "One thing we noticed, why we think it happens, what we changed and whether it worked.",
    })


@never_cache
@login_required
@require_safe
def report(request, pk):
    context = manager(request)
    row = get_object_or_404(Report, pk=pk)
    return render(request, "behaviour/report.html", {
        **context, "row": row, "d": row.data, "heading": str(row), "active_nav": "Insights", "operations_page": True,
        "intro": "Written by the background job. Figures are as they were when it ran.",
    })
