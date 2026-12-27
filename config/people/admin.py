from django import forms
from django.contrib import admin

from config.accounts.admin import ProvisioningAdmin

from . import models as m


@admin.register(m.CommunityShowcase)
class ShowcaseAdmin(ProvisioningAdmin):
    list_display = ("title", "published")


class SupportingDocumentForm(forms.ModelForm):
    upload = forms.FileField(help_text="PDF, up to 5 MB. Available only to authorised reviewers.")

    class Meta:
        model = m.ApplicationDocument
        fields = ("application", "title", "upload")

    def clean_upload(self):
        upload = self.cleaned_data["upload"]
        if upload.size > 5 * 1024 * 1024 or upload.read(5) != b"%PDF-":
            raise forms.ValidationError("Select a PDF up to 5 MB.")
        upload.seek(0)
        return upload


@admin.register(m.ApplicationDocument)
class SupportingDocumentAdmin(ProvisioningAdmin):
    form = SupportingDocumentForm
    list_display = ("title", "application", "created")
    raw_id_fields = ("application",)

    def save_model(self, request, obj, form, change):
        obj.data = form.cleaned_data["upload"].read()
        super().save_model(request, obj, form, change)


@admin.register(m.WorkspaceGrant)
class WorkspaceGrantAdmin(ProvisioningAdmin):
    list_display = ("workspace", "capability")
    list_filter = ("capability",)
    raw_id_fields = ("workspace",)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "workspace":
            from config.accounts.models import Role
            kwargs["queryset"] = db_field.remote_field.model.objects.filter(role__in=(Role.MANAGEMENT, Role.AMBASSADOR))
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(m.Requirement)
class RequirementAdmin(ProvisioningAdmin):
    list_display = ("scope", "title", "source", "required", "weight", "position")
    list_filter = ("scope", "required")


@admin.register(m.ProgramReference)
class ProgramReferenceAdmin(ProvisioningAdmin):
    list_display = ("scope", "name", "academy")
    list_filter = ("scope", "academy")

