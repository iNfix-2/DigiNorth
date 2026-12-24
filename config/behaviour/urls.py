from django.urls import path

from . import views
from .bi import views as bi

urlpatterns = [
    path("dashboard/behaviour/", views.index, name="behaviour"),
    path("dashboard/behaviour/switch/<slug:key>/", views.switch, name="behaviour-switch"),
    path("dashboard/behaviour/register/new/", views.finding, name="behaviour-finding-new"),
    path("dashboard/behaviour/register/<int:pk>/", views.finding, name="behaviour-finding"),
    path("dashboard/behaviour/reports/<int:pk>/", views.report, name="behaviour-report"),
    # Behavioural Intelligence v2: one page app per destination, its data and its actions.
    path("dashboard/intelligence/", bi.shell, name="bi-home"),
    path("dashboard/intelligence/api/data/", bi.data, name="bi-data"),
    path("dashboard/intelligence/api/export/", bi.export, name="bi-export"),
    path("dashboard/intelligence/api/preview/", bi.preview_state, name="bi-preview"),
    path("dashboard/intelligence/api/ask/", bi.ask, name="bi-ask"),
    path("dashboard/intelligence/api/ask/reset/", bi.ask_reset, name="bi-ask-reset"),
    path("dashboard/intelligence/api/selection/<str:key>/", bi.selection, name="bi-selection"),
    path("dashboard/intelligence/api/do/<slug:what>/", bi.write, name="bi-write"),
    path("dashboard/intelligence/<slug:page>/", bi.shell, name="bi"),
]
