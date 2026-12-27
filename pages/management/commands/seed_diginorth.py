from datetime import date

from django.core.management.base import BaseCommand

from pages.models import Cohort, Event, LeadershipMember, Programme


class Command(BaseCommand):
    help = "Idempotently add the confirmed DigiNorth 2026/2027 programme placeholders."

    def add_arguments(self, parser):
        parser.add_argument("--demo", action="store_true", help="Acknowledge local development/demo use.")

    def handle(self, *args, **options):
        if not options["demo"]:
            self.stderr.write("No data changed. Re-run with --demo for local development.")
            return

        leaders = (
            ("John Okojere", "Ecosystem Lead", "Ecosystem strategy", "images/optimized/leadership-john.webp", "John Okojere, Ecosystem Lead", "Coordinates DigiNorth's connected ecosystem pathways."),
            ("Covenant Iregbeyen", "Technical Lead", "Technology", "images/optimized/covenant.webp", "Covenant Iregbeyen, Technical Lead", "Supports the technical direction of DigiNorth programmes and products."),
            ("Kosisochukwu Ugwubma", "Academy Lead", "Learning and talent development", "images/optimized/leadership-kosi.webp", "Kosisochukwu Ugwubma, Academy Lead", "Guides practical learning pathways for emerging technology talent."),
            ("Abraham Salifu", "Community Lead", "Community building", "", "Abraham Salifu, Community Lead", "Stewards community connection and participation across the ecosystem."),
            ("Ini Esiset", "AI/Data Lead", "AI and data", "images/optimized/leadership-ini.webp", "Ini Esiset, AI/Data Lead", "Guides AI and data activity within the DigiNorth ecosystem."),
        )
        for order, (name, role, area, static_path, alt_text, short_bio) in enumerate(leaders, start=1):
            leader, created = LeadershipMember.objects.get_or_create(full_name=name)
            leader.role = role
            leader.ecosystem_area = area
            leader.display_order = order
            leader.is_featured = True
            leader.is_published = True
            if not leader.portrait and (not leader.portrait_static_path or leader.portrait_static_path.startswith("optimized/")) and static_path:
                leader.portrait_static_path = static_path
            if not leader.portrait_alt_text:
                leader.portrait_alt_text = alt_text
            if not leader.short_bio:
                leader.short_bio = short_bio
            leader.save()

        buildlab, _ = Programme.objects.get_or_create(
            slug="diginorth-buildlab",
            defaults={
                "name": "DigiNorth BuildLab",
                "programme_type": "buildlab",
                "summary": "A project-development and innovation programme for multidisciplinary teams.",
                "status": "planned",
                "applications_open": False,
                "is_published": True,
            },
        )
        Cohort.objects.get_or_create(
            slug="diginorth-buildlab-pioneer-cohort",
            defaults={
                "programme": buildlab,
                "name": "Pioneer Cohort",
                "start_date": date(2026, 8, 21),
                "status": "planned",
                "applications_open": False,
                "is_published": True,
            },
        )
        Event.objects.get_or_create(
            slug="emerging-technologies-hackathon-2026",
            defaults={
                "title": "Emerging Technologies Hackathon 2026",
                "summary": "A DigiNorth hackathon scheduled for October 2026. Detailed programme information will be published when confirmed.",
                "display_date_label": "October 2026",
                "date_is_tba": True,
                "event_type": "Hackathon",
                "format": "hybrid",
                "status": "published",
                "is_published": True,
                "is_featured": True,
            },
        )
        Event.objects.get_or_create(
            slug="diginorth-festival-2027",
            defaults={
                "title": "DigiNorth Festival 2027",
                "summary": "A major technology and innovation event for Northern Nigeria, scheduled for April 2027.",
                "display_date_label": "April 2027",
                "date_is_tba": True,
                "event_type": "Technology and innovation festival",
                "format": "physical",
                "status": "published",
                "is_published": True,
                "is_featured": True,
            },
        )
        self.stdout.write(self.style.SUCCESS("Confirmed DigiNorth placeholders and leadership profiles are ready. Existing biographies and uploaded portraits were preserved."))
