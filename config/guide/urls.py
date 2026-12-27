from django.urls import path

from . import views

urlpatterns = [
    path("dashboard/guide/help/", views.help_view, name="guide-help"),
    path("dashboard/guide/event/", views.event, name="guide-event"),
    path("dashboard/guide/report/", views.report, name="guide-report"),
    path("dashboard/guide/draft/", views.draft, name="guide-draft"),
    path("dashboard/guide/", views.manage, name="guide-manage"),
    path("dashboard/guide/<slug:kind>/", views.manage_list, name="guide-manage-list"),
    path("dashboard/guide/<slug:kind>/<int:pk>/", views.manage_list, name="guide-manage-edit"),
]
