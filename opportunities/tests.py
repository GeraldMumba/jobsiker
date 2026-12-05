from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from .models import Bookmark, Category, Opportunity, OpportunitySource, SourceSyncLog
from .management.commands.sync_opportunity_sources import infer_opportunity_kind, safe_feed_url, upsert_opportunity


class OpportunityDirectoryTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Computer Science")
        self.opportunity = Opportunity.objects.create(
            title="Junior Python Developer", organisation="Example Labs",
            summary="Build useful software with a small team.", description="Role details.",
            category=self.category, kind=Opportunity.Kind.JOB, country="Zambia",
            source_name="Example Labs careers", source_url="https://example.com/careers/python",
            application_url="https://example.com/apply/python",
            deadline=timezone.now() + timedelta(days=14), status=Opportunity.Status.PUBLISHED,
        )

    def test_home_page_loads(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "JobSiker")

    def test_active_listing_appears_in_directory(self):
        response = self.client.get(reverse("opportunity_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Junior Python Developer")

    def test_expired_listing_is_not_publicly_visible(self):
        self.opportunity.deadline = timezone.now() - timedelta(days=1)
        self.opportunity.save()
        response = self.client.get(reverse("opportunity_list"))
        self.assertNotContains(response, "Junior Python Developer")

    def test_search_filters_by_title(self):
        response = self.client.get(reverse("opportunity_list"), {"q": "Python"})
        self.assertContains(response, "Junior Python Developer")
        response = self.client.get(reverse("opportunity_list"), {"q": "Nursing"})
        self.assertNotContains(response, "Junior Python Developer")

    def test_bookmark_requires_login(self):
        response = self.client.post(reverse("toggle_bookmark", args=[self.opportunity.slug]))
        self.assertEqual(response.status_code, 302)

    def test_user_can_save_opportunity(self):
        user = get_user_model().objects.create_user(username="gerald", password="Strong-pass-123")
        self.client.login(username="gerald", password="Strong-pass-123")
        self.client.post(reverse("toggle_bookmark", args=[self.opportunity.slug]))
        self.assertEqual(Bookmark.objects.filter(user=user, opportunity=self.opportunity).count(), 1)

    def test_signup_creates_account_and_profile(self):
        response = self.client.post(reverse("signup"), {
            "username": "newmember",
            "password1": "A-very-strong-test-password-923!",
            "password2": "A-very-strong-test-password-923!",
        })
        self.assertRedirects(response, reverse("dashboard"))
        user = get_user_model().objects.get(username="newmember")
        self.assertTrue(hasattr(user, "career_profile"))

    def test_public_api_lists_open_opportunities(self):
        response = self.client.get("/api/opportunities/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Junior Python Developer")

    def test_public_api_hides_expired_opportunities(self):
        self.opportunity.deadline = timezone.now() - timedelta(days=1)
        self.opportunity.save()
        response = self.client.get("/api/opportunities/")
        self.assertNotContains(response, "Junior Python Developer")


class OpportunitySourceTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Technology")

    def test_mixed_feed_internship_entries_are_classified_as_internships(self):
        entry = {
            "title": "Intern - Data Analysis",
            "summary": "Recruitment Type: Intern. Duty Station: Nairobi.",
        }
        self.assertEqual(
            infer_opportunity_kind(Opportunity.Kind.JOB, entry),
            Opportunity.Kind.INTERNSHIP,
        )

    def test_non_internship_entry_keeps_configured_kind(self):
        entry = {"title": "Data Analyst", "summary": "Full-time position."}
        self.assertEqual(
            infer_opportunity_kind(Opportunity.Kind.JOB, entry),
            Opportunity.Kind.JOB,
        )

    def test_new_source_is_not_trusted_or_auto_published(self):
        source = OpportunitySource.objects.create(
            name="Official careers feed",
            feed_url="https://careers.example.org/feed.xml",
            category=self.category,
        )
        self.assertFalse(source.trusted_source)
        self.assertFalse(source.auto_publish)
        self.assertTrue(source.is_active)

    def test_http_feed_urls_are_rejected(self):
        with self.assertRaisesMessage(ValueError, "public HTTPS URL"):
            safe_feed_url("http://example.org/jobs.xml")

    def test_localhost_feed_urls_are_rejected(self):
        with self.assertRaisesMessage(ValueError, "non-public IP"):
            safe_feed_url("https://localhost/jobs.xml")

    def test_feed_refresh_preserves_manual_publication_and_verification(self):
        opportunity = Opportunity.objects.create(
            title="Reviewed opportunity",
            organisation="Publisher",
            summary="Original summary",
            description="Original details",
            category=self.category,
            source_name="Publisher feed",
            source_url="https://publisher.example.org/opportunity/1",
            status=Opportunity.Status.PUBLISHED,
            verification=Opportunity.Verification.VERIFIED,
        )
        defaults = {
            "title": "Updated opportunity title",
            "organisation": "Publisher",
            "summary": "Updated summary",
            "description": "Updated details",
            "category": self.category,
            "source_name": "Publisher feed",
            "source_url": "https://publisher.example.org/opportunity/1",
            "status": Opportunity.Status.DRAFT,
            "verification": Opportunity.Verification.UNREVIEWED,
        }

        refreshed, created = upsert_opportunity(
            None, "https://publisher.example.org/opportunity/1", defaults
        )

        self.assertFalse(created)
        self.assertEqual(refreshed.pk, opportunity.pk)
        self.assertEqual(refreshed.title, "Updated opportunity title")
        self.assertEqual(refreshed.status, Opportunity.Status.PUBLISHED)
        self.assertEqual(refreshed.verification, Opportunity.Verification.VERIFIED)

    def test_sync_log_tracks_source(self):
        source = OpportunitySource.objects.create(
            name="University opportunities",
            feed_url="https://example.org/feed.xml",
            category=self.category,
        )
        log = SourceSyncLog.objects.create(source=source)
        self.assertEqual(log.source, source)
        self.assertEqual(log.fetched_count, 0)
