from django.urls import path

from . import actions, views

app_name = "operations"
urlpatterns = [
    path("healthz/", views.healthz, name="healthz"),
    path("record/<slug:kind>/<int:pk>/", views.detail, name="detail"),
    path("action/<slug:kind>/<slug:op>/<int:pk>/", actions.action, name="action"),
    path("evidence/<int:pk>/", views.download, name="evidence"),
    path("resource/<int:pk>/download/", views.resource_download, name="resource-download"),
    path("webhooks/resend/", views.resend_webhook, name="resend-webhook"),
    path("notifications/", views.inbox, name="inbox"),
    path("notifications/read-all/", views.mark_notifications_read, name="notifications-read-all"),
    path("account/", views.account, name="account"),
    path("account/notifications/", views.notification_preferences, name="notification-preferences"),
    path("notifications/<int:pk>/", views.notice, name="notice"),
    path("search/", views.search, name="search"),
    path("<slug:module>/", views.index, name="index"),
]

