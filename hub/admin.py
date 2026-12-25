from django.contrib import admin

from .models import DailyClockIn


@admin.register(DailyClockIn)
class DailyClockInAdmin(admin.ModelAdmin):
    list_display = ("user", "date", "clocked_in_at", "status", "source")
    list_filter = ("date", "status", "source")
    search_fields = ("user__username", "user__email", "user__first_name", "user__last_name")
    readonly_fields = ("created_at",)
    ordering = ("-date", "-clocked_in_at")
