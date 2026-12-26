from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from config.accounts.access import development_accounts_enabled
from config.accounts.models import Role, RoleAssignment, Scope
from config.operations import models as m, policies as p, services as s
from config.people.models import Application, ApplicationStatus, Membership, ProgramReference, WorkspaceGrant


class Command(BaseCommand):
    help = "Seed connected synthetic operations without changing account credentials."

    @transaction.atomic
    def handle(self, *args, **options):
        if not development_accounts_enabled():
            raise CommandError("Enable development accounts in a local database first.")
        roles = RoleAssignment.objects.filter(active=True, identity__development_only=True)
        today = timezone.localdate()
        now = timezone.now()
        for scope in Scope.values:
            actors = {role: roles.filter(scope=scope, role=role, identity__email=f"{role}@diginorth.test").first()
                      for role in Role.values}
            manager = actors[Role.MANAGEMENT]
            if not manager:
                raise CommandError("Run seed_dev_accounts and seed_people_demo first.")
            member, ambassador = actors[Role.MEMBER], actors[Role.AMBASSADOR]
            for grant in p.GRANTS.values():
                WorkspaceGrant.objects.get_or_create(workspace=manager, capability=grant)
            base = {"scope": scope, "demo": True, "created_by": manager}

            def root(model, title, **defaults):
                return model.objects.get_or_create(title=title, **base, defaults=defaults)[0]

            program, _ = ProgramReference.objects.get_or_create(scope=scope, name="Emerging Tech Academy", defaults={"academy": True})
            version, _ = m.ProgramVersion.objects.get_or_create(program=program, demo=True, number=1, defaults={
                "objectives": "Build a practical project and explain its technology choices.", "active": True,
            })
            phase, _ = m.Phase.objects.get_or_create(version=version, position=1, defaults={"name": "Foundations"})
            track, _ = m.Track.objects.get_or_create(version=version, name="Demo project track")
            cohort = root(m.Cohort, "Foundations cohort", version=version, starts=today - timedelta(days=10),
                          ends=today + timedelta(days=35), capacity=20, status="active")
            if ambassador:
                cohort.coordinators.add(ambassador)
            meeting = root(m.Meeting, "Project review session", purpose="Review the prototype and agree next actions.",
                           starts=now - timedelta(days=2), ends=now - timedelta(days=2) + timedelta(hours=1),
                           agenda="Review the prototype\nAgree next actions", summary="Participants agreed to document trade-offs.",
                           audience=m.Meeting.Audience.SCOPE)
            root(m.Meeting, "Cohort check-in", purpose="Discuss upcoming deliverables and blockers.",
                 starts=now + timedelta(days=3), ends=now + timedelta(days=3, hours=1), agenda="Share progress",
                 audience=m.Meeting.Audience.SCOPE)
            if ambassador:
                meeting.coordinators.add(ambassador)
            for participant in (actor for actor in [member, ambassador] if actor):
                registration, _ = m.Registration.objects.get_or_create(meeting=meeting, participant=participant, defaults={"confirmed": True})
                m.Attendance.objects.get_or_create(registration=registration, defaults={"present": True, "actor": manager})
            decision, _ = m.Decision.objects.get_or_create(meeting=meeting, text="Document the prototype decisions.",
                defaults={"actor": manager, "published": True})
            requirement, _ = m.PhaseRequirement.objects.get_or_create(phase=phase, title="Explain a design decision",
                defaults={"instructions": "Submit a brief explanation and evidence.", "weight": 1})
            if member:
                identity = member.identity
                membership = Membership.objects.get(identity=identity, scope=scope)
                application, _ = Application.objects.get_or_create(applicant=identity, program=program, statement="Synthetic operations admission",
                    defaults={"status": ApplicationStatus.ACCEPTED, "submitted": now - timedelta(days=5), "reviewer": manager,
                              "onboarding_requested": now - timedelta(days=4)})
                enrollment, _ = m.Enrollment.objects.get_or_create(cohort=cohort, member=membership,
                    defaults={"track": track, "application": application})
                m.PhaseEnrollment.objects.get_or_create(enrollment=enrollment, phase=phase)
                task = root(m.Task, "Document prototype decisions", instructions="Describe a decision and its trade-offs.",
                            deliverable="One-page design note", assignee=member, reviewer=manager, due=now + timedelta(days=2),
                            meeting=meeting, decision=decision, cohort=cohort, enrollment=enrollment, requirement=requirement,
                            status=m.Task.Status.REVISION)
                submission, _ = m.Submission.objects.get_or_create(task=task, version=1, defaults={"author": member, "notes": "Draft design note."})
                m.WorkReview.objects.get_or_create(submission=submission, status=m.Task.Status.REVISION,
                    defaults={"reviewer": manager, "feedback": "Include the alternatives you considered."})
                root(m.Task, "Summarise the prototype", instructions="Summarise the user journey.", deliverable="Written summary",
                     due=now - timedelta(days=1), assignee=member, reviewer=manager, status=m.Task.Status.APPROVED)
            graduate = roles.filter(scope=scope, role=Role.MEMBER, identity__email="people-demo-aisha@diginorth.test").first()
            if graduate:
                membership = Membership.objects.get(identity=graduate.identity, scope=scope)
                application, _ = Application.objects.get_or_create(
                    applicant=graduate.identity, program=program, statement="Synthetic completed learning example",
                    defaults={"status": ApplicationStatus.ACCEPTED, "submitted": now - timedelta(days=9), "reviewer": manager},
                )
                enrollment, _ = m.Enrollment.objects.get_or_create(cohort=cohort, member=membership,
                    defaults={"track": track, "application": application, "completed": now - timedelta(days=1)})
                entry, _ = m.PhaseEnrollment.objects.get_or_create(enrollment=enrollment, phase=phase,
                    defaults={"approved": now - timedelta(days=1)})
                if entry.approved:
                    work = root(m.Task, "Explain the prototype alternatives", instructions="Compare two designs.",
                        deliverable="Design comparison", assignee=graduate, reviewer=manager, due=now - timedelta(days=2),
                        cohort=cohort, enrollment=enrollment, requirement=requirement, status=m.Task.Status.APPROVED)
                    submission, _ = m.Submission.objects.get_or_create(task=work, version=1,
                        defaults={"author": graduate, "notes": "Compared a static directory and a searchable map."})
                    m.WorkReview.objects.get_or_create(submission=submission, status=m.Task.Status.APPROVED,
                        defaults={"reviewer": manager, "feedback": "Complete comparison with evidence."})
                    m.Progression.objects.get_or_create(phase_enrollment=entry, approved=True,
                        defaults={"reviewer": manager, "reason": "Approved the completed demonstration requirement."})
            if ambassador:
                root(m.Task, "Prepare outreach report", instructions="Describe verified campaign outcomes.",
                     deliverable="Outreach summary", due=now + timedelta(days=3), assignee=ambassador, reviewer=manager,
                     report=True, status=m.Task.Status.PROGRESS)
            stage, _ = m.ProjectStage.objects.get_or_create(scope=scope, demo=True, position=1, defaults={"name": "Prototype"})
            m.ProjectStage.objects.get_or_create(scope=scope, demo=True, position=2, defaults={"name": "Pilot"})
            m.ProjectStage.objects.get_or_create(scope=scope, demo=True, position=3, defaults={"name": "Incubation", "incubation": True})
            m.ProjectStage.objects.get_or_create(scope=scope, demo=True, position=4, defaults={"name": "Completed", "completed": True})
            idea = None
            if member:
                m.Idea.objects.get_or_create(scope=scope, demo=True, created_by=member, title="Peer learning toolkit",
                    defaults={"problem": "Peer-led groups need practical starter material.",
                              "solution": "Build a reusable workshop toolkit.", "submitted": now - timedelta(days=1),
                              "status": m.Idea.Status.SUBMITTED})
                idea, _ = m.Idea.objects.get_or_create(scope=scope, demo=True, created_by=member, title="Campus resource map",
                    defaults={"problem": "Students cannot find shared learning resources.", "solution": "Build a searchable resource map.",
                              "submitted": now - timedelta(days=6), "status": m.Idea.Status.APPROVED})
                m.IdeaReview.objects.get_or_create(idea=idea, decision=m.Idea.Status.APPROVED,
                    defaults={"reviewer": manager, "criteria": "Usefulness and feasibility", "notes": "Approved for a prototype."})
            project = root(m.Project, "Campus resource map", idea=idea, objectives="Prototype a searchable map of shared resources.",
                           stage=stage, lead=member or manager, mentor=ambassador)
            for actor in (member, ambassador):
                if actor:
                    m.ProjectMember.objects.get_or_create(project=project, participant=actor, ended=None, defaults={
                        "responsibility": "Build prototype" if actor == member else "Coordinate pilot feedback",
                    })
            m.Milestone.objects.get_or_create(project=project, title="Prototype review",
                defaults={"owner": member or manager, "due": now + timedelta(days=7), "deliverable": "Clickable prototype"})
            campaign = root(m.Campaign, "Digital skills outreach", objectives="Connect learners with local resources.",
                            audience="Prospective learners", location="Kano", starts=today - timedelta(days=4),
                            ends=today + timedelta(days=20), status="active")
            if ambassador:
                campaign.ambassadors.add(ambassador)
                m.Outreach.objects.get_or_create(campaign=campaign, ambassador=ambassador, title="Campus introduction",
                    defaults={"occurred": now - timedelta(days=1), "notes": "Presented the Academy and answered questions.",
                              "engagements": 12, "verified": True})
                task = m.Task.objects.filter(assignee=ambassador, title="Prepare outreach report", campaign__isnull=True).first()
                if task:
                    task.campaign = campaign
                    task.save(update_fields=["campaign"])
            root(m.Partnership, "Demo Learning Hub", purpose="Coordinate access to learning space.",
                 commitments="Offer a room for the pilot session.", owner=manager)
            for title, kind, body in [
                ("Cohort resources available", m.Publication.Kind.ANNOUNCEMENT, "The shared learning resources are available for this cohort."),
                ("Community prototype showcase", m.Publication.Kind.OPPORTUNITY, "Prepare a short demonstration of your prototype."),
            ]:
                publication = root(m.Publication, title, kind=kind, body=body, audience="all", published=now - timedelta(days=1))
                for actor in (member, ambassador):
                    if actor:
                        s.inform(actor, "publication", publication.pk, f"publication:{publication.pk}", "New community publication")
        self.stdout.write(self.style.SUCCESS("Connected synthetic operations are ready."))

