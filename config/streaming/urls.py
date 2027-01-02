from django.urls import path

from . import classroom, views

urlpatterns = [
    path("", views.page, name="live-watch"),
    path("studio/", views.page, {"studio": True}, name="live-studio"),
    path("classroom/", classroom.endpoint, name="live-classroom"),
    path("access/", views.access, name="live-access"),
]
