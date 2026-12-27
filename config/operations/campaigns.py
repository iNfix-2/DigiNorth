from datetime import timedelta
from uuid import uuid4, uuid5, NAMESPACE_URL

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.http import HttpResponseBadRequest
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from config.dashboard.layout import workspace_context
from config.people.models import ApplicantIntake, PortalCommitment, RegistrationApproval
from .audience_crm import crm_page
from .mail_api import mail_actor
from .models import (ContactAcquisition, SavedMailAudience, Attendance, Enrollment, Task, MailContact, MailDelivery, SharedMail, OutreachCampaign, OutreachRecipient,
                     OutreachOptOut, ProviderWebhookEvent)

METRICS = {
    "audience": ("Invited", Q()),
    "accepted": ("Sent", Q(delivery__sent_at__isnull=False)),
    "received": ("Delivered", Q(received__isnull=False)),
    "clicked": ("Clicked the email's button", Q(clicked__isnull=False)),
    "unregistered_click": ("Clicked, not registered", Q(clicked__isnull=False, registered__isnull=True) & ~Q(delivery__email__in=ApplicantIntake.objects.exclude(identity=None).values("email"))),
    "registered": ("Registered", Q(registered__isnull=False)),
    "completed": ("Submitted an application", Q(registered__isnull=False, registration__application__isnull=False)),
    "cohort": ("Joined a cohort", Q(registered__isnull=False,registration__identity_id__in=Enrollment.objects.filter(member__scope="ecosystem").values("member__identity_id"))),
    "attendance": ("Attended a meeting", Q(registered__isnull=False,registration__identity_id__in=Attendance.objects.filter(present=True,registration__participant__scope="ecosystem").values("registration__participant__identity_id"))),
    "tasks": ("Completed a task", Q(registered__isnull=False,registration__identity_id__in=Task.objects.filter(scope="ecosystem",completed__isnull=False).values("assignee__identity_id"))),
    "reminded": ("Follow-up sent", Q(reminder__sent_at__isnull=False)),
    "failed": ("Failed or bounced", Q(delivery__status__in=["failed","bounced"])),
}


# The path from first email to working member, in order, with what each step means.
FUNNEL = (("audience", "everyone invited", ""), ("accepted", "invited", "Accepted by the mail service"),
          ("received", "sent", "Confirmed by the receiving mail server"), ("clicked", "delivered", "Opened their invitation link"),
          ("registered", "clicked", "Created and verified an account from the link"), ("completed", "registered", ""),
          ("cohort", "registered", ""), ("attendance", "registered", ""), ("tasks", "registered", ""))
ASIDE = ("unregistered_click", "reminded", "failed")


def percent(part, whole):
    return round(100 * part / whole) if whole else None


def funnel(counts, selected, query=""):
    """Each step with its count, its share of the step it follows, and a bar measured against everyone invited."""
    top = counts.get("audience") or 0
    steps, before = [], {}
    for key, of, hint in FUNNEL:
        if key not in counts:
            continue
        base = {"everyone invited": top, "invited": top, "sent": counts.get("accepted"), "delivered": counts.get("received"),
                "clicked": counts.get("clicked"), "registered": counts.get("registered")}.get(of)
        steps.append({"key": key, "label": METRICS[key][0], "count": counts[key], "hint": hint, "width": percent(counts[key], top) or 0,
                      "share": percent(counts[key], base) if key != "audience" else None, "of": of, "url": f"?{query}metric={key}#people",
                      "current": key == selected})
    aside = [{"key": key, "label": METRICS[key][0], "count": counts[key], "url": f"?{query}metric={key}#people", "current": key == selected}
             for key in ASIDE if key in counts]
    return steps, aside


def campaign_rows(campaigns):
    rows = []
    for c in campaigns:
        rows.append({"campaign": c, "invited": c.invited, "delivered": c.delivered, "delivered_share": percent(c.delivered, c.invited),
                     "clicked": c.clicked, "clicked_share": percent(c.clicked, c.invited), "registered": c.joined,
                     "registered_share": percent(c.joined, c.invited), "waiting": c.waiting, "failed": c.failed})
    return rows


