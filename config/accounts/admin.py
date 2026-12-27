from django.contrib import admin

from .models import EmailIdentity, RoleAssignment


class ProvisioningAdmin(admin.ModelAdmin):
    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    has_add_permission = has_view_permission
    has_change_permission = has_view_permission
    has_delete_permission = has_view_permission


@admin.register(EmailIdentity)
class EmailIdentityAdmin(ProvisioningAdmin):
    list_display = ("email", "user", "development_only")
    search_fields = ("email", "user__username")
    readonly_fields = ("development_only",)
    raw_id_fields = ("user",)


@admin.register(RoleAssignment)
class RoleAssignmentAdmin(ProvisioningAdmin):
    list_display = ("identity", "scope", "role", "active", "is_default")
    list_filter = ("scope", "role", "active")
    search_fields = ("identity__email",)
    raw_id_fields = ("identity",)
