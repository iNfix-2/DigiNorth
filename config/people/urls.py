from django.urls import path

from . import actions, onboarding_views, views

app_name = "people"
urlpatterns = [
    path("", views.index, name="index"),
    path("onboarding/", onboarding_views.monitor, name="onboarding_monitor"),
    path("onboarding/configure/", onboarding_views.configure, name="onboarding_config"),
    path("onboarding/configure/<int:pk>/", onboarding_views.configure, name="onboarding_edit"),
    path("onboarding/configure/new/", onboarding_views.configure, {"pk": 0}, name="onboarding_new"),
    path("onboarding/<int:member_pk>/<int:requirement_pk>/complete/", onboarding_views.complete, name="onboarding_complete"),
    path("photo/", views.photo, name="own_photo"),
    path("member/<int:pk>/photo/", views.photo, name="member_photo"),
    path("member/<int:pk>/", views.member_detail, name="member"),
    path("document/<int:pk>/", views.application_document, name="document"),
    path("record/<slug:kind>/<int:pk>/", views.record_detail, name="record"),
    path("action/<slug:kind>/<int:pk>/", actions.action, name="action"),
]