def with_totals(campaigns):
    def counting(condition=Q()):
        return Count("audience", filter=condition)
    return campaigns.annotate(invited=counting(), delivered=counting(Q(audience__received__isnull=False)),
                              clicked=counting(Q(audience__clicked__isnull=False)), joined=counting(Q(audience__registered__isnull=False)),
                              waiting=counting(Q(audience__delivery__status__in=["queued", "sending", "scheduled"])),
                              failed=counting(Q(audience__delivery__status__in=["failed", "bounced"])))


class CampaignForm(forms.Form):
    subject = forms.CharField(max_length=200)
    message = forms.CharField(max_length=8000, widget=forms.Textarea)
    source = forms.ChoiceField(label="Who to invite")
    delay_days = forms.IntegerField(label="Days before one follow-up (0 disables it)",min_value=0,max_value=90,initial=0)
    reminder = forms.CharField(label="Follow-up message",max_length=8000,required=False,widget=forms.Textarea)
    key = forms.UUIDField(widget=forms.HiddenInput,initial=uuid4)

    def clean(self):
        data = super().clean()
        if data.get("delay_days") and not data.get("reminder"):
            self.add_error("reminder","Enter the message to send after the waiting period.")
        return data


def blocked(email):
    if ProviderWebhookEvent.objects.filter(event_type__in=["email.bounced","email.complained","email.suppressed"],payload__data__to__0__iexact=email).exists():
        return True
    if OutreachOptOut.objects.filter(email__iexact=email).exists():
        return True
    if MailDelivery.objects.filter(email__iexact=email,status="bounced").exists():
        return True
    if RegistrationApproval.objects.filter(intake__email__iexact=email,delivery__in=["bounced","suppressed","complained"]).exists():
        return True
    if PortalCommitment.objects.filter(application__email__iexact=email,updates=False).exists():
        return True
    row = ApplicantIntake.objects.filter(email__iexact=email).values("draft","confirmed").first()
    return bool(row and "commitment" in row["confirmed"] and row["draft"].get("commitment",{}).get("updates") in (False,"no"))


def message(actor,key,subject,body):
    return SharedMail.objects.create(key=key,author=actor.identity,workspace=actor,individual=True,
        folder="outbox",subject=subject,body=body,html=str(format_html_join("", "<p>{}</p>", ((line,) for line in body.splitlines()))),unread=False)


@transaction.atomic
def create_campaign(actor,data, *, targets=None, saved=None):
    existing = OutreachCampaign.objects.filter(mail__key=data["key"]).first()
    if existing:
        return existing
    if targets is None:
        targets = MailContact.objects.exclude(email__in=OutreachOptOut.objects.values("email")).order_by("pk")
    if data["source"]:
        targets = targets.filter(acquisition__source=data["source"])
    mail = message(actor,data["key"],data["subject"],data["message"])
    if saved:
        mail.compose = {"saved_audience": saved.pk, "exclude_registered": saved.metric == "unregistered_click"}
        mail.save(update_fields=["compose"])
    follow = message(actor,uuid4(),"Reminder: "+data["subject"],data["reminder"]) if data["delay_days"] else None
    campaign = OutreachCampaign.objects.create(mail=mail,delay_days=data["delay_days"],reminder_mail=follow)
    for contact in targets.iterator():
        delivery = MailDelivery.objects.create(mail=mail,email=contact.email,name=contact.name,status="queued",due=timezone.now())
        OutreachRecipient.objects.create(campaign=campaign,contact=contact,delivery=delivery)
    return campaign


def captured_receipt(provider_id):
    event=ProviderWebhookEvent.objects.filter(provider_id=provider_id,event_type="email.delivered").order_by("created").first() if provider_id else None
    if event:
        OutreachRecipient.objects.filter(delivery__provider_id=provider_id,received=None).update(received=event.created)
        MailDelivery.objects.filter(provider_id=provider_id,status="sent").update(status="delivered")


