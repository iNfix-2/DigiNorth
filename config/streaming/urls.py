from django.urls import path

from . import views

urlpatterns = [
    path("", views.page, name="live-watch"),
    path("studio/", views.page, {"studio": True}, name="live-studio"),
    path("access/", views.access, name="live-access"),
]
