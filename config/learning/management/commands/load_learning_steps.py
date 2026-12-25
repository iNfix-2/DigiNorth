"""Load drafted learning steps from a JSON file. Report-only unless --save; saved steps are drafts members can't see.

    manage.py load_learning_steps staging/starter_paths.json           # shows what would be added
    manage.py load_learning_steps staging/starter_paths.json --save    # adds them as drafts

A step whose track already has a step with the same title is skipped, so running it twice adds nothing.
"""
import json

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from config.learning.models import LearningStep
from config.learning.services import tracks


class Command(BaseCommand):
    help = "Load drafted learning steps (report-only unless --save)."

    def add_arguments(self, parser):
        parser.add_argument("path")
        parser.add_argument("--save", action="store_true")

    def handle(self, path, save=False, **options):
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        by_name = {track.name: track for track in tracks()}
        missing = [name for name in data["tracks"] if name not in by_name]
        if missing:
            raise CommandError(f"No track named: {', '.join(missing)}")
        added = skipped = 0
        with transaction.atomic():
            for name, steps in data["tracks"].items():
                track = by_name[name]
                have = set(LearningStep.objects.filter(track=track).values_list("title", flat=True))
                start = (LearningStep.objects.filter(track=track).order_by("-position").values_list("position", flat=True).first() or 0)
                for index, row in enumerate(steps, 1):
                    if row["title"] in have:
                        skipped += 1
                        continue
                    if not row["url"].startswith("https://"):
                        raise CommandError(f"Not an https link: {row['url']}")
                    added += 1
                    self.stdout.write(f"  {'add' if save else 'would add'}: {name} · {start + index}. {row['title']}")
                    if save:
                        LearningStep.objects.create(track=track, position=start + index, title=row["title"][:160], why=row["why"][:600],
                                                    resource=row["resource"][:160], url=row["url"][:500], minutes=row.get("minutes", 30),
                                                    practice=row.get("practice", "")[:600], status=LearningStep.Status.DRAFT, source="starter")
        self.stdout.write(f"{'Added' if save else 'Would add'} {added} draft step{'s' if added != 1 else ''}; {skipped} already there."
                          + ("" if save else " Nothing saved: run again with --save."))
