from django.contrib import admin
from .models import Application, Bookmark, Category, Opportunity, OpportunitySource, SourceSyncLog, UserProfile


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "is_active", "sort_order")
    list_editable = ("is_active", "sort_order")
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ("name",)


@admin.register(Opportunity)
class OpportunityAdmin(admin.ModelAdmin):
    list_display = ("title", "organisation", "kind", "country", "status", "verification", "deadline", "last_checked_at")
    list_filter = ("status", "kind", "category", "country", "verification", "is_remote")
    search_fields = ("title", "organisation", "summary", "source_name", "country")
    readonly_fields = ("created_at", "updated_at")
    date_hierarchy = "created_at"
    list_per_page = 40
    fieldsets = (
        ("Opportunity", {"fields": ("title", "slug", "organisation", "summary", "description", "category", "kind")}),
        ("Location and benefits", {"fields": ("location", "country", "is_remote", "work_mode", "is_paid", "salary_or_benefit", "experience_level")}),
        ("Source and dates", {"fields": ("source_name", "source_url", "application_url", "published_at", "deadline", "last_checked_at")}),
        ("Editorial controls", {"fields": ("status", "verification", "is_featured")}),
        ("Timestamps", {"fields": ("created_at", "updated_at"), "classes": ("collapse",)}),
    )


@admin.register(Bookmark)
class BookmarkAdmin(admin.ModelAdmin):
    list_display = ("user", "opportunity", "created_at")
    search_fields = ("user__username", "opportunity__title")


@admin.register(Application)
class ApplicationAdmin(admin.ModelAdmin):
    list_display = ("user", "opportunity", "status", "updated_at")
    list_filter = ("status",)


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "country", "profile_completed")
    search_fields = ("user__username", "user__email", "headline")


@admin.register(OpportunitySource)
class OpportunitySourceAdmin(admin.ModelAdmin):
    list_display = ("name", "format", "default_country", "is_active", "trusted_source", "auto_publish", "last_success_at")
    list_filter = ("is_active", "trusted_source", "auto_publish", "format", "default_country")
    search_fields = ("name", "feed_url")
    readonly_fields = ("last_fetched_at", "last_success_at", "last_error", "created_at")

    fieldsets = (
        ("Publisher feed", {"fields": ("name", "feed_url", "format", "category", "default_kind", "default_country")}),
        ("Publishing controls", {"fields": ("is_active", "trusted_source", "auto_publish")}),
        ("Sync health", {"fields": ("last_fetched_at", "last_success_at", "last_error", "created_at")}),
    )


@admin.register(SourceSyncLog)
class SourceSyncLogAdmin(admin.ModelAdmin):
    list_display = ("source", "started_at", "finished_at", "has_error", "fetched_count", "created_count", "updated_count", "skipped_count")
    list_filter = ("source",)
    search_fields = ("source__name", "error")
    readonly_fields = ("source", "started_at", "finished_at", "fetched_count", "created_count", "updated_count", "skipped_count", "error")

    @admin.display(boolean=True, description="Failed")
    def has_error(self, obj):
        return bool(obj.error)

    def has_add_permission(self, request):
        return False
    def has_change_permission(self, request, obj=None):
        return False
