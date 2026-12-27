import json
import logging
from django.http import JsonResponse, QueryDict
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.db import transaction

from .forms import CommunityRegistrationForm, HackathonIdeaSubmissionForm
from .models import ActivityLog, HackathonIdeaSubmission, CommunityRegistration
from .views import _form_errors, _queue_transactional

logger = logging.getLogger(__name__)


@csrf_exempt
@require_POST
def api_community_register(request):
    """
    API endpoint for Next.js frontend to register new community members.
    Accepts JSON body or POST form data.
    """
    try:
        if request.content_type == 'application/json':
            data = json.loads(request.body.decode('utf-8'))
        else:
            data = request.POST.dict()
    except Exception as e:
        return JsonResponse({
            "success": False,
            "message": "Invalid JSON format."
        }, status=400)

    # Map Next.js payload fields to Django CommunityRegistrationForm requirements
    raw_name = data.get("fullName") or data.get("full_name", "")
    raw_email = data.get("email", "")
    raw_phone = data.get("phone", "")
    raw_state = data.get("state") or data.get("location", "Kaduna")
    raw_skill = data.get("techSkill") or data.get("tech_areas", "Software Engineering")
    is_new = data.get("isNewToTech") == "yes"
    raw_motivation = data.get("motivation") or data.get("goals", "Connect and build with DigiNorth community")

    qdict = QueryDict(mutable=True)
    qdict["full_name"] = raw_name
    qdict["preferred_name"] = raw_name.split()[0] if raw_name else ""
    qdict["email"] = raw_email
    qdict["location"] = raw_state
    qdict["participant_type"] = "Beginner" if is_new else "Experienced"
    qdict["tech_areas"] = raw_skill
    qdict["tools_languages"] = raw_skill
    qdict["tech_experience"] = "Beginner" if is_new else "Intermediate"
    qdict["years_in_tech"] = "0-1 years" if is_new else "2-4 years"
    qdict["goals"] = raw_motivation
    qdict["learning_topics"] = raw_skill
    qdict["teaching_interest"] = "No"
    qdict["reasons_joining"] = "Networking, Building Projects"
    qdict["activities"] = "Workshops, Hackathons"
    qdict["learning_format"] = "Hybrid"
    qdict["contributions"] = "Project Collaboration"
    qdict["hackathon_interest"] = "yes"
    qdict["hackathon_areas"] = raw_skill
    qdict["announcement_consent"] = "on"
    qdict["rules_agreement"] = "on"

    form = CommunityRegistrationForm(qdict)
    if not form.is_valid():
        return JsonResponse({
            "success": False,
            "message": "Please correct the highlighted fields.",
            "errors": _form_errors(form)
        }, status=400)

    registration = form.save()
    
    # Audit log entry
    ActivityLog.objects.create(
        actor=registration.full_name,
        action="Joined the DigiNorth community via Next.js website.",
        icon_type="activity"
    )

    # Queue transactional welcome email
    try:
        _queue_transactional(
            "community_welcome",
            message_type="community_confirmation",
            recipient_email=registration.email,
            recipient_name=registration.full_name,
            subject="Welcome to DigiNorth",
            source_type="community",
            source_object_id=registration.pk,
            idempotency_key=f"community-confirmation/{registration.pk}",
            context={"full_name": registration.full_name, "preferred_name": registration.preferred_name}
        )
    except Exception as err:
        logger.warning(f"Failed to queue welcome email for {registration.email}: {err}")

    member_id = f"DN-COMM-{registration.pk:04d}"

    return JsonResponse({
        "success": True,
        "message": "Registration successful",
        "member_id": member_id,
        "registration_id": registration.pk,
        "data": {
            "fullName": registration.full_name,
            "email": registration.email,
            "phone": raw_phone,
            "member_id": member_id
        }
    }, status=201)


