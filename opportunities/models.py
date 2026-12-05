from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.text import slugify


class Category(models.Model):
    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=90, unique=True, blank=True)
    description = models.CharField(max_length=220, blank=True)
    icon = models.CharField(max_length=40, default="✦")
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveSmallIntegerField(default=100)

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name_plural = "categories"

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Opportunity(models.Model):
    class Kind(models.TextChoices):
        JOB = "job", "Job"
        INTERNSHIP = "internship", "Internship"
        SCHOLARSHIP = "scholarship", "Scholarship"
        GRANT = "grant", "Grant / Funding"
        HACKATHON = "hackathon", "Hackathon / Competition"
        EVENT = "event", "Event"
        FELLOWSHIP = "fellowship", "Fellowship"
        OTHER = "other", "Other"

    class WorkMode(models.TextChoices):
        ONSITE = "onsite", "On-site"
        HYBRID = "hybrid", "Hybrid"
        REMOTE = "remote", "Remote"
        NOT_APPLICABLE = "na", "Not applicable"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        EXPIRED = "expired", "Expired"
        ARCHIVED = "archived", "Archived"

    class Verification(models.TextChoices):
        UNREVIEWED = "unreviewed", "Not reviewed"
        SOURCE_CHECKED = "source_checked", "Source checked"
        VERIFIED = "verified", "Verified"
        FLAGGED = "flagged", "Flagged for review"

    title = models.CharField(max_length=220)
    slug = models.SlugField(max_length=240, unique=True, blank=True)
    organisation = models.CharField(max_length=180)
    summary = models.CharField(max_length=320)
    description = models.TextField()
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="opportunities")
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.JOB)
    location = models.CharField(max_length=160, blank=True)
    country = models.CharField(max_length=100, default="Zambia")
    is_remote = models.BooleanField(default=False)
    work_mode = models.CharField(max_length=12, choices=WorkMode.choices, default=WorkMode.ONSITE)
    is_paid = models.BooleanField(default=True)
    salary_or_benefit = models.CharField(max_length=140, blank=True)
    experience_level = models.CharField(max_length=100, blank=True)
    source_name = models.CharField(max_length=180)
    source_url = models.URLField(max_length=1000, unique=True)
    application_url = models.URLField(max_length=1000, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    deadline = models.DateTimeField(null=True, blank=True, db_index=True)
    last_checked_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT, db_index=True)
    verification = models.CharField(max_length=20, choices=Verification.choices, default=Verification.UNREVIEWED)
    is_featured = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_featured", "-published_at", "-created_at"]
        indexes = [
            models.Index(fields=["status", "kind", "deadline"], name="opp_status_kind_deadline_idx"),
            models.Index(fields=["country", "status"], name="opp_country_status_idx"),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title)[:220] or "opportunity"
            candidate = base
            number = 2
            while Opportunity.objects.filter(slug=candidate).exclude(pk=self.pk).exists():
                candidate = f"{base}-{number}"
                number += 1
            self.slug = candidate
        if self.deadline and self.deadline <= timezone.now() and self.status == self.Status.PUBLISHED:
            self.status = self.Status.EXPIRED
        super().save(*args, **kwargs)

    @property
    def is_open(self):
        return self.status == self.Status.PUBLISHED and (self.deadline is None or self.deadline > timezone.now())

    def __str__(self):
        return f"{self.title} — {self.organisation}"


class Bookmark(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="opportunity_bookmarks")
    opportunity = models.ForeignKey(Opportunity, on_delete=models.CASCADE, related_name="bookmarks")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "opportunity"], name="unique_user_opportunity_bookmark")]
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user} saved {self.opportunity}"


class Application(models.Model):
    class Status(models.TextChoices):
        INTERESTED = "interested", "Interested"
        PREPARING = "preparing", "Preparing"
        APPLIED = "applied", "Applied"
        INTERVIEW = "interview", "Interview"
        OFFER = "offer", "Offer received"
        REJECTED = "rejected", "Not selected"
        WITHDRAWN = "withdrawn", "Withdrawn"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="opportunity_applications")
    opportunity = models.ForeignKey(Opportunity, on_delete=models.CASCADE, related_name="applications")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.INTERESTED)
    notes = models.TextField(blank=True)
    applied_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "opportunity"], name="unique_user_opportunity_application")]
        ordering = ["-updated_at"]

    def __str__(self):
        return f"{self.user} — {self.opportunity} ({self.get_status_display()})"


class UserProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="career_profile")
    headline = models.CharField(max_length=180, blank=True)
    country = models.CharField(max_length=100, default="Zambia")
    fields_of_interest = models.CharField(max_length=500, blank=True, help_text="Comma-separated interests for now.")
    skills = models.TextField(blank=True)
    education = models.TextField(blank=True)
    experience = models.TextField(blank=True)
    profile_completed = models.BooleanField(default=False)

    def __str__(self):
        return f"Career profile: {self.user}"


class OpportunitySource(models.Model):
    class Format(models.TextChoices):
        RSS = "rss", "RSS / Atom feed"

    name = models.CharField(max_length=180, unique=True)
    feed_url = models.URLField(max_length=1000, unique=True)
    format = models.CharField(max_length=12, choices=Format.choices, default=Format.RSS)
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True, related_name="sources")
    default_kind = models.CharField(max_length=20, choices=Opportunity.Kind.choices, default=Opportunity.Kind.OTHER)
    default_country = models.CharField(max_length=100, default="International")
    is_active = models.BooleanField(default=True)
    trusted_source = models.BooleanField(default=False, help_text="Mark only after manually reviewing the publisher and feed.")
    auto_publish = models.BooleanField(default=False, help_text="Only trusted sources should be allowed to auto-publish.")
    last_fetched_at = models.DateTimeField(null=True, blank=True)
    last_success_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class SourceSyncLog(models.Model):
    source = models.ForeignKey(OpportunitySource, on_delete=models.CASCADE, related_name="sync_logs")
    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)
    fetched_count = models.PositiveIntegerField(default=0)
    created_count = models.PositiveIntegerField(default=0)
    updated_count = models.PositiveIntegerField(default=0)
    skipped_count = models.PositiveIntegerField(default=0)
    error = models.TextField(blank=True)

    class Meta:
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.source.name} sync at {self.started_at:%Y-%m-%d %H:%M}"
