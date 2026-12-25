"""Fill the guidance tables with what DigiNorth starts with. Management edits it on the Guidance page afterwards."""
from django.db import migrations

from config.guide import defaults


def fill(apps, schema_editor):
    PageGuide = apps.get_model("guide", "PageGuide")
    Term = apps.get_model("guide", "Term")
    HelpArticle = apps.get_model("guide", "HelpArticle")
    TourStep = apps.get_model("guide", "TourStep")
    Suggestion = apps.get_model("guide", "Suggestion")
    for key, role, title, purpose, can_do, next_label, next_url in defaults.PAGES:
        PageGuide.objects.get_or_create(key=key, role=role, defaults=dict(title=title, purpose=purpose, can_do=can_do,
                                                                          next_label=next_label, next_url=next_url))
    for key, name, meaning in defaults.TERMS:
        Term.objects.get_or_create(key=key, defaults=dict(name=name, meaning=meaning))
    if not HelpArticle.objects.exists():
        for order, (title, body, keywords, pages, roles, faq, label, url) in enumerate(defaults.ARTICLES, 1):
            HelpArticle.objects.create(title=title, body=body, keywords=keywords, pages=pages, roles=roles, faq=faq,
                                       link_label=label, link_url=url, order=order * 10)
    if not TourStep.objects.exists():
        for tour, role, order, target, title, text in defaults.TOURS:
            TourStep.objects.create(tour=tour, role=role, order=order, target=target, title=title, text=text)
    for key, situation, title, detail, label, minutes in defaults.SUGGESTIONS:
        Suggestion.objects.get_or_create(key=key, defaults=dict(situation=situation, title=title, detail=detail, label=label, minutes=minutes))


class Migration(migrations.Migration):
    dependencies = [("guide", "0001_initial")]
    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