@csrf_exempt
@require_POST
def api_hackathon_submit(request):
    """
    API endpoint for Next.js frontend to submit hackathon project ideas.
    Accepts JSON body or POST form data.
    """
    try:
        if request.content_type == 'application/json':
            data = json.loads(request.body.decode('utf-8'))
        else:
            data = request.POST.dict()
    except Exception as e:
        return JsonResponse({
            "success": False,
            "message": "Invalid JSON format."
        }, status=400)

    submission_type_input = data.get("type", "").lower()
    submission_type = "Team" if submission_type_input == "team" else "Solo"

    raw_name = data.get("fullName") or data.get("full_name", "")
    raw_email = data.get("email", "")
    raw_phone = data.get("phone", "+234 800 000 0000")
    raw_location = data.get("location") or data.get("state", "Kaduna")
    raw_role = data.get("role", "Full Stack Engineer")
    raw_track = data.get("track") or data.get("category", "Artificial Intelligence (AI)")
    raw_title = data.get("ideaTitle") or data.get("idea_title", f"{data.get('teamName', 'Innovators')} Project")
    raw_one_sentence = data.get("oneSentenceDescription") or f"Innovative project in {raw_track}"
    raw_problem = data.get("problemSolved") or "Addressing critical regional challenge in Northern Nigeria."
    raw_solution = data.get("proposedSolution") or "Building scalable tech-enabled solution."

    qdict = QueryDict(mutable=True)
    qdict["full_name"] = raw_name
    qdict["email"] = raw_email
    qdict["phone"] = raw_phone
    qdict["location"] = raw_location
    qdict["submission_type"] = submission_type
    qdict["team_name"] = data.get("teamName", "")
    qdict["roles"] = raw_role
    qdict["experience_level"] = "Intermediate"
    qdict["need_team_members"] = "No"
    qdict["idea_title"] = raw_title
    qdict["one_sentence_description"] = raw_one_sentence
    qdict["problem_solved"] = raw_problem
    qdict["who_experiences_problem"] = "Regional communities and digital ecosystem participants."
    qdict["current_handling"] = "Manual processes or limited digital infrastructure."
    qdict["proposed_solution"] = raw_solution
    qdict["main_features"] = "User interface, data processing pipeline, and reporting dashboard."
    qdict["differentiation"] = "Built specifically for Northern Nigerian context."
    qdict["category"] = raw_track
    qdict["target_beneficiaries"] = "Local builders and enterprise users."
    qdict["impact"] = "High impact on ecosystem growth."
    qdict["top_tasks"] = "Prototype development, UI design, testing."
    qdict["worked_on_before"] = "No"
    qdict["current_stage"] = "Concept"
    qdict["can_attend_full_period"] = "Yes"
    qdict["willing_to_present"] = "Yes"
    qdict["agree_review"] = "on"
    qdict["agree_rules"] = "on"

    # Populate team members lists if team submission
    if submission_type == "Team":
        team_members = data.get("teamMembers") or []
        if isinstance(team_members, list) and team_members:
            names = [m.get("name") or m.get("full_name") or f"Member {i+1}" for i, m in enumerate(team_members)]
            contacts = [m.get("contact") or m.get("role") or "Developer" for m in team_members]
            qdict.setlist("team_member_name", names)
            qdict.setlist("team_member_contact", contacts)
            qdict["team_members"] = "\n".join(f"{n} — {c}" for n, c in zip(names, contacts))
            qdict["team_members_raw"] = json.dumps(team_members)
        else:
            qdict.setlist("team_member_name", [raw_name])
            qdict.setlist("team_member_contact", [raw_role])
            qdict["team_members"] = f"{raw_name} — {raw_role}"

    form = HackathonIdeaSubmissionForm(qdict)
    if not form.is_valid():
        return JsonResponse({
            "success": False,
            "message": "Please correct the highlighted fields.",
            "errors": _form_errors(form)
        }, status=400)

    try:
        with transaction.atomic():
            submission = form.save()
            ActivityLog.objects.create(
                actor=submission.full_name,
                action=f"New Next.js submission received: '{submission.idea_title}' by {submission.team_name or submission.full_name}",
                icon_type="submission"
            )
    except Exception as e:
        logger.exception("Hackathon submission API error")
        return JsonResponse({
            "success": False,
            "message": "Could not process submission. Please try again."
        }, status=500)

    # Queue submission confirmation email
    try:
        _queue_transactional(
            "hackathon_submission_received",
            message_type="hackathon_submission_confirmation",
            recipient_email=submission.email,
            recipient_name=submission.full_name,
            subject="We received your DigiNorth Hackathon idea",
            source_type="submission",
            source_object_id=submission.pk,
            idempotency_key=f"hackathon-submission-confirmation/{submission.pk}",
            context={
                "full_name": submission.full_name,
                "idea_title": submission.idea_title,
                "submission_id": submission.submission_id,
                "submitted_at": submission.created_at.strftime("%B %d, %Y %H:%M UTC")
            }
        )
    except Exception as err:
        logger.warning(f"Failed to queue hackathon confirmation email for {submission.email}: {err}")

    return JsonResponse({
        "success": True,
        "message": "Submission received",
        "submission_id": submission.submission_id,
        "status": submission.status,
        "created_at": submission.created_at.isoformat()
    }, status=201)
