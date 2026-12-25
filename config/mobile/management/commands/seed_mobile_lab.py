"""Seed only a new, explicitly named SQLite lab. Print one-time test credentials locally."""

import secrets
from datetime import timedelta
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from config.accounts.models import EmailIdentity, Role, RoleAssignment, Scope
from config.engage.models import Opening
from config.learning import services as learning
from config.learning.models import LearningStep
from config.operations import models as m
from config.people.models import Membership, ProgramReference
from config.mobile.models import Studio


class Command(BaseCommand):
    help = "Create isolated synthetic mobile accounts and projects once"

    @transaction.atomic
    def handle(self, **options):
        if (
            not settings.DEBUG
            or settings.DATABASE_BACKEND != "sqlite"
            or settings.SQLITE_PATH.name != "mobile-lab.sqlite3"
            or settings.RESEND_API_KEY
            or settings.DIGIMAIL_LOGIN_ENABLED
            or get_user_model().objects.exists()
        ):
            raise CommandError(
                "Use an empty mobile-lab.sqlite3 with delivery integrations disabled."
            )
        scope = Scope.ECOSYSTEM
        accounts = {}
        for key in ("learner", "mentor", "lead", "reviewer", "manager"):
            email = key + "@mobile.example.test"
            password = secrets.token_urlsafe(14)
            user = get_user_model().objects.create_user(
                username=email,
                email=email,
                first_name=key.title(),
                last_name="Lab",
                password=password,
            )
            identity = EmailIdentity.objects.create(email=email, user=user)
            role = Role.MANAGEMENT if key == "manager" else Role.MEMBER
            accounts[key] = RoleAssignment.objects.create(
                identity=identity, role=role, scope=scope, is_default=True
            )
            if key != "manager":
                Membership.objects.update_or_create(
                    identity=identity, scope=scope, defaults={"status": "active"}
                )
            self.stdout.write(email + " " + password)
        manager, member = accounts["manager"], accounts["learner"]
        program = ProgramReference.objects.create(scope=scope, name="Lab Foundations")
        version = m.ProgramVersion.objects.create(
            program=program, number=1, active=True, objectives="Build and test."
        )
        track = m.Track.objects.create(version=version, name="Web development")
        LearningStep.objects.create(
            track=track,
            position=1,
            title="Make a first page",
            why="Describe your project.",
            practice="Write one page with a heading and a paragraph.",
            resource="HTML",
            url="https://developer.mozilla.org/en-US/docs/Web/HTML",
            status="approved",
        )
        learning.save_plan(member, track, "beginner", "Build an accessible site", 4)
        learning.answer_invite(accounts["mentor"], True, tracks=[track])
        ask = learning.ask_for_mentor(
            member, track=track, goal="Build an accessible website."
        )
        learning.propose(manager, ask, accounts["mentor"])
        m.Task.objects.create(
            scope=scope,
            title="Week 1 problem map",
            assignee=member,
            created_by=manager,
            reviewer=accounts["reviewer"],
            due=timezone.now() + timedelta(days=7),
            status="assigned",
        )
        m.Meeting.objects.create(
            scope=scope,
            created_by=manager,
            title="Open lab",
            purpose="Review a prototype",
            audience="scope",
            starts=timezone.now() + timedelta(days=2),
            ends=timezone.now() + timedelta(days=2, hours=1),
            location="Lab",
        )
        stage = m.ProjectStage.objects.create(
            scope=scope, name="Prototype lab", position=801
        )
        for kind, title, brief in [
            (
                "shuttle",
                "Campus Shuttle",
                "Create a practice timetable with four fictional departures.",
            ),
            (
                "report",
                "Accessibility audit",
                "Report a barrier to access and propose a change.",
            ),
        ]:
            project = m.Project.objects.create(
                title=title,
                objectives=brief,
                scope=scope,
                lead=accounts["lead"],
                stage=stage,
                created_by=manager,
            )
            Studio.objects.create(
                project=project, reviewer=accounts["reviewer"], kind=kind, brief=brief
            )
            Opening.objects.create(
                project=project,
                opened_by=accounts["lead"],
                first_task="Identify the problem.",
            )
