# Source registry and sync audit trail.
import django.db.models.deletion
from django.db import migrations, models
import django.utils.timezone


class Migration(migrations.Migration):
    dependencies = [("opportunities", "0001_initial")]
    operations = [
        migrations.CreateModel(
            name="OpportunitySource",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=180, unique=True)),
                ("feed_url", models.URLField(max_length=1000, unique=True)),
                ("format", models.CharField(choices=[("rss", "RSS / Atom feed")], default="rss", max_length=12)),
                ("default_kind", models.CharField(choices=[("job", "Job"), ("internship", "Internship"), ("scholarship", "Scholarship"), ("grant", "Grant / Funding"), ("hackathon", "Hackathon / Competition"), ("event", "Event"), ("fellowship", "Fellowship"), ("other", "Other")], default="other", max_length=20)),
                ("default_country", models.CharField(default="International", max_length=100)),
                ("is_active", models.BooleanField(default=True)),
                ("trusted_source", models.BooleanField(default=False, help_text="Mark only after manually reviewing the publisher and feed.")),
                ("auto_publish", models.BooleanField(default=False, help_text="Only trusted sources should be allowed to auto-publish.")),
                ("last_fetched_at", models.DateTimeField(blank=True, null=True)),
                ("last_success_at", models.DateTimeField(blank=True, null=True)),
                ("last_error", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("category", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="sources", to="opportunities.category")),
            ],
            options={"ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="SourceSyncLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("started_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("finished_at", models.DateTimeField(blank=True, null=True)),
                ("fetched_count", models.PositiveIntegerField(default=0)),
                ("created_count", models.PositiveIntegerField(default=0)),
                ("updated_count", models.PositiveIntegerField(default=0)),
                ("skipped_count", models.PositiveIntegerField(default=0)),
                ("error", models.TextField(blank=True)),
                ("source", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="sync_logs", to="opportunities.opportunitysource")),
            ],
            options={"ordering": ["-started_at"]},
        ),
    ]