def add_tracking(delivery,payload):
    row = OutreachRecipient.objects.filter(Q(delivery=delivery)|Q(reminder=delivery)).first()
    if not row:
        return ""
    if (row.campaign.mail.compose or {}).get("exclude_registered") and ApplicantIntake.objects.filter(email__iexact=delivery.email, identity__isnull=False).exists():
        return "Registered since the audience was saved."
    if blocked(delivery.email):
        return "Outreach declined or address suppressed."
    if row.reminder_id==delivery.pk and (not row.campaign.delay_days or ApplicantIntake.objects.filter(email__iexact=delivery.email).exists()):
        return "Follow-up stopped."
    base=settings.PUBLIC_BASE_URL.rstrip("/")
    join = base+reverse("outreach-join",args=[row.token])
    stop = base+reverse("outreach-stop",args=[row.token])
    if row.campaign.mail.compose.get("member_followup"):
        account = base + reverse("operations:account")
        payload["html"] = payload["html"].replace(f'href="{account}"', f'href="{join}"')
        payload["text"] = payload["text"].replace(account, join)
        unsubscribe = str(format_html('<p><a href="{}">Stop outreach emails</a></p>', stop))
        payload["html"] = payload["html"].replace("</body>", unsubscribe + "</body>")
        payload["text"] += f"\nStop outreach emails: {stop}"
        return ""
    links = str(format_html('<p><a href="{}">Join DigiNorth</a></p><p><a href="{}">Stop outreach emails</a></p>',join,stop))
    payload["html"] = payload["html"].replace("</td></tr></table>\n</td>",links+"</td></tr></table>\n</td>")
    payload["text"] += f"\n\nJoin DigiNorth: {join}\nStop outreach emails: {stop}"
    return ""


def prepare_reminders():
    now=timezone.now()
    for campaign in OutreachCampaign.objects.filter(delay_days__gt=0,reminder_mail__isnull=False):
        due=campaign.audience.filter(received__lte=now-timedelta(days=campaign.delay_days),reminder=None,registration=None,delivery__status="delivered")
        for pk in due.values_list("pk",flat=True)[:500]:
            with transaction.atomic():
                row=OutreachRecipient.objects.select_for_update().select_related("contact").get(pk=pk)
                if row.reminder_id:
                    continue
                email=row.delivery.email
                skip = blocked(email) or ApplicantIntake.objects.filter(email__iexact=email).exists()
                row.reminder=MailDelivery.objects.create(mail=campaign.reminder_mail,email=email,name=row.contact.name,
                    status="skipped" if skip else "queued",reason="Already registered or suppressed." if skip else "",due=now)
                row.save(update_fields=["reminder"])


@never_cache
@require_http_methods(["GET","POST"])
def public_action(request,token,stop=False):
    row=get_object_or_404(OutreachRecipient,token=token)
    if request.method=="POST":
        if stop:
            OutreachOptOut.objects.get_or_create(email=row.delivery.email.lower())
            return render(request,"portal/outreach.html",{"finished":True,"token":token})
        OutreachRecipient.objects.filter(pk=row.pk,clicked=None).update(clicked=timezone.now())
        if row.campaign.mail.compose.get("member_followup"):
            return redirect("operations:account")
        request.session["outreach_click"]=str(token)
        return redirect("portal-home")
    return render(request,"portal/outreach.html",{"stop":stop,"token":token,"stopped":OutreachOptOut.objects.filter(email__iexact=row.delivery.email).exists(),
                                                  "member_followup":row.campaign.mail.compose.get("member_followup")})


