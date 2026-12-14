from datetime import timedelta
from urllib.parse import urlparse

from django.contrib import admin, messages
from django.db.models import Q
from django.utils import timezone
from django.utils.html import format_html

from .models import (
    Application,
    Bookmark,
    Category,
    Opportunity,
    OpportunitySource,
    SourceSyncLog,
    UserProfile,
)


def _safe_external_url(url):
    if not url:
        return ""
    parsed = urlparse(url)
    if parsed.scheme.lower() in {"http", "https"} and parsed.hostname:
        return url
    return ""


class EditorialQueueFilter(admin.SimpleListFilter):
    title = "editorial queue"
    parameter_name = "queue"

    def lookups(self, request, model_admin):
        return (
            ("awaiting_review", "Drafts awaiting review (open)"),
            ("source_checked", "Source-checked drafts (ready to publish)"),
            ("verified_drafts", "Verified drafts (ready to publish)"),
            ("flagged", "Flagged for review"),
            ("past_deadline_active", "Past deadline (needs expiry)"),
        )

    def queryset(self, request, queryset):
        now = timezone.now()
        value = self.value()
        if value == "awaiting_review":
            return queryset.filter(
                status=Opportunity.Status.DRAFT,
                verification=Opportunity.Verification.UNREVIEWED,
            ).filter(Q(deadline__isnull=True) | Q(deadline__gt=now))
        if value == "source_checked":
            return queryset.filter(
                status=Opportunity.Status.DRAFT,
                verification=Opportunity.Verification.SOURCE_CHECKED,
            ).filter(Q(deadline__isnull=True) | Q(deadline__gt=now))
        if value == "verified_drafts":
            return queryset.filter(
                status=Opportunity.Status.DRAFT,
                verification=Opportunity.Verification.VERIFIED,
            ).filter(Q(deadline__isnull=True) | Q(deadline__gt=now))
        if value == "flagged":
            return queryset.filter(verification=Opportunity.Verification.FLAGGED)
        if value == "past_deadline_active":
            return queryset.filter(
                deadline__isnull=False,
                deadline__lte=now,
                status__in=[Opportunity.Status.DRAFT, Opportunity.Status.PUBLISHED],
            )
        return queryset


class DeadlineFilter(admin.SimpleListFilter):
    title = "deadline window"
    parameter_name = "deadline_window"

    def lookups(self, request, model_admin):
        return (
            ("closing_soon", "Closing within 7 days"),
            ("upcoming", "Future deadline"),
            ("open_ended", "No deadline specified"),
            ("expired", "Past deadline"),
        )

    def queryset(self, request, queryset):
        now = timezone.now()
        value = self.value()
        if value == "closing_soon":
            return queryset.filter(deadline__gt=now, deadline__lte=now + timedelta(days=7))
        if value == "upcoming":
            return queryset.filter(deadline__gt=now)
        if value == "open_ended":
            return queryset.filter(deadline__isnull=True)
        if value == "expired":
            return queryset.filter(deadline__isnull=False, deadline__lte=now)
        return queryset


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "is_active", "sort_order")
    list_editable = ("is_active", "sort_order")
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ("name",)


