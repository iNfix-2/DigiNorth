from django.contrib import admin

from .models import (
    BlogPost, Cohort, Discipline, Enquiry, Event, EventRegistration, EventSection,
    GalleryImage, JoinSubmission, Milestone, Programme, Project,
    ProjectUpdate, SiteMetric, LeadershipMember, FestivalRegistration,
)


class EventSectionInline(admin.StackedInline):
    model = EventSection
    extra = 0


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("title", "date_label", "format", "status", "is_featured")
    list_filter = ("status", "format", "is_featured", "start_date")
    search_fields = ("title", "location", "summary")
    readonly_fields = ("slug",)
    inlines = (EventSectionInline,)


@admin.register(GalleryImage)
class GalleryImageAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "event", "is_published", "sort_order")
    list_filter = ("category", "is_published")
    search_fields = ("title", "caption", "image_alt")


@admin.register(JoinSubmission)
class JoinSubmissionAdmin(admin.ModelAdmin):
    list_display = ("full_name", "state", "city", "tech_skill", "status", "created_at")
    list_filter = ("status", "state", "is_new_to_tech", "created_at")
    search_fields = ("full_name", "phone", "email", "tech_skill")
    readonly_fields = ("created_at",)


@admin.register(EventRegistration)
class EventRegistrationAdmin(admin.ModelAdmin):
    list_display = ("reference", "event", "full_name", "status", "created_at")
    list_filter = ("event", "status", "created_at")
    search_fields = ("reference", "full_name", "email", "phone")
    readonly_fields = ("reference", "created_at")


@admin.register(BlogPost)
class BlogPostAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "status", "is_featured", "published_at")
    list_filter = ("status", "is_featured", "category", "published_at")
    search_fields = ("title", "excerpt", "body", "tags")
    readonly_fields = ("slug",)


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ("title", "stage", "progress", "is_published", "is_featured", "is_archived")
    list_filter = ("stage", "is_published", "is_featured", "is_archived", "category")
    search_fields = ("title", "summary", "problem_statement", "technologies")
    readonly_fields = ("slug",)


@admin.register(ProjectUpdate)
class ProjectUpdateAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "project", "status", "submitted_at", "published_at")
    list_filter = ("status", "category", "published_at")
    search_fields = ("title", "summary", "work_completed")
    readonly_fields = ("slug", "submitted_at", "created_at")


@admin.register(LeadershipMember)
class LeadershipMemberAdmin(admin.ModelAdmin):
    list_display = ("full_name", "role", "ecosystem_area", "display_order", "is_featured", "is_published", "is_archived")
    list_filter = ("is_featured", "is_published", "is_archived", "ecosystem_area")
    search_fields = ("full_name", "role", "ecosystem_area", "short_bio", "full_bio")
    readonly_fields = ("slug", "created_at", "updated_at")
    fieldsets = (
        ("Profile", {"fields": ("full_name", "slug", "role", "ecosystem_area", "short_bio", "full_bio")}),
        ("Portrait", {"fields": ("portrait", "portrait_static_path", "portrait_alt_text", "portrait_focal_position")}),
        ("Publishing", {"fields": ("display_order", "is_featured", "is_published", "is_archived")}),
        ("Links", {"fields": ("linkedin_url", "website_url")}),
        ("Record", {"fields": ("created_at", "updated_at")}),
    )


@admin.register(Programme)
class ProgrammeAdmin(admin.ModelAdmin):
    list_display = ("name", "programme_type", "status", "applications_open", "is_published")
    list_filter = ("programme_type", "status", "applications_open", "is_published")
    readonly_fields = ("slug",)


@admin.register(Cohort)
class CohortAdmin(admin.ModelAdmin):
    list_display = ("name", "programme", "start_date", "status", "applications_open", "is_published")
    list_filter = ("programme", "status", "applications_open", "is_published")
    readonly_fields = ("slug",)


@admin.register(Milestone)
class MilestoneAdmin(admin.ModelAdmin):
    list_display = ("title", "project", "target_date", "completed_at", "is_public")
    list_filter = ("is_public", "completed_at")


@admin.register(Enquiry)
class EnquiryAdmin(admin.ModelAdmin):
    list_display = ("full_name", "enquiry_type", "organisation", "status", "created_at")
    list_filter = ("enquiry_type", "status", "created_at")
    search_fields = ("full_name", "organisation", "email", "message")
    readonly_fields = ("created_at",)


@admin.register(FestivalRegistration)
class FestivalRegistrationAdmin(admin.ModelAdmin):
    list_display = ("full_name", "email", "phone", "state", "city", "interested_in_hackathon", "status", "email_sent", "created_at")
    list_filter = ("status", "interested_in_hackathon", "email_sent", "state", "created_at")
    search_fields = ("full_name", "email", "phone", "tech_skill")
    readonly_fields = ("created_at",)


admin.site.register((Discipline, SiteMetric))

