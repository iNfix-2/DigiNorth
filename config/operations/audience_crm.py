"""Shared-mail audience imports and read-only contact history."""
import csv
from urllib.parse import urlencode
from io import TextIOWrapper
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.core.validators import validate_email
from django.db import transaction
from django.db.models.functions import Lower
from django.db.models import BooleanField, Count, Exists, ExpressionWrapper, OuterRef, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_GET
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from defusedxml.common import DefusedXmlException
from xml.etree.ElementTree import ParseError

from config.dashboard.layout import workspace_context
from config.people.models import ApplicantIntake
from .policies import reviews_applications
from .mail_api import mail_actor
from .models import (ContactAcquisition, MailContact, MailDelivery, OutreachOptOut, OutreachRecipient, ProviderWebhookEvent,
                     SharedMail)


def crm_page(tab):
    """What every Audience and Campaigns page needs: Mail lit in the sidebar and its own tab marked."""
    return {"active_nav": "Mail", "operations_page": True, "crm_tab": tab}


# What the mail service reported, as people say it.
PROVIDER_EVENTS = {"email.sent": "Mail service accepted the email", "email.delivered": "Email delivered", "email.opened": "Email opened",
                   "email.clicked": "Clicked a link in an email", "email.bounced": "Email bounced", "email.complained": "Marked the email as spam",
                   "email.delivery_delayed": "Email delayed", "email.failed": "Email failed", "email.suppressed": "Email blocked by the mail service"}


# Where someone is with DigiNorth, furthest first. Every contact is in exactly one of these.
STAGES = {
    "registered": ("Registered", Q(registered=True)),
    "clicked": ("Clicked, not registered", Q(clicked=True, registered=False)),
    "invited": ("Invited, no click yet", Q(invited=True, clicked=False, registered=False)),
    "new": ("Not contacted yet", Q(invited=False, registered=False)),
}


def with_stage(contacts, actor):
    """Mark each contact with what they have done: invited, clicked, registered, and whether they asked to stop.
    Only application reviewers see registrations that did not come through a campaign link, as on the contact page."""
    mine = OutreachRecipient.objects.filter(contact=OuterRef("pk"))
    registered = Q(Exists(mine.filter(registered__isnull=False)))
    if reviews_applications(actor):
        registered |= Q(Exists(ApplicantIntake.objects.exclude(identity=None).filter(email=OuterRef("email"))))
    return contacts.annotate(invited=Exists(mine), clicked=Exists(mine.filter(clicked__isnull=False)),
                             opted_out=Exists(OutreachOptOut.objects.filter(email=OuterRef("email"))),
                             registered=ExpressionWrapper(registered, output_field=BooleanField()))


def stage_of(contact):
    return next(label for key, (label, _) in STAGES.items()
                if (key == "registered" and contact.registered) or (key == "clicked" and contact.clicked)
                or (key == "invited" and contact.invited) or key == "new")

def read_rows(upload):
    if upload.size > 10 * 1024 * 1024:
        raise ValueError("Choose a file smaller than 10 MB.")
    ext = Path(upload.name).suffix.lower()
    if ext == ".csv":
        yield from csv.reader(TextIOWrapper(upload.file, encoding="utf-8-sig", newline=""), strict=True)
    elif ext == ".xlsx":
        with ZipFile(upload) as archive:
            if sum(item.file_size for item in archive.infolist()) > 64 * 1024 * 1024:
                raise ValueError("This workbook is too large when expanded.")
        upload.seek(0)
        book = load_workbook(upload, read_only=True, data_only=True, keep_links=False)
        try:
            sheet = book.worksheets[0]
            if (sheet.max_column or 0) > 100:
                raise ValueError("Use at most 100 columns.")
            yield from sheet.iter_rows(values_only=True, max_col=min(sheet.max_column or 100, 100))
        finally:
            book.close()
    else:
        raise ValueError("Choose a UTF-8 CSV or an Excel .xlsx file.")