@admin.register(Opportunity)
class OpportunityAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "organisation",
        "kind",
        "category",
        "location_display",
        "status_badge",
        "verification_badge",
        "deadline_status",
        "source_links",
        "last_checked_at",
    )
    list_filter = (
        EditorialQueueFilter,
        DeadlineFilter,
        "status",
        "verification",
        "kind",
        "category",
        "country",
        "is_remote",
        "is_paid",
        "is_featured",
    )
    search_fields = ("title", "organisation", "summary", "source_name", "country", "location")
    readonly_fields = ("created_at", "updated_at", "source_preview_links")
    date_hierarchy = "created_at"
    list_per_page = 40
    list_select_related = ("category",)
    actions = (
        "mark_source_checked",
        "mark_verified",
        "publish_approved_opportunities",
        "mark_source_checked_and_publish",
        "flag_for_review",
        "expire_past_deadline",
        "archive_selected",
        "return_to_draft",
    )
    fieldsets = (
        ("Opportunity", {"fields": ("title", "slug", "organisation", "summary", "description", "category", "kind")}),
        ("Location and benefits", {"fields": ("location", "country", "is_remote", "work_mode", "is_paid", "salary_or_benefit", "experience_level")}),
        ("Source and dates", {"fields": ("source_name", "source_url", "application_url", "source_preview_links", "published_at", "deadline", "last_checked_at")}),
        ("Editorial controls", {"fields": ("status", "verification", "is_featured")}),
        ("Timestamps", {"fields": ("created_at", "updated_at"), "classes": ("collapse",)}),
    )

    @admin.display(description="Location")
    def location_display(self, obj):
        return obj.display_location

    @admin.display(description="Status", ordering="status")
    def status_badge(self, obj):
        palette = {
            Opportunity.Status.PUBLISHED: ("#ecfdf3", "#027a48"),
            Opportunity.Status.DRAFT: ("#f4f6fb", "#344054"),
            Opportunity.Status.EXPIRED: ("#fef3f2", "#b42318"),
            Opportunity.Status.ARCHIVED: ("#f2f4f7", "#667085"),
        }
        bg, fg = palette.get(obj.status, ("#f2f4f7", "#344054"))
        return format_html(
            '<span style="display:inline-block;padding:2px 8px;border-radius:999px;font-weight:600;font-size:11px;background:{};color:{};">{}</span>',
            bg,
            fg,
            obj.get_status_display(),
        )

    @admin.display(description="Verification", ordering="verification")
    def verification_badge(self, obj):
        palette = {
            Opportunity.Verification.VERIFIED: ("#ecfdf3", "#027a48"),
            Opportunity.Verification.SOURCE_CHECKED: ("#eff4ff", "#175cd3"),
            Opportunity.Verification.UNREVIEWED: ("#fffaeb", "#b54708"),
            Opportunity.Verification.FLAGGED: ("#fef3f2", "#b42318"),
        }
        bg, fg = palette.get(obj.verification, ("#f2f4f7", "#344054"))
        return format_html(
            '<span style="display:inline-block;padding:2px 8px;border-radius:999px;font-weight:600;font-size:11px;background:{};color:{};">{}</span>',
            bg,
            fg,
            obj.get_verification_display(),
        )

    @admin.display(description="Deadline", ordering="deadline")
    def deadline_status(self, obj):
        if not obj.deadline:
            return format_html('<span style="color:#667085;">Open-ended</span>')
        if obj.is_past_deadline:
            return format_html('<span style="color:#b42318;font-weight:600;">Past ({})</span>', obj.deadline.strftime("%Y-%m-%d"))
        if obj.is_closing_soon:
            return format_html('<span style="color:#b54708;font-weight:600;">Soon ({})</span>', obj.deadline.strftime("%Y-%m-%d"))
        return obj.deadline.strftime("%Y-%m-%d")

    @admin.display(description="Links")
    def source_links(self, obj):
        src = _safe_external_url(obj.source_url)
        app = _safe_external_url(obj.application_url)
        if src and app and app != src:
            return format_html(
                '<a href="{}" target="_blank" rel="noopener noreferrer">Source ↗</a> · '
                '<a href="{}" target="_blank" rel="noopener noreferrer">Apply ↗</a>',
                src,
                app,
            )
        if src:
            return format_html('<a href="{}" target="_blank" rel="noopener noreferrer">Inspect ↗</a>', src)
        return "—"

    @admin.display(description="Inspect external URLs")
    def source_preview_links(self, obj):
        src = _safe_external_url(obj.source_url)
        app = _safe_external_url(obj.application_url)
        parts = []
        if src:
            parts.append(format_html('<a href="{}" target="_blank" rel="noopener noreferrer">Open source URL ↗</a>', src))
        if app:
            parts.append(format_html('<a href="{}" target="_blank" rel="noopener noreferrer">Open application URL ↗</a>', app))
        return format_html(" &nbsp;|&nbsp; ".join("{}" for _ in parts), *parts) if parts else "No valid external URLs."

    def save_model(self, request, obj, form, change):
        if obj.status == Opportunity.Status.PUBLISHED and obj.published_at is None:
            obj.published_at = timezone.now()
        if change and "verification" in form.changed_data:
            obj.last_checked_at = timezone.now()
        super().save_model(request, obj, form, change)

    @admin.action(permissions=["change"], description="Mark selected as Source Checked (non-flagged)")
    def mark_source_checked(self, request, queryset):
        now = timezone.now()
        eligible = queryset.exclude(verification=Opportunity.Verification.FLAGGED)
        skipped = queryset.count() - eligible.count()
        updated = eligible.update(
            verification=Opportunity.Verification.SOURCE_CHECKED,
            last_checked_at=now,
            updated_at=now,
        )
        msg = f"Marked {updated} opportunity listing(s) as source checked."
        if skipped:
            msg += f" Skipped {skipped} flagged listing(s)."
        self.message_user(request, msg, level=messages.SUCCESS if updated else messages.WARNING)

    @admin.action(permissions=["change"], description="Mark selected as Verified (reviewed, non-flagged)")
    def mark_verified(self, request, queryset):
        now = timezone.now()
        eligible = queryset.exclude(verification=Opportunity.Verification.FLAGGED).exclude(source_url="")
        skipped = queryset.count() - eligible.count()
        updated = eligible.update(
            verification=Opportunity.Verification.VERIFIED,
            last_checked_at=now,
            updated_at=now,
        )
        msg = f"Marked {updated} opportunity listing(s) as verified."
        if skipped:
            msg += f" Skipped {skipped} flagged or sourceless listing(s)."
        self.message_user(request, msg, level=messages.SUCCESS if updated else messages.WARNING)

    def _publish_queryset(self, request, queryset, *, also_mark_source_checked=False):
        now = timezone.now()
        published = 0
        skipped = 0
        for obj in queryset:
            if (
                obj.verification == Opportunity.Verification.FLAGGED
                or not _safe_external_url(obj.source_url)
                or (obj.application_url and not _safe_external_url(obj.application_url))
                or (obj.deadline and obj.deadline <= now)
            ):
                skipped += 1
                continue
            obj.status = Opportunity.Status.PUBLISHED
            if obj.published_at is None:
                obj.published_at = now
            obj.last_checked_at = now
            if also_mark_source_checked and obj.verification == Opportunity.Verification.UNREVIEWED:
                obj.verification = Opportunity.Verification.SOURCE_CHECKED
            obj.save()
            published += 1
        msg = f"Published {published} valid opportunity listing(s)."
        if skipped:
            msg += f" Skipped {skipped} listing(s) (past deadline, flagged, or missing valid source URL)."
        level = messages.SUCCESS if published and not skipped else (messages.WARNING if skipped else messages.INFO)
        self.message_user(request, msg, level=level)

    @admin.action(permissions=["change"], description="Publish approved opportunities (skips expired/flagged)")
    def publish_approved_opportunities(self, request, queryset):
        self._publish_queryset(request, queryset, also_mark_source_checked=False)

    @admin.action(permissions=["change"], description="Mark source-checked & publish (skips expired/flagged)")
    def mark_source_checked_and_publish(self, request, queryset):
        self._publish_queryset(request, queryset, also_mark_source_checked=True)

    @admin.action(permissions=["change"], description="Flag for review and unpublish to Draft")
    def flag_for_review(self, request, queryset):
        now = timezone.now()
        updated = queryset.update(
            verification=Opportunity.Verification.FLAGGED,
            status=Opportunity.Status.DRAFT,
            last_checked_at=now,
            updated_at=now,
        )
        self.message_user(request, f"Flagged {updated} listing(s) and moved them to Draft.", level=messages.WARNING)

    @admin.action(permissions=["change"], description="Expire past-deadline opportunities")
    def expire_past_deadline(self, request, queryset):
        now = timezone.now()
        eligible = queryset.filter(deadline__isnull=False, deadline__lte=now)
        skipped = queryset.count() - eligible.count()
        updated = eligible.update(status=Opportunity.Status.EXPIRED, updated_at=now)
        msg = f"Marked {updated} past-deadline listing(s) as Expired."
        if skipped:
            msg += f" Skipped {skipped} listing(s) with future or missing deadlines."
        self.message_user(request, msg, level=messages.SUCCESS if updated else messages.WARNING)

    @admin.action(permissions=["change"], description="Archive selected opportunities")
    def archive_selected(self, request, queryset):
        now = timezone.now()
        updated = queryset.update(status=Opportunity.Status.ARCHIVED, updated_at=now)
        self.message_user(request, f"Archived {updated} listing(s).", level=messages.SUCCESS)

    @admin.action(permissions=["change"], description="Return selected opportunities to Draft")
    def return_to_draft(self, request, queryset):
        now = timezone.now()
        updated = queryset.update(status=Opportunity.Status.DRAFT, updated_at=now)
        self.message_user(request, f"Returned {updated} listing(s) to Draft.", level=messages.INFO)


