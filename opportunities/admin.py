from django.contrib import admin
from .models import Application, Bookmark, Category, Opportunity, UserProfile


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