def import_contacts(upload, source):
    rows = read_rows(upload)
    people = {}
    repeats = 0
    try:
        header = [str(x or "").strip().lower().replace("_", " ") for x in next(rows, ())]
        aliases = {"email address":"email", "full name":"name", "phone number":"phone", "area of interest":"interest"}
        header = [aliases.get(h,h) for h in header]
        if "email" not in header or len(set(filter(None,header))) != len(list(filter(None,header))):
            raise ValueError("Include an email column and use distinct column headings.")
        for number, values in enumerate(rows, 2):
            if number > 50001:
                raise ValueError("Import up to 50,000 rows per file.")
            if not any(x is not None and str(x).strip() for x in values):
                continue
            data = {key:str(value).strip() if value is not None else "" for key,value in zip(header,values)}
            email = data.get("email","").lower()
            try:
                validate_email(email)
            except ValidationError:
                raise ValueError(f"Row {number} needs a valid email address.") from None
            for key,size in (("email",254),("name",100),("phone",64),("institution",160),("location",160),("interest",160)):
                if len(data.get(key,"")) > size:
                    raise ValueError(f"Row {number} exceeds the {size}-character limit for {key}.")
            if email in people:
                repeats += 1
            else:
                people[email] = data
    finally:
        rows.close()
    if not people:
        raise ValueError("The file contains no contacts.")
    created = 0
    with transaction.atomic():
        addresses = sorted(people)
        for offset in range(0, len(addresses), 400):
            batch = addresses[offset:offset + 400]
            def matching_contacts():
                return MailContact.objects.annotate(normalized=Lower("email")).filter(normalized__in=batch)
            existing = set(matching_contacts().values_list("normalized", flat=True))
            additions = [MailContact(email=email, name=people[email].get("name") or email[:100])
                         for email in batch if email not in existing]
            MailContact.objects.bulk_create(additions, ignore_conflicts=True)
            contacts = list(matching_contacts())
            if len(contacts) != len(batch):
                raise ValueError("Conflicting existing contact addresses require review.")
            ContactAcquisition.objects.bulk_create([
                ContactAcquisition(contact=contact, source=source, **{
                    key:people[contact.email.lower()].get(key,"")
                    for key in ("phone","institution","location","interest")
                }) for contact in contacts
            ], ignore_conflicts=True)
            created += len(additions)
    return created, len(people)-created, repeats


@never_cache
@login_required
@require_http_methods(["GET","POST"])
def directory(request):
    actor = mail_actor(request)
    context = workspace_context(request)
    error = ""
    if request.method == "POST":
        upload = request.FILES.get("file")
        source = request.POST.get("source","").strip()
        if not upload or not 0 < len(source) <= 160:
            error = "Choose a file and enter its contact source."
        else:
            try:
                created, matched, repeats = import_contacts(upload, source)
            except (BadZipFile, InvalidFileException, UnicodeError, csv.Error, KeyError, IndexError, OSError, ParseError, DefusedXmlException):
                error = "The file could not be read. Use UTF-8 CSV or an Excel workbook."
            except ValueError as exc:
                error = str(exc)
            else:
                messages.success(request, f"Import complete. {created} new contacts, {matched} existing contacts and {repeats} repeated rows.")
                return redirect("mail-crm")
    q = request.GET.get("q","").strip()[:160]
    source = request.GET.get("source","").strip()[:160]
    stage = request.GET.get("stage","")
    if stage not in STAGES and stage != "stopped":
        stage = ""
    everyone = with_stage(MailContact.objects.all(), actor)
    contacts = everyone.select_related("acquisition").order_by("name","pk")
    if q:
        contacts = contacts.filter(Q(name__icontains=q)|Q(email__icontains=q)|Q(acquisition__source__icontains=q)|Q(acquisition__institution__icontains=q))
    if source:
        contacts = contacts.filter(acquisition__source=source)
    if stage in STAGES:
        contacts = contacts.filter(STAGES[stage][1])
    if stage == "stopped":
        contacts = contacts.filter(opted_out=True)
    counts = everyone.aggregate(n_total=Count("pk"), n_stopped=Count("pk", filter=Q(opted_out=True)),
                                **{"n_"+key: Count("pk", filter=condition) for key, (_, condition) in STAGES.items()})
    stats = ([("All contacts", counts["n_total"], "", "?")] + [(label, counts["n_"+key], "", f"?stage={key}") for key, (label, _) in STAGES.items()]
             + [("Opted out", counts["n_stopped"], "", "?stage=stopped")])
    sources = (ContactAcquisition.objects.values_list("source").annotate(total=Count("pk")).order_by("source"))
    filters = {key: value for key, value in (("q", q), ("source", source), ("stage", stage)) if value}
    page = Paginator(contacts,50).get_page(request.GET.get("page"))
    for contact in page:
        contact.stage = stage_of(contact)
    stages = [(key, label) for key, (label, _) in STAGES.items()] + [("stopped", "Opted out")]
    return render(request, "operations/audience_directory.html", {**context, **crm_page("audience"), "heading":"Audience",
        "intro":"Everyone DigiNorth can write to, whether or not they have an account. Open a person to see how they found DigiNorth and what they have done since.",
        "query":q, "source":source, "stage":stage, "stages":stages, "stage_label":dict(stages).get(stage, ""), "sources":sources,
        "stats":stats, "filtering":bool(filters), "filter_query":urlencode(filters), "error":error, "source_typed":request.POST.get("source",""),
        "show_import":bool(error) or "import" in request.GET or not counts["n_total"], "page":page},status=400 if error else 200)


