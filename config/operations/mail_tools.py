"""What sits beside the shared mailbox: contacts, a calendar, folders and sorting rules."""
from calendar import Calendar
from datetime import date, timedelta

from django import forms
from django.db.models import Count
from django.forms import modelform_factory
from django.utils import timezone

from .models import MailAppointment, MailContact, MailFolder, MailRule
from .templatetags.ui import span


class AppointmentForm(forms.ModelForm):
    class Meta:
        model = MailAppointment
        fields = ("title", "starts", "ends", "location")
        labels = {"title": "What is it?", "starts": "Starts", "ends": "Ends", "location": "Where"}
        widgets = {key: forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M") for key in ("starts", "ends")}

    def clean(self):
        data = super().clean()
        if data.get("starts") and data.get("ends") and data["ends"] <= data["starts"]:
            self.add_error("ends", "Choose an end time after the start.")
        return data


ContactForm = modelform_factory(MailContact, fields=("name", "email"), labels={"name": "Name", "email": "Email address"},
                                error_messages={"email": {"unique": "You already have a contact with this address."}})
FolderForm = modelform_factory(MailFolder, fields=("name",), labels={"name": "Folder name"},
                               error_messages={"name": {"unique": "There is already a folder with this name."}})
RuleForm = modelform_factory(MailRule, fields=("sender", "target"), labels={"sender": "When mail comes from", "target": "Put it in"},
                             error_messages={"sender": {"required": "Enter the sender's email address."}, "target": {"required": "Choose a folder."}})

TOOLS = {"contacts": (MailContact, ContactForm, "name"), "calendar": (MailAppointment, AppointmentForm, "starts"),
         "folders": (MailFolder, FolderForm, "name"), "rules": (MailRule, RuleForm, "sender")}

# Page title, one line about it, what one entry is called, and what to say when there are none.
WORDS = {
    "contacts": ("Contacts", "People you write to. Their addresses come up when you start a message.", "contact", "No contacts yet. Add the first one here."),
    "calendar": ("Mail calendar", "Appointments for the shared mailbox. Team meetings have their own page.", "appointment", "Nothing is coming up."),
    "folders": ("Folders", "Keep messages about the same thing together.", "folder", "You have not made any folders yet."),
    "rules": ("Sorting rules", "Put mail from someone straight into a folder.", "rule", "No rules yet. New mail goes to the inbox."),
}


def entry_rows(tool, entries):
    """Each entry as one line: title, facts, and where it can take you."""
    if tool == "folders":
        from .models import SharedMail
        totals = dict(SharedMail.objects.values_list("folder").annotate(total=Count("pk")).order_by())
    rows = []
    for entry in entries:
        row = {"pk": entry.pk}
        if tool == "contacts":
            row |= {"title": entry.name, "person": True, "facts": [("mail", entry.email)], "write": entry.email}
        elif tool == "calendar":
            row |= {"title": entry.title, "day": entry.starts, "facts": [("clock", span(entry.starts, entry.ends)), ("map-pin", entry.location)]}
        elif tool == "folders":
            total = totals.get(f"f{entry.pk}", 0)
            row |= {"title": entry.name, "icon": "folder", "facts": [("", f"{total} message{'' if total == 1 else 's'}")], "open": f"?folder=f{entry.pk}"}
        else:
            row |= {"title": f"Mail from {entry.sender}", "icon": "sliders-horizontal", "facts": [("folder", f"Goes to {entry.target}")]}
        row["facts"] = [fact for fact in row["facts"] if fact[1]]
        rows.append(row)
    return rows


def calendar_month(value, events):
    """A month of appointments, each on every day it covers."""
    today = timezone.localdate()
    try:
        first = date.fromisoformat(value + "-01")
    except ValueError:
        first = today.replace(day=1)
    if not 1900 <= first.year < 9999:
        first = today.replace(day=1)
    weeks = Calendar().monthdatescalendar(first.year, first.month)
    by_day = {}
    for event in events.filter(starts__date__lte=weeks[-1][-1], ends__date__gte=weeks[0][0]):
        start = max(timezone.localtime(event.starts).date(), weeks[0][0])
        end = min(timezone.localtime(event.ends - timedelta(microseconds=1)).date(), weeks[-1][-1])
        while start <= end:
            by_day.setdefault(start, []).append(event)
            start += timedelta(days=1)
    return {"title": first.strftime("%B %Y"), "today": today, "previous": (first - timedelta(days=1)).strftime("%Y-%m"),
            "next": (first + timedelta(days=32)).strftime("%Y-%m"),
            "weeks": [[(day, day.month == first.month, by_day.get(day, [])) for day in week] for week in weeks]}