@never_cache
@login_required
@require_http_methods(["GET","POST"])
def dashboard(request,pk=None):
    actor=mail_actor(request)
    ctx={**workspace_context(request),**crm_page("campaigns")}
    if pk is None:
        form=CampaignForm(request.POST if request.method=="POST" else None)
        sources=ContactAcquisition.objects.values_list("source").annotate(total=Count("pk")).order_by("source")
        everyone=MailContact.objects.exclude(email__in=OutreachOptOut.objects.values("email")).count()
        form.fields["source"].choices=[("",f"All contacts ({everyone})")]+[(name,f"{name} ({total})") for name,total in sources]
        form.fields["source"].required=False
        form.fields["delay_days"].label="Send one follow-up after this many days"
        form.fields["delay_days"].help_text="Only to people whose invitation was delivered and who have not registered. Enter 0 for no follow-up."
        form.fields["reminder"].help_text="Needed only when a follow-up is set."
        form.fields["message"].help_text="Each person gets their own email. A Join DigiNorth button and a link to stop these emails are added under your message."
        if request.method=="POST" and not request.GET.get("growth") and form.is_valid():
            campaign=create_campaign(actor,form.cleaned_data)
            return redirect("campaign-detail",pk=campaign.pk)
        if request.GET.get("growth"):
            selected=request.GET.get("metric","audience")
            if selected not in METRICS:
                selected="audience"
            recipients=OutreachRecipient.objects.all()
            counts={key:recipients.filter(condition).values("contact_id").distinct().count() for key,(label,condition) in METRICS.items()}
            people=MailContact.objects.filter(pk__in=recipients.filter(METRICS[selected][1]).values("contact_id")).order_by("name","pk")
            if request.method=="POST":
                return save_selection(request,people,selected,"All tracked campaigns")
            steps,aside=funnel(counts,selected,"growth=1&")
            return render(request,"operations/campaign_growth.html",{**ctx,"heading":"Growth across all campaigns",
                "intro":"Every person counts once at each step, however many campaigns reached them. Choose a step to see the people in it.",
                "steps":steps,"aside":aside,"selected":selected,"label":METRICS[selected][0],"campaign_total":OutreachCampaign.objects.count(),
                "page":Paginator(people,50).get_page(request.GET.get("page")),"page_query":f"growth=1&metric={selected}"})
        campaigns=with_totals(OutreachCampaign.objects.select_related("mail").defer("mail__attachment","mail__body","mail__html")).order_by("-pk")
        saved=list(SavedMailAudience.objects.annotate(people=Count("contacts")).order_by("-pk"))
        for audience in saved:
            audience.metric_label=METRICS.get(audience.metric,(audience.metric,))[0]
        everyone_reached=OutreachRecipient.objects.values("contact_id").distinct()
        stats=[("People invited",everyone_reached.count(),"","?growth=1&metric=audience#people"),
               ("Delivered",everyone_reached.filter(METRICS["received"][1]).count(),"","?growth=1&metric=received#people"),
               ("Clicked the email's button",everyone_reached.filter(METRICS["clicked"][1]).count(),"","?growth=1&metric=clicked#people"),
               ("Registered",everyone_reached.filter(METRICS["registered"][1]).count(),"","?growth=1&metric=registered#people")]
        return render(request,"operations/campaigns.html",{**ctx,"heading":"Campaigns",
            "intro":"Invite contacts to join DigiNorth, follow who opens the link and registers, and write again to the people who have not.",
            "form":form,"show_new":bool(form.errors) or "new" in request.GET,"stats":stats,
            "saved_audiences":saved,"rows":campaign_rows(campaigns)})
    campaign=get_object_or_404(OutreachCampaign.objects.select_related("mail","reminder_mail"),pk=pk)
    if request.method=="POST" and request.POST.get("action")=="stop":
        OutreachCampaign.objects.filter(pk=pk).update(delay_days=0)
        messages.success(request,"Follow-ups stopped. Nobody else in this campaign will get one.")
        return redirect("campaign-detail",pk=pk)
    selected=request.GET.get("metric","audience")
    if selected not in METRICS:
        selected="audience"
    totals=campaign.audience.aggregate(**{"metric_"+key:Count("pk",filter=condition) for key,(_,condition) in METRICS.items()})
    people=campaign.audience.filter(METRICS[selected][1]).select_related("contact","delivery","reminder").order_by("contact__name","pk")
    if request.method=="POST":
        contacts=MailContact.objects.filter(pk__in=people.values("contact_id"))
        return save_selection(request,contacts,selected,campaign.mail.subject)
    steps,aside=funnel({key:totals["metric_"+key] for key in METRICS},selected)
    waiting=campaign.audience.filter(delivery__status__in=["queued","sending","scheduled"]).count()
    return render(request,"operations/campaign_detail.html",{**ctx,"heading":campaign.mail.subject,"campaign":campaign,
        "steps":steps,"aside":aside,"selected":selected,"label":METRICS[selected][0],"waiting":waiting,"invited":totals["metric_audience"],
        "page":Paginator(people,50).get_page(request.GET.get("page")),"page_query":f"metric={selected}"})

