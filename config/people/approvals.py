from django.core import signing
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from config.accounts.models import DigiMailIdentity, EmailIdentity, Role, RoleAssignment, Scope
from .models import ApplicantIntake, Membership, RegistrationApproval

LABELS = {"personal":"Contact and background","interests":"Interests and pathways","skills":"Skills and learning goals",
          "idea":"Your project idea","commitment":"Availability and participation","review":"Review and submit"}
PENDING = "approval_registration"


def progress(row):
    from .portal import steps
    finished = bool(row.application_id)
    sequence = steps({"interests":{"interests":row.application.interests}} if finished else row.draft)
    confirmed = set(sequence if finished else set(row.confirmed).intersection(row.draft))
    step = next((s for s in sequence if s not in confirmed),"review")
    return sequence, len(confirmed.intersection(sequence)), step


@transaction.atomic
def grant(row):
    if not row.identity_id or not RegistrationApproval.objects.filter(intake=row).exists():
        return
    identity = row.identity
    if identity.development_only or not identity.user.is_active or identity.email.casefold()!=row.email.casefold():
        raise ValueError("Registration identity requires review")
    role,_ = RoleAssignment.objects.get_or_create(identity=identity,scope=Scope.ECOSYSTEM,role=Role.MEMBER)
    if not role.active:
        raise ValueError("Inactive membership requires review")
    member,_ = Membership.objects.get_or_create(identity=identity,scope=Scope.ECOSYSTEM)
    Membership.objects.filter(pk=member.pk,activated_at=None).update(activated_at=timezone.now())
    if row.application_id:
        if row.application.member_id not in (None,member.pk):
            raise ValueError("Application linked to another member")
        type(row.application).objects.filter(pk=row.application_id,member=None).update(member=member)


@never_cache
def entry(request, reference):
    row=get_object_or_404(ApplicantIntake,reference=reference,approval__isnull=False)
    request.session[PENDING]=str(row.reference)
    return redirect("approval-resume")


@never_cache
def resume(request):
    row=get_object_or_404(ApplicantIntake,reference=request.session.get(PENDING),approval__isnull=False)
    if not request.user.is_authenticated:
        return redirect("login")
    from .intake import owner_intake
    owned=owner_intake(request.user)
    if not owned or owned.pk!=row.pk:
        return render(request,"accounts/invitation_state.html",{"state":"This is a different account","sign_out":True,
            "message":"Please sign out and use the DigiNorth account associated with this registration."},status=403)
    grant(owned)
    if not DigiMailIdentity.objects.filter(user=request.user).exists() and not request.GET.get("continue"):
        return redirect("hub:digimail-settings")
    request.session.pop(PENDING,None)
    from .intake import settled_member
    if not row.application_id and settled_member(owned):
        return redirect("dashboard")
    return redirect("hub:home") if row.application_id else redirect("portal-step",step=progress(row)[2])


def envelope(row):
    from .intake import invitation_html
    from django.conf import settings
    sequence,done,step=progress(row)
    identity=EmailIdentity.objects.filter(email__iexact=row.email).first()
    from config.behaviour.features import feature
    optional=feature("app_settled")
    action="Open Member Hub" if row.application_id else ("Open my workspace" if optional else "Continue my application")
    body=f"Hello {row.name}, your DigiNorth membership is approved."
    if row.application_id:
        body+=" Your submitted application is saved."
    elif optional:
        body+=f" Your answers so far are saved ({done} of {len(sequence)} sections). You don’t need to finish the form to take part."
    else:
        body+=f" You’ve completed {done} of {len(sequence)} sections. Your next section is {LABELS[step]}."
    path=reverse("approval-entry",args=[row.reference])
    if identity is None:
        token=signing.Signer(salt="applicant-activation").sign_object([str(row.reference),row.invite_version])
        path=reverse("intake-activate",args=[token])
        action="Open Member Hub" if row.application_id else "Activate my account"
        body+=" Your registration details are saved. Activate your DigiNorth account using this private link within seven days. Then connect or create your DigiMail account."
    elif DigiMailIdentity.objects.filter(user=identity.user).exists():
        body+=" Sign in with your linked DigiMail account to continue."
    else:
        body+=" Sign in with your existing DigiNorth account. You can then connect an existing DigiMail account or create one."
    url=settings.PUBLIC_BASE_URL.rstrip("/")+path
    return {"from":"DigiNorth <admin@diginorth.net>","to":[row.email],"reply_to":"admin@diginorth.net",
            "subject":"Your DigiNorth membership is approved","text":body+"\n\n"+action+": "+url,
            "html":invitation_html(body,action,url)}
