from django.urls import path

from . import manage, team, views

app_name = "brainbreak"

urlpatterns = [
    path("dashboard/brain-break/", views.library, name="library"),
    path("dashboard/brain-break/daily/<str:day>/", views.daily_link, name="daily"),
    path("dashboard/brain-break/week-1/", views.week1, name="week1"),
    path("dashboard/brain-break/teams/", views.projects, name="projects"),
    path("dashboard/brain-break/teams/<int:pk>/join/", views.join, name="join"),
    path("dashboard/brain-break/team-task/<int:pk>/", team.task_page, name="team-task"),
    path("dashboard/brain-break/reminders/", views.preferences, name="preferences"),
    path("dashboard/brain-break/manage/", manage.page, name="manage"),
    path("dashboard/brain-break/api/<slug:game_id>/<int:level>/<int:stage>/<slug:op>/", views.api, name="api"),
    path("dashboard/brain-break/<slug:game_id>/", views.game_page, name="game"),
    path("dashboard/brain-break/<slug:game_id>/<int:level>/<int:stage>/", views.play, name="play"),
]