@never_cache
@login_required
@require_GET
def history(request, pk):
    actor = mail_actor(request)
    contact = get_object_or_404(with_stage(MailContact.objects.select_related("acquisition"), actor),pk=pk)
    intake = ApplicantIntake.objects.select_related("identity","application","approval").filter(email__iexact=contact.email).first() if reviews_applications(actor) else None
    events = []
    acquisition = getattr(contact,"acquisition",None)
    if acquisition:
        events.append((acquisition.imported_at,"Added to contacts",f"From {acquisition.source}"))
    if intake:
        if intake.application_id:
            events.append((intake.application.submitted,"Submitted application",intake.application.reference))
        approval = getattr(intake,"approval",None)
        if approval:
            events.append((approval.approved_at,"Membership approved",f"Approval email: {approval.delivery}"))
        events.extend(intake.activity_events.values_list("at","action","intake__name"))
    deliveries = MailDelivery.objects.filter(email__iexact=contact.email)
    subjects = {}
    for delivery in deliveries.select_related("mail").defer("mail__attachment","mail__body","mail__html"):
        subject = delivery.subject or delivery.mail.subject
        if delivery.sent_at:
            events.append((delivery.sent_at, "Email sent", subject))
        else:
            events.append((delivery.mail.created, f"Email {delivery.get_status_display().lower()}", " · ".join(filter(None, (subject, delivery.reason)))))
        if delivery.provider_id:
            subjects[delivery.provider_id] = delivery.subject or delivery.mail.subject
    for sent in SharedMail.objects.filter(address__iexact=contact.email,folder="sent").exclude(provider_id="").exclude(provider_id__in=subjects).values("created","subject","provider_id"):
        events.append((sent["created"],"Email sent",sent["subject"]))
        subjects[sent["provider_id"]] = sent["subject"]
    for event in ProviderWebhookEvent.objects.filter(provider_id__in=subjects).values("created","event_type","provider_id"):
        events.append((event["created"],PROVIDER_EVENTS.get(event["event_type"]) or "Email "+event["event_type"].removeprefix("email.").replace("_"," "),subjects[event["provider_id"]]))
    campaigns = list(OutreachRecipient.objects.filter(contact=contact).select_related("campaign__mail","delivery","reminder")
                     .defer("campaign__mail__attachment","campaign__mail__body","campaign__mail__html").order_by("-pk"))
    for recipient in campaigns:
        for stamp, label in ((recipient.clicked,"Clicked the email's button"),(recipient.registered,"Registered from a campaign")):
            if stamp:
                events.append((stamp,label,recipient.campaign.mail.subject))
    events.sort(key=lambda item:item[0],reverse=True)
    page = Paginator(events,50).get_page(request.GET.get("page"))
    invited = [r.delivery.sent_at for r in campaigns if r.delivery.sent_at]
    joined = [r.registered for r in campaigns if r.registered]
    took = (min(joined) - min(invited)).days if invited and joined and min(joined) >= min(invited) else None
    return render(request,"operations/audience_history.html",{**workspace_context(request),**crm_page("audience"),"heading":contact.name,
        "contact":contact,"intake":intake,"stage":stage_of(contact),"campaigns":campaigns,"first_campaign":campaigns[-1] if campaigns else None,
        "took":took,
        "history":[(label,detail,at) for at,label,detail in page],"page":page})