@never_cache
@login_required
def workshop_report(request):
    mail_actor(request)
    title = "DigiNorth Tech Workshop: Behind the Click"
    records = []
    for mail in SharedMail.objects.filter(subject=title).exclude(provider_id="").values("address","key","provider_id"):
        email = mail["address"].lower()
        if mail["key"] == uuid5(NAMESPACE_URL,"https://diginorth.net/workshop-reminder/2026-12-18/"+email):
            records.append((email,mail["provider_id"]))
    receipts=set(ProviderWebhookEvent.objects.filter(event_type="email.delivered",provider_id__in=[p for _,p in records]).values_list("provider_id",flat=True))
    delivered=[e for e,p in records if p in receipts]
    emails=delivered if request.GET.get("metric")=="received" else [e for e,_ in records]
    people=MailContact.objects.filter(email__in=emails).order_by("name","pk")
    if request.method=="POST":
        return save_selection(request,people,"received" if request.GET.get("metric")=="received" else "accepted",title)
    selected="received" if request.GET.get("metric")=="received" else "accepted"
    steps=[{"key":"accepted","label":"Sent","count":len(records),"hint":"Accepted by the mail service","width":100 if records else 0,
            "share":None,"url":"?metric=accepted#people","current":selected=="accepted"},
           {"key":"received","label":"Delivered","count":len(delivered),"hint":"Confirmed by the receiving mail server",
            "width":percent(len(delivered),len(records)) or 0,"share":percent(len(delivered),len(records)),"of":"sent",
            "url":"?metric=received#people","current":selected=="received"}]
    return render(request,"operations/campaign_legacy.html",{**workspace_context(request),**crm_page("campaigns"),"heading":title,
        "intro":"Reminder sent on 18 December 2026, before invitation links were tracked. Clicks and registrations from it can't be counted.",
        "steps":steps,"label":METRICS[selected][0],"page":Paginator(people,50).get_page(request.GET.get("page")),"page_query":f"metric={selected}"})


@transaction.atomic
def save_selection(request, contacts, metric, source):
    name = request.POST.get("name","").strip()
    if request.POST.get("action") != "save" or not 0 < len(name) <= 160:
        return HttpResponseBadRequest("Enter an audience name of up to 160 characters.")
    saved = SavedMailAudience.objects.create(name=name, metric=metric, source_label=source)
    saved.contacts.set(contacts.values_list("pk", flat=True))
    return redirect("saved-audience", pk=saved.pk)


class FollowUpForm(forms.Form):
    subject = forms.CharField(max_length=200)
    message = forms.CharField(max_length=8000, widget=forms.Textarea)
    key = forms.UUIDField(initial=uuid4, widget=forms.HiddenInput)


@never_cache
@login_required
@require_http_methods(["GET","POST"])
def saved_audience(request, pk):
    import hashlib
    import json
    actor = mail_actor(request)
    saved = get_object_or_404(SavedMailAudience, pk=pk)
    contacts = saved.contacts.order_by("pk")
    if saved.metric == "unregistered_click":
        contacts = contacts.exclude(email__in=ApplicantIntake.objects.exclude(identity=None).values("email"))
    form = FollowUpForm(request.POST if request.method=="POST" else None)
    ctx = {**workspace_context(request),**crm_page("campaigns"),"saved":saved,"heading":saved.name,"form":form,
           "metric_label":METRICS.get(saved.metric,("",))[0],"total":saved.contacts.count(),
           "page":Paginator(saved.contacts.order_by("name","pk"),50).get_page(request.GET.get("page"))}
    if request.method=="POST" and form.is_valid():
        data = form.cleaned_data
        eligible = [c for c in contacts if not blocked(c.email)]
        digest = hashlib.sha256(json.dumps([saved.pk, actor.pk, str(data["key"]), data["subject"], data["message"],
            [(c.pk,c.email) for c in eligible]], ensure_ascii=False).encode()).hexdigest()
        salt = "mail-follow-up-preview"
        if request.POST.get("action")=="send":
            try:
                valid = signing.loads(request.POST.get("preview",""), salt=salt,max_age=3600)==digest
            except signing.BadSignature:
                valid = False
            if valid and eligible:
                campaign=create_campaign(actor,{**data,"delay_days":0,"source":""},
                    targets=MailContact.objects.filter(pk__in=[c.pk for c in eligible]),saved=saved)
                return redirect("campaign-detail",pk=campaign.pk)
            form.add_error(None,"The preview changed or expired. Review the updated recipients and message.")
        ctx.update(preview=signing.dumps(digest,salt=salt),eligible=eligible,skipped=ctx["total"]-len(eligible),subject=data["subject"],body=data["message"])
    return render(request,"operations/saved_audience.html",ctx)
