# Generated for JobSiker's initial data model.
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(
            name="Category",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=80, unique=True)),
                ("slug", models.SlugField(blank=True, max_length=90, unique=True)),
                ("description", models.CharField(blank=True, max_length=220)),
                ("icon", models.CharField(default="✦", max_length=40)),
                ("is_active", models.BooleanField(default=True)),
                ("sort_order", models.PositiveSmallIntegerField(default=100)),
            ],
            options={"ordering": ["sort_order", "name"], "verbose_name_plural": "categories"},
        ),
        migrations.CreateModel(
            name="UserProfile",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("headline", models.CharField(blank=True, max_length=180)),
                ("country", models.CharField(default="Zambia", max_length=100)),
                ("fields_of_interest", models.CharField(blank=True, help_text="Comma-separated interests for now.", max_length=500)),
                ("skills", models.TextField(blank=True)),
                ("education", models.TextField(blank=True)),
                ("experience", models.TextField(blank=True)),
                ("profile_completed", models.BooleanField(default=False)),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="career_profile", to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.CreateModel(
            name="Opportunity",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=220)),
                ("slug", models.SlugField(blank=True, max_length=240, unique=True)),
                ("organisation", models.CharField(max_length=180)),
                ("summary", models.CharField(max_length=320)),
                ("description", models.TextField()),
                ("kind", models.CharField(choices=[("job", "Job"), ("internship", "Internship"), ("scholarship", "Scholarship"), ("grant", "Grant / Funding"), ("hackathon", "Hackathon / Competition"), ("event", "Event"), ("fellowship", "Fellowship"), ("other", "Other")], default="job", max_length=20)),
                ("location", models.CharField(blank=True, max_length=160)),
                ("country", models.CharField(default="Zambia", max_length=100)),
                ("is_remote", models.BooleanField(default=False)),
                ("work_mode", models.CharField(choices=[("onsite", "On-site"), ("hybrid", "Hybrid"), ("remote", "Remote"), ("na", "Not applicable")], default="onsite", max_length=12)),
                ("is_paid", models.BooleanField(default=True)),
                ("salary_or_benefit", models.CharField(blank=True, max_length=140)),
                ("experience_level", models.CharField(blank=True, max_length=100)),
                ("source_name", models.CharField(max_length=180)),
                ("source_url", models.URLField(max_length=1000, unique=True)),
                ("application_url", models.URLField(blank=True, max_length=1000)),
                ("published_at", models.DateTimeField(blank=True, null=True)),
                ("deadline", models.DateTimeField(blank=True, db_index=True, null=True)),
                ("last_checked_at", models.DateTimeField(blank=True, null=True)),
                ("status", models.CharField(choices=[("draft", "Draft"), ("published", "Published"), ("expired", "Expired"), ("archived", "Archived")], db_index=True, default="draft", max_length=12)),
                ("verification", models.CharField(choices=[("unreviewed", "Not reviewed"), ("source_checked", "Source checked"), ("verified", "Verified"), ("flagged", "Flagged for review")], default="unreviewed", max_length=20)),
                ("is_featured", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("category", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="opportunities", to="opportunities.category")),
            ],
            options={"ordering": ["-is_featured", "-published_at", "-created_at"], "indexes": [models.Index(fields=["status", "kind", "deadline"], name="opportunities_status_9a7c41_idx"), models.Index(fields=["country", "status"], name="opportunities_country_41b5a1_idx")]},
        ),
        migrations.CreateModel(
            name="Bookmark",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("opportunity", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="bookmarks", to="opportunities.opportunity")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="opportunity_bookmarks", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"], "constraints": [models.UniqueConstraint(fields=("user", "opportunity"), name="unique_user_opportunity_bookmark")]},
        ),
        migrations.CreateModel(
            name="Application",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("status", models.CharField(choices=[("interested", "Interested"), ("preparing", "Preparing"), ("applied", "Applied"), ("interview", "Interview"), ("offer", "Offer received"), ("rejected", "Not selected"), ("withdrawn", "Withdrawn")], default="interested", max_length=16)),
                ("notes", models.TextField(blank=True)),
                ("applied_at", models.DateTimeField(blank=True, null=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("opportunity", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="applications", to="opportunities.opportunity")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="opportunity_applications", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-updated_at"], "constraints": [models.UniqueConstraint(fields=("user", "opportunity"), name="unique_user_opportunity_application")]},
        ),
    ]