@admin.register(Bookmark)
class BookmarkAdmin(admin.ModelAdmin):
    list_display = ("user", "opportunity", "created_at")
    list_select_related = ("user", "opportunity")
    search_fields = ("user__username", "opportunity__title")


@admin.register(Application)
class ApplicationAdmin(admin.ModelAdmin):
    list_display = ("user", "opportunity", "status", "applied_at", "updated_at")
    list_select_related = ("user", "opportunity")
    list_filter = ("status",)
    search_fields = ("user__username", "opportunity__title", "opportunity__organisation")


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "country", "preferred_work_mode", "profile_completed")
    list_select_related = ("user",)
    list_filter = ("preferred_work_mode", "profile_completed", "country")
    search_fields = ("user__username", "user__email", "headline")


class SourceSyncLogInline(admin.TabularInline):
    model = SourceSyncLog
    extra = 0
    max_num = 10
    can_delete = False
    readonly_fields = ("started_at", "finished_at", "fetched_count", "created_count", "updated_count", "skipped_count", "error")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(OpportunitySource)
class OpportunitySourceAdmin(admin.ModelAdmin):
    list_display = ("name", "format", "default_country", "is_active", "trusted_source", "auto_publish", "last_success_at", "sync_health")
    list_filter = ("is_active", "trusted_source", "auto_publish", "format", "default_country")
    search_fields = ("name", "feed_url")
    readonly_fields = ("last_fetched_at", "last_success_at", "last_error", "created_at")
    inlines = [SourceSyncLogInline]

    fieldsets = (
        ("Publisher feed", {"fields": ("name", "feed_url", "format", "category", "default_kind", "default_country")}),
        ("Publishing controls", {"fields": ("is_active", "trusted_source", "auto_publish")}),
        ("Sync health", {"fields": ("last_fetched_at", "last_success_at", "last_error", "created_at")}),
    )

    @admin.display(description="Health")
    def sync_health(self, obj):
        if obj.last_error:
            return format_html('<span style="color:#b42318;font-weight:600;">Error</span>')
        if obj.last_success_at:
            return format_html('<span style="color:#027a48;font-weight:600;">Healthy</span>')
        return format_html('<span style="color:#667085;">Not synced</span>')


@admin.register(SourceSyncLog)
class SourceSyncLogAdmin(admin.ModelAdmin):
    list_display = ("source", "started_at", "finished_at", "has_error", "fetched_count", "created_count", "updated_count", "skipped_count")
    list_select_related = ("source",)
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
