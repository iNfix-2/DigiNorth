from django.urls import path

from . import appointment_views, invitation_views

app_name = "invitations"
urlpatterns = [
    path("appointments/review/<str:token>/", appointment_views.review, name="appointment_review"),
    path("appointments/activate/<str:token>/", appointment_views.activate, name="appointment_activate"),
    path("accept/", invitation_views.accept, name="missing_token"),
    path("accept/<str:token>/", invitation_views.accept, name="accept"),
    path("manage/", invitation_views.history, name="history"),
    path("manage/new/", invitation_views.compose, name="new"),
    path("manage/<int:pk>/edit/", invitation_views.compose, name="edit"),
    path("manage/<int:pk>/<slug:action>/", invitation_views.lifecycle_action, name="action"),
]
