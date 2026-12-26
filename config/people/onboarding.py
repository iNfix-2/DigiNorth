from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db.models import Exists, OuterRef, Q

from config.accounts.models import Role, RoleAssignment

from . import models as m


STATUSES = ("Not configured", "Not started", "In progress", "Completed")


def valid_email(address):
    try:
        validate_email(address)
    except ValidationError:
        return False
    return True


def profile_progress(profile):
    user = profile.identity.user
    checks = [
        ("First name", bool(user.first_name.strip())),
        ("Last name", bool(user.last_name.strip())),
        ("Registered email", valid_email(profile.identity.email)),
        ("Location", bool(profile.location.strip())),
    ]
    return {"checks": checks, "percent": 100 * sum(done for _, done in checks) // len(checks)}


def filter_status(records, requirements, scope, status):
    if status not in STATUSES:
        return records
    if not requirements or status == "Not configured":
        return records if not requirements and status == "Not configured" else records.none()
    sources = m.Requirement.Source
    account = RoleAssignment.objects.filter(
        identity=OuterRef("identity_id"), scope=scope, role=Role.MEMBER, active=True,
    )
    personal = Q(identity__profile__location__regex=r"\S", identity__user__first_name__regex=r"\S",
                 identity__user__last_name__regex=r"\S")
    if any(item.source == sources.PERSONAL for item in requirements):
        addresses = records.filter(personal).prefetch_related(None).order_by().values_list(
            "identity__email", flat=True,
        ).iterator()
        invalid = [email for email in addresses if not valid_email(email)]
        personal &= ~Q(identity__email__in=invalid)
    automatic = {
        sources.ACCOUNT: Q(Exists(account), identity__user__is_active=True),
        sources.PERSONAL: personal,
        sources.EDUCATION: Q(identity__profile__education__regex=r"\S"),
        sources.INTEREST: Q(identity__profile__interests__regex=r"\S"),
        sources.REVIEW: Q(requirementreview__state=m.RequirementReview.State.COMPLETE),
    }
    any_done, all_required = Q(pk__in=[]), Q(pk__isnull=False)
    for item in requirements:
        condition = automatic.get(item.source)
        if condition is None:
            condition = Q(Exists(m.RequirementCompletion.objects.filter(
                member=OuterRef("pk"), requirement=item, version=item.version,
            )))
        any_done |= condition
        if item.required:
            all_required &= condition
    if status == "Completed":
        return records.filter(all_required)
    return records.exclude(all_required).filter(any_done if status == "In progress" else ~any_done)


def onboarding(member, profile, scope, *, requirements=None, actor=None):
    sources = m.Requirement.Source
    review = getattr(member, "requirementreview", None)
    completions = {row.requirement_id: row for row in member.onboarding_completions.all()} if member else {}
    active = (
        member and profile.identity.user.is_active
        and any(role.role == Role.MEMBER and role.scope == scope and role.active
                for role in profile.identity.assignments.all())
    )
    progress = profile_progress(profile)
    completed = {
        sources.ACCOUNT: bool(active),
        sources.PERSONAL: progress["percent"] == 100,
        sources.EDUCATION: bool(profile.education.strip()),
        sources.INTEREST: bool(profile.interests.strip()),
        sources.REVIEW: bool(review and review.state == m.RequirementReview.State.COMPLETE),
    }
    fields = {sources.PERSONAL: "location", sources.EDUCATION: "education", sources.INTEREST: "interests"}
    if requirements is None:
        requirements = m.Requirement.objects.filter(scope=scope, role=Role.MEMBER)
    updates = [profile.updated, getattr(member, "activated_at", None)]
    steps = []
    for item in requirements:
        completion = completions.get(item.pk)
        done = completed.get(item.source, bool(completion and completion.version == item.version))
        if item.source == sources.ACCOUNT:
            date = getattr(member, "activated_at", None)
        elif item.source == sources.REVIEW:
            date = getattr(review, "updated", None)
        else:
            date = completion.completed_at if completion else None
        updates.append(date if done or item.source == sources.REVIEW else None)
        available = is_available(item)
        if done:
            label = "Complete"
        elif item.source == sources.REVIEW:
            label = review.get_state_display() if review else "Awaiting management"
        elif not available:
            label = "Not open yet"
        else:
            label = {
                Role.MANAGEMENT: "Awaiting management verification",
                Role.AMBASSADOR: "Awaiting assigned ambassador verification",
            }.get(item.method, "Awaiting member")
        steps.append({
            "id": item.pk, "title": item.title, "description": item.description, "done": done,
            "required": item.required, "field": fields.get(item.source), "label": label, "available": available,
            "material": item.material if available else "", "date": date if done else None,
            "can_complete": bool(member and actor and not done and available and item.method == actor.role),
            "version": item.version, "source": item.source,
        })
    required = [step for step in steps if step["required"]]
    score = sum(step["done"] for step in required)
    upcoming = next((step for step in required if not step["done"]), None)
    if not steps:
        state = "Not configured"
    elif not upcoming:
        state = "Completed"
    else:
        state = "In progress" if any(step["done"] for step in steps) else "Not started"
    return {"steps": steps, "percent": 100 * score // len(required) if required else (100 if steps else 0),
            "upcoming": upcoming, "state": state, "profile": progress,
            "updated": max(filter(None, updates), default=None)}


def next_for_member(progress):
    """The first required step the member can do themselves. Other steps wait for the team."""
    return next((step for step in progress["steps"]
                 if step["required"] and not step["done"] and (step["field"] or step["can_complete"])), None)


def is_available(requirement):
    if requirement.source == m.Requirement.Source.GUIDELINES:
        return requirement.method == m.Requirement.Method.MEMBER and bool(requirement.material.strip())
    if requirement.source == m.Requirement.Source.ORIENTATION:
        return requirement.method in m.Requirement.Method.values and bool(requirement.material.strip())
    return True
