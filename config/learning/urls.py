from django.urls import path

from . import views

urlpatterns = [
    path("dashboard/learn/", views.learn, name="learn"),
    path("dashboard/learn/plan/", views.plan, name="learn-plan"),
    path("dashboard/learn/step/<int:pk>/", views.step, name="learn-step"),
    path("dashboard/learn/mentor/", views.ask_mentor, name="learn-ask"),
    path("dashboard/learn/mentoring/", views.mentor, name="learn-mentor"),
    path("dashboard/learn/help/", views.help, name="learn-help"),
    path("dashboard/learn/mentorship/<int:pk>/", views.mentorship, name="learn-mentorship"),
    path("dashboard/learning/", views.staff, name="learning-staff"),
    path("dashboard/learning/step/new/", views.step_edit, name="learning-step-new"),
    path("dashboard/learning/step/<int:pk>/", views.step_edit, name="learning-step-edit"),
]
