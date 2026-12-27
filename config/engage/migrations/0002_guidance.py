"""Explanations and help for the new pages, in the same tables management already edits on the Guidance page.

Undoing it removes them again, since the pages they explain go too.
"""
from django.db import migrations

PAGES = [
    ("engagement", "", "Engagement",
     "Who comes to DigiNorth, how long they stay, and the emails that bring them back.",
     "See who visited and who has been away\nTurn the reminders, weekly summary and away email on or off\nPreview exactly what one person would get\nRemind people who were approved but never set up their account",
     "See who is away", "/dashboard/engagement/?show=away"),
    ("open-projects", "member", "Projects to join",
     "Projects whose teams are looking for people. Ask to join one that fits your skills and interests.",
     "Read what each project is about and who it needs\nAsk to join, saying what you would bring\nSee the answer here when the lead replies", "", ""),
    ("open-projects", "", "Projects to join",
     "Open a project to new members, say who the team needs and answer requests to join.",
     "Open a project and say who the team is looking for\nSay yes or no to requests\nClose a project to new requests when the team is full", "", ""),
]

ARTICLES = [
    ("How do I join a project?",
     "Open Projects to join from Ideas and projects. Each project there is looking for people.\n"
     "- Read what it is about and who the team needs.\n- Say what you would bring, then choose Ask to join.\n"
     "- The project lead answers on the same page, and you get a notice when they do.",
     "join project team build contribute looking for people request", "open-projects innovation home", "member", True,
     "Projects to join", "/dashboard/projects/join/"),
    ("Why did I get a weekly email from DigiNorth?",
     "Members get one short email on Monday mornings listing their open tasks, meetings in the next two weeks, new posts and projects looking for people.\n"
     "If nothing is waiting for you, you get nothing. Use the link at the bottom of the email to stop it at any time.",
     "weekly email summary newsletter stop unsubscribe monday", "", "member", False, "", ""),
    ("How do I bring members back to DigiNorth?",
     "Open Engagement from Insights.\n- Turn on reminders, the weekly summary and the away email.\n"
     "- Preview what one person would get before turning a kind on.\n- Remind people who were approved but never set up their account.\n"
     "- Open projects to new members so there is always something to join.",
     "engagement visits active members come back return emails reminders away", "engagement insights", "management", False,
     "Engagement", "/dashboard/engagement/"),
]


def fill(apps, schema_editor):
    PageGuide = apps.get_model("guide", "PageGuide")
    HelpArticle = apps.get_model("guide", "HelpArticle")
    for key, role, title, purpose, can_do, next_label, next_url in PAGES:
        PageGuide.objects.get_or_create(key=key, role=role, defaults=dict(title=title, purpose=purpose, can_do=can_do,
                                                                          next_label=next_label, next_url=next_url))
    for order, (title, body, keywords, pages, roles, faq, label, url) in enumerate(ARTICLES, 1):
        HelpArticle.objects.get_or_create(title=title, defaults=dict(body=body, keywords=keywords, pages=pages, roles=roles, faq=faq,
                                                                     link_label=label, link_url=url, order=200 + order * 10))


def empty(apps, schema_editor):
    apps.get_model("guide", "PageGuide").objects.filter(key__in={key for key, *_ in PAGES}).delete()
    apps.get_model("guide", "HelpArticle").objects.filter(title__in=[title for title, *_ in ARTICLES]).delete()


class Migration(migrations.Migration):
    dependencies = [("engage", "0001_initial"), ("guide", "0002_starting_guidance")]
    operations = [migrations.RunPython(fill, empty)]
