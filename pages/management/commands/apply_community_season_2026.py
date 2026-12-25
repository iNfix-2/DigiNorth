from datetime import date

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from pages.models import (
    BlogPost,
    Cohort,
    Discipline,
    Event,
    EventSection,
    Programme,
    ProjectUpdate,
)


class Command(BaseCommand):
    help = "Idempotently apply the approved DigiNorth Community Season 01 launch content for 2026."

    def add_arguments(self, parser):
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Required acknowledgement before production content is created or updated.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if not options["confirm"]:
            self.stderr.write(
                "No data changed. Re-run with --confirm after reviewing the Season 01 content pack."
            )
            return

        community, _ = Programme.objects.update_or_create(
            slug="diginorth-community-season-01",
            defaults={
                "name": "DigiNorth Community Season 01",
                "programme_type": "community",
                "summary": (
                    "A Friday-and-Saturday technology community season connecting beginners, learners, "
                    "builders, mentors, and partners through practical learning, collaboration, problem "
                    "discovery, and visible progress toward the October 2026 mini-hackathon."
                ),
                "methodology": (
                    "Friday focuses on community, exposure, opportunity, peer learning, problem discovery, "
                    "and team alignment. Saturday focuses on practical learning, BuildLab sprints, mentor "
                    "reviews, demonstrations, and evidence-based weekly commitments."
                ),
                "duration": "21 August to October 2026",
                "level": "Explorers, learners, builders, mentors, and partners",
                "format": "Weekly Fridays and Saturdays",
                "status": "active",
                "applications_open": True,
                "is_published": True,
            },
        )

        starter_circle, _ = Programme.objects.update_or_create(
            slug="diginorth-starter-circle",
            defaults={
                "name": "DigiNorth Starter Circle",
                "programme_type": "community",
                "summary": (
                    "A lightweight beginner pathway inside the Community for people who are new to tech or "
                    "cannot currently follow the full Academy timetable."
                ),
                "methodology": (
                    "A six-week bridge covering technology pathways, digital collaboration, problem-solving, "
                    "emerging technology exposure, simple prototyping, teamwork, and presentation. Participants "
                    "can contribute to BuildLab through research, design, testing, documentation, data collection, "
                    "community engagement, and other suitable roles."
                ),
                "duration": "6 weeks",
                "level": "Beginner",
                "format": "Community-based Saturday learning circle",
                "status": "active",
                "applications_open": True,
                "is_published": True,
            },
        )

        academy, _ = Programme.objects.update_or_create(
            slug="emerging-technologies-academy",
            defaults={
                "name": "Emerging Technologies Academy",
                "programme_type": "academy",
                "summary": (
                    "DigiNorth's structured practical learning arm, helping participants develop useful technology "
                    "skills and a direct pathway into Community collaboration and BuildLab projects."
                ),
                "methodology": "Learn, practise, build, demonstrate, and progress into real collaborative work.",
                "duration": "Ongoing cohorts",
                "level": "Structured learning pathways",
                "format": "Practical, project-based learning",
                "status": "active",
                "applications_open": False,
                "is_published": True,
            },
        )

        buildlab, _ = Programme.objects.update_or_create(
            slug="diginorth-buildlab",
            defaults={
                "name": "DigiNorth BuildLab",
                "programme_type": "buildlab",
                "summary": (
                    "A structured innovation environment where multidisciplinary teams turn validated community "
                    "problems into prototypes, test them with real users, and prepare strong projects for demonstration, "
                    "incubation, and pilot opportunities."
                ),
                "methodology": (
                    "Problem intake -> validation -> team formation -> solution design -> prototype -> user testing -> "
                    "demo readiness -> incubation or pilot. Every stage requires evidence before progression."
                ),
                "duration": "August to October 2026 pioneer cycle",
                "level": "Builders and multidisciplinary contributors",
                "format": "Weekly checkpoints plus team build sprints",
                "status": "active",
                "applications_open": True,
                "is_published": True,
            },
        )

        Cohort.objects.update_or_create(
            slug="diginorth-community-season-01-pioneer-members",
            defaults={
                "programme": community,
                "name": "Season 01 Pioneer Members",
                "start_date": date(2026, 8, 21),
                "end_date": None,
                "status": "active",
                "applications_open": True,
                "is_published": True,
            },
        )
        Cohort.objects.update_or_create(
            slug="diginorth-starter-circle-season-01",
            defaults={
                "programme": starter_circle,
                "name": "Season 01 Starter Circle",
                "start_date": date(2026, 8, 22),
                "end_date": None,
                "status": "active",
                "applications_open": True,
                "is_published": True,
            },
        )
        Cohort.objects.update_or_create(
            slug="diginorth-buildlab-pioneer-cohort",
            defaults={
                "programme": buildlab,
                "name": "Pioneer Cohort",
                "start_date": date(2026, 8, 21),
                "end_date": None,
                "status": "active",
                "applications_open": True,
                "is_published": True,
            },
        )

        disciplines = (
            (
                "Software Engineering",
                "Build web, mobile, backend, API, automation, and platform solutions while learning to ship reliable products.",
            ),
            (
                "AI & Data",
                "Explore data, machine learning, artificial intelligence, analytics, and responsible AI applications.",
            ),
            (
                "Cybersecurity & Infrastructure",
                "Learn secure systems, networking, cloud, infrastructure, defensive security, and resilient digital operations.",
            ),
            (
                "Product & Design",
                "Turn user needs into clear product decisions, useful interfaces, prototypes, testing plans, and stronger experiences.",
            ),
            (
                "Research & Emerging Technologies",
                "Investigate new technologies, local problems, user needs, technical feasibility, and opportunities for practical experimentation.",
            ),
        )
        for order, (name, description) in enumerate(disciplines, start=1):
            Discipline.objects.update_or_create(
                name=name,
                defaults={
                    "description": description,
                    "sort_order": order,
                    "is_published": True,
                },
            )

        season_event, _ = Event.objects.update_or_create(
            slug="diginorth-community-season-01",
            defaults={
                "title": "DigiNorth Community Season 01",
                "summary": (
                    "DigiNorth Community begins Friday, 21 August 2026, bringing Explorers, Learners, Builders, "
                    "Mentors, and Partners together every Friday and Saturday to learn, connect, build, and solve."
                ),
                "description": (
                    "Season 01 connects the DigiNorth Community, Emerging Technologies Academy, and BuildLab into one "
                    "progression pathway. Friday sessions focus on community, learning, opportunities, problem discovery, "
                    "and team alignment. Saturday sessions focus on practical learning, BuildLab sprints, mentor reviews, "
                    "demonstrations, and weekly evidence of progress. The season builds toward the October 2026 mini-hackathon."
                ),
                "event_type": "Community programme",
                "start_date": date(2026, 8, 21),
                "end_date": None,
                "display_date_label": "Fridays & Saturdays · from 21 August 2026",
                "date_is_tba": False,
                "location": "",
                "city": "",
                "state": "",
                "format": "physical",
                "status": "published",
                "is_published": True,
                "is_featured": True,
            },
        )

        season_sections = (
            (
                "theme",
                "Learn. Connect. Build. Solve.",
                "The Community is the entry and collaboration layer, the Academy provides structured learning, and BuildLab turns validated problems into working solutions.",
                10,
            ),
            (
                "eligibility",
                "Four participation lanes",
                "Explorer: new to technology. Learner: developing a skill. Builder: ready to contribute to projects. Mentor or Partner: provides expertise, challenges, users, resources, or pilot opportunities. Members can move between lanes as they progress.",
                20,
            ),
            (
                "schedule",
                "Weekly rhythm",
                "Friday: ecosystem updates, learning or industry session, breakout circles, problem and project lightning talks, and commitments. Saturday: beginner clinic, focused learning and BuildLab sprint, mentor review, demonstrations, and weekly progress submission.",
                30,
            ),
            (
                "announcement",
                "Every meeting must create evidence",
                "Useful outputs include learning tasks, research notes, user interviews, designs, prototypes, tests, demonstrations, resolved blockers, and documented project decisions.",
                40,
            ),
        )
        for section_type, heading, body, sort_order in season_sections:
            EventSection.objects.update_or_create(
                event=season_event,
                section_type=section_type,
                heading=heading,
                defaults={
                    "body": body,
                    "sort_order": sort_order,
                    "is_published": True,
                },
            )

        hackathon, _ = Event.objects.update_or_create(
            slug="emerging-technologies-hackathon-2026",
            defaults={
                "title": "DigiNorth Build for the North Mini-Hackathon 2026",
                "summary": (
                    "A three-day October 2026 final build sprint and demonstration for qualified DigiNorth BuildLab teams. "
                    "The exact dates will be published when confirmed."
                ),
                "description": (
                    "The mini-hackathon is the culmination of the Community Season 01 build cycle, not the point where "
                    "teams first start their projects. Teams are expected to arrive with a validated problem, working baseline, "
                    "user evidence, and a focused final sprint backlog."
                ),
                "event_type": "Mini-hackathon",
                "start_date": None,
                "end_date": None,
                "display_date_label": "October 2026 · exact dates to be confirmed",
                "date_is_tba": True,
                "location": "",
                "city": "",
                "state": "",
                "format": "physical",
                "status": "published",
                "is_published": True,
                "is_featured": True,
            },
        )

        hackathon_sections = (
            (
                "theme",
                "Build for the North",
                "Teams will focus on useful, locally relevant problems and demonstrate solutions grounded in real user evidence, feasibility, and measurable value.",
                10,
            ),
            (
                "eligibility",
                "Qualification, not first-day idea generation",
                "Final teams should come through the BuildLab pipeline with a defined problem, target users, validation evidence, team responsibilities, and a prototype baseline. Beginners can contribute through research, design, testing, documentation, storytelling, data collection, and other suitable roles.",
                20,
            ),
            (
                "schedule",
                "Three-day final sprint",
                "Day 1: challenge confirmation, backlog planning, architecture and product review, and opening sprint. Day 2: main build day, mentor checkpoints, testing, documentation, and demo practice. Day 3: final build, verification, presentations, judging, recognition, and incubation decisions. Exact October dates will be confirmed separately.",
                30,
            ),
            (
                "prizes",
                "Recognition without an unapproved cash promise",
                "No cash prize is promised for this pioneer edition. Recognition will focus on BuildLab incubation, mentorship, certificates, visibility, product and technical review, pilot-readiness support, and introductions where approved and available.",
                40,
            ),
            (
                "faq",
                "How projects will be judged",
                "Recommended scoring: problem evidence 20%, prototype functionality and quality 25%, user value and impact 20%, feasibility and sustainability 15%, team execution and use of feedback 10%, and demonstration and communication 10%.",
                50,
            ),
            (
                "announcement",
                "Powered by Nethawk Solutions and Digi02 Tech Systems",
                "DigiNorth is powered by Nethawk Solutions and Digi02 Tech Systems. Supporting organisations should be described accurately and must not be presented as cash sponsors unless that support is formally confirmed.",
                60,
            ),
        )
        for section_type, heading, body, sort_order in hackathon_sections:
            EventSection.objects.update_or_create(
                event=hackathon,
                section_type=section_type,
                heading=heading,
                defaults={
                    "body": body,
                    "sort_order": sort_order,
                    "is_published": True,
                },
            )

        story, _ = BlogPost.objects.update_or_create(
            slug="diginorth-community-season-01-starts-21-august-2026",
            defaults={
                "title": "DigiNorth Community Season 01 Starts 21 August 2026",
                "excerpt": (
                    "A structured Friday-and-Saturday season connecting Community, Academy, and BuildLab and building "
                    "toward an October 2026 mini-hackathon."
                ),
                "body": (
                    "DigiNorth Community Season 01 begins on Friday, 21 August 2026. The season is designed as a connected "
                    "ecosystem journey: discover technology, learn, join a team, validate a problem, build, test, demonstrate, "
                    "and continue into incubation or a pilot where appropriate.\n\n"
                    "The Community meets every Friday and Saturday. Friday is designed for community updates, learning, industry "
                    "exposure, problem discovery, team alignment, and opportunities. Saturday is designed for practical learning, "
                    "the Starter Circle, BuildLab sprints, mentor reviews, demonstrations, and evidence-based weekly progress.\n\n"
                    "Participants can enter as Explorers, Learners, Builders, Mentors, or Partners. Beginners who cannot currently "
                    "follow the full Academy timetable can use the DigiNorth Starter Circle as a lighter bridge into technology and "
                    "meaningful project contribution.\n\n"
                    "BuildLab teams will work from real problems, interview users, define focused solutions, build prototypes, test "
                    "with users, and prepare for an October 2026 three-day mini-hackathon. The hackathon will be a final sprint and "
                    "demonstration, not the first day of project development.\n\n"
                    "The pioneer mini-hackathon will not promise an unconfirmed cash prize. The emphasis is on mentorship, product "
                    "development, recognition, incubation, visibility, and pilot readiness.\n\n"
                    "DigiNorth is powered by Nethawk Solutions and Digi02 Tech Systems."
                ),
                "category": "Community",
                "tags": "DigiNorth, Community, BuildLab, Academy, Hackathon, Northern Nigeria",
                "status": "published",
                "is_published": True,
                "is_featured": True,
                "published_at": timezone.now(),
                "seo_title": "DigiNorth Community Season 01 Begins 21 August 2026",
                "meta_description": (
                    "DigiNorth Community Season 01 connects Community, Academy and BuildLab through weekly learning, building and an October mini-hackathon."
                ),
            },
        )

        update, created = ProjectUpdate.objects.get_or_create(
            slug="community-season-01-roadmap-launch-to-mini-hackathon",
            defaults={
                "title": "Community Season 01 roadmap: launch to mini-hackathon",
                "summary": (
                    "Season 01 now follows a weekly evidence-based pathway from the 21 August Community launch to the October 2026 mini-hackathon."
                ),
                "work_completed": (
                    "Defined the Community, Academy, and BuildLab roles; introduced Explorer, Learner, Builder, and Mentor/Partner lanes; "
                    "set Friday as the community and learning day; set Saturday as the practical learning and build day; and established "
                    "the BuildLab validation-to-incubation pipeline."
                ),
                "learning": (
                    "Attendance alone is not enough to measure ecosystem progress. Weekly evidence should include learning outputs, "
                    "validated problems, user interviews, prototypes, tests, demonstrations, and resolved blockers."
                ),
                "blocker": "The exact October 2026 mini-hackathon dates, venue, and any sponsor-funded benefits remain to be confirmed before publication.",
                "next_step": (
                    "Launch Community Season 01 on 21 August, classify participants, open the Challenge Bank, start the Starter Circle, "
                    "form BuildLab teams, validate problems, and review progress every weekend."
                ),
                "category": "community",
                "programme": community,
                "status": "published",
                "published_at": timezone.now(),
            },
        )
        if not created:
            update.title = "Community Season 01 roadmap: launch to mini-hackathon"
            update.summary = (
                "Season 01 now follows a weekly evidence-based pathway from the 21 August Community launch to the October 2026 mini-hackathon."
            )
            update.work_completed = (
                "Defined the Community, Academy, and BuildLab roles; introduced Explorer, Learner, Builder, and Mentor/Partner lanes; "
                "set Friday as the community and learning day; set Saturday as the practical learning and build day; and established "
                "the BuildLab validation-to-incubation pipeline."
            )
            update.learning = (
                "Attendance alone is not enough to measure ecosystem progress. Weekly evidence should include learning outputs, validated "
                "problems, user interviews, prototypes, tests, demonstrations, and resolved blockers."
            )
            update.blocker = (
                "The exact October 2026 mini-hackathon dates, venue, and any sponsor-funded benefits remain to be confirmed before publication."
            )
            update.next_step = (
                "Launch Community Season 01 on 21 August, classify participants, open the Challenge Bank, start the Starter Circle, "
                "form BuildLab teams, validate problems, and review progress every weekend."
            )
            update.category = "community"
            update.programme = community
            update.status = "published"
            if not update.published_at:
                update.published_at = timezone.now()
            update.save()

        self.stdout.write(
            self.style.SUCCESS(
                "DigiNorth Community Season 01 content is ready: programmes, cohorts, disciplines, events, event sections, story, and public progress update were applied."
            )
        )
