from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

from config.accounts import views as accounts
from config.dashboard.views import dashboard
from config.operations.shared_mail import mailbox
from config.people import intake, portal, approvals
from django.views.generic import TemplateView

urlpatterns = [
    path("community/nethawk-visit/", TemplateView.as_view(template_name="portal/nethawk_gallery.html"), name="nethawk-gallery"),
    path("membership/approved/<uuid:reference>/", approvals.entry, name="approval-entry"),
    path("membership/continue/", approvals.resume, name="approval-resume"),
    path("hub/", include("config.accounts.digimail_urls")),
    path("join/", intake.start, name="portal-home"),
    path("join/apply/", intake.start, name="portal-start"),
    path("join/email/", TemplateView.as_view(template_name="portal/sent.html"), name="intake-sent"),
    path("join/account/<str:token>/", intake.activate, name="intake-activate"),
    path("dashboard/application/", intake.checklist, name="intake-checklist"),
    path("join/apply/<slug:step>/", portal.apply, name="portal-step"),
    path("join/received/", portal.receipt, name="portal-received"),
    path("join/participation/", TemplateView.as_view(template_name="portal/policies.html"), name="portal-policies"),
    path("people/community-applications/", portal.queue, name="portal-queue"),
    path("people/community-applications/activity/<uuid:reference>/", portal.activity_history, name="registration-activity"),
    path("people/community-applications/<int:pk>/", portal.detail, name="portal-detail"),
    path("people/community-applications/<int:pk>/proposal/", portal.attachment, name="portal-attachment"),
    path("", portal.landing, name="index"),
    path("login/", accounts.sign_in, name="login"),
    path("logout/", accounts.sign_out, name="logout"),
    path("dashboard/mail/", mailbox, name="workspace-mail"),
    path("dashboard/", dashboard, name="dashboard"),
    path("dashboard/workspace/", accounts.switch_workspace, name="switch_workspace"),
    path("account/password/", accounts.DigiNorthPasswordChangeView.as_view(), name="password_change"),
    path("people/", include("config.people.urls")),
    path("invitations/", include(("config.people.invitation_urls", "invitations"), namespace="invitations")),
    path("admin/", admin.site.urls),
    path("", include("config.operations.urls")),
]
