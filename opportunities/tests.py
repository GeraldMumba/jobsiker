from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from .models import Application, Bookmark, Category, Opportunity, OpportunitySource, SourceSyncLog
from .management.commands.sync_opportunity_sources import (
    Command as SyncOpportunitySourcesCommand,
    infer_opportunity_category, infer_opportunity_kind, is_valid_opportunity_url,
    safe_feed_url, un_feed_date, un_metadata, upsert_opportunity,
)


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


def _mock_stream_response(chunks=b"<feed />", *, status_code=200, headers=None, raise_for_status=None):
    chunk_list = [chunks] if isinstance(chunks, bytes) else list(chunks)

    class _FakeStreamResponse:
        def __init__(self):
            self.status_code = status_code
            self.headers = headers or {}
            self.closed = False
            self.chunks_read = 0

        def raise_for_status(self):
            if raise_for_status is not None:
                raise_for_status()

        def iter_content(self, chunk_size=65536):
            for chunk in chunk_list:
                self.chunks_read += 1
                yield chunk

        def close(self):
            self.closed = True

    return _FakeStreamResponse()


class OpportunitySourceTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Other Opportunities")
        for name in (
            "Internships & Graduate",
            "Computer Science & IT",
            "Business & Finance",
            "Engineering",
            "Public Service & Administration",
            "Law & Governance",
            "Humanitarian & Development",
            "Logistics & Transport",
            "Environment & Sustainability",
            "Security & Safety",
            "Education & Research",
        ):
            Category.objects.create(name=name)

    def test_mixed_feed_internship_entries_are_classified_as_internships(self):
        entry = {
            "title": "Intern - Data Analysis",
            "summary": "Recruitment Type: Intern. Duty Station: Nairobi.",
        }
        self.assertEqual(
            infer_opportunity_kind(Opportunity.Kind.JOB, entry),
            Opportunity.Kind.INTERNSHIP,
        )

    def test_category_classifier_routes_internships_to_internship_category(self):
        entry = {"title": "Intern - Data Analysis", "summary": "Student placement"}
        category = infer_opportunity_category(self.category, entry)
        self.assertEqual(category.name, "Internships & Graduate")

    def test_category_classifier_uses_un_job_family_metadata(self):
        entry = {"title": "Finance and Budget Officer", "summary": "Full-time position"}
        category = infer_opportunity_category(
            self.category, entry, {"Job Family": "Finance"}
        )
        self.assertEqual(category.name, "Business & Finance")

    def test_category_classifier_falls_back_when_signal_is_unclear(self):
        entry = {"title": "Consultant", "summary": "International assignment"}
        category = infer_opportunity_category(self.category, entry)
        self.assertEqual(category, self.category)

    def test_un_feed_metadata_extracts_department_location_level_and_dates(self):
        entry = {
            "summary": (
                "Level : P-4 <br /> Job ID : 287472 <br /> "
                "Job Family : Finance <br /> "
                "Department/Office : Department of Operational Support <br /> "
                "Duty Station : NEW YORK <br /> "
                "Recruitment Type : Position Specific Job Openings <br /> "
                "Posted Date : 11/03/2026 00:00:00 AM (New York time) <br /> "
                "Deadline : 12/18/2026 23:59:59 PM (New York time)"
            )
        }
        metadata = un_metadata(entry)
        self.assertEqual(metadata["Level"], "P-4")
        self.assertEqual(metadata["Department/Office"], "Department of Operational Support")
        self.assertEqual(metadata["Duty Station"], "NEW YORK")
        self.assertEqual(metadata["Posted Date"], "11/03/2026 00:00:00 AM (New York time)")
        self.assertEqual(metadata["Deadline"], "12/18/2026 23:59:59 PM (New York time)")

    def test_category_classifier_maps_un_job_families(self):
        cases = (
            ({"Job Family": "Administration"}, "Public Service & Administration"),
            ({"Job Family": "Legal Affairs"}, "Law & Governance"),
            ({"Job Family": "Humanitarian Affairs"}, "Humanitarian & Development"),
            ({"Job Network": "Logistics, Transportation and Supply Chain"}, "Logistics & Transport"),
            ({"Job Family": "Environmental Affairs"}, "Environment & Sustainability"),
            ({"Job Family": "Security"}, "Security & Safety"),
            ({"Job Network": "Information and Telecommunication Technology"}, "Computer Science & IT"),
            ({"Job Family": "Information Management Systems and Technology"}, "Computer Science & IT"),
            ({"Job Family": "Data Analytics and Management"}, "Computer Science & IT"),
            ({"Job Family": "Social Affairs"}, "Humanitarian & Development"),
            ({"Job Family": "Sustainable Development"}, "Humanitarian & Development"),
            ({"Job Family": "Language"}, "Education & Research"),
            ({"Job Family": "Economic Affairs"}, "Humanitarian & Development"),
            ({"Job Family": "Administration"}, "Public Service & Administration"),
        )
        for metadata, expected_name in cases:
            with self.subTest(metadata=metadata):
                category = infer_opportunity_category(
                    self.category, {"title": "Associate Officer", "summary": ""}, metadata
                )
                self.assertEqual(category.name, expected_name)

    def test_category_classifier_handles_remaining_un_metadata_and_title_signals(self):
        cases = (
            ({"title": "Administrative Officer", "summary": ""}, {"Job Family": "Administration"}, "Public Service & Administration"),
            ({"title": "Senior Administrative Assistant-Limited duration contract", "summary": ""}, {"Job Network": "Legal", "Job Family": "Legal Affairs"}, "Public Service & Administration"),
            ({"title": "Associate Environmental Affairs Officer (temporary)", "summary": ""}, {"Job Network": "Legal", "Job Family": "Legal Affairs"}, "Environment & Sustainability"),
            ({"title": "HUMAN RIGHTS OFFICER/ INVESTIGATOR", "summary": ""}, {"Job Family": "Human Rights Affairs"}, "Law & Governance"),
            ({"title": "Political Affairs Officer", "summary": ""}, {"Job Network": "Political, Peace and Humanitarian", "Job Family": "Political Affairs"}, "Humanitarian & Development"),
            ({"title": "Associate Liaison Officer", "summary": ""}, {"Job Family": "Political Affairs"}, "Humanitarian & Development"),
            ({"title": "Child Protection Officer", "summary": ""}, {"Job Family": "Human Rights Affairs"}, "Humanitarian & Development"),
            ({"title": "Investigator", "summary": ""}, {"Job Family": "Investigation"}, "Security & Safety"),
            ({"title": "DIGITAL FORENSIC INVESTIGATOR", "summary": ""}, {"Job Family": "Investigation"}, "Computer Science & IT"),
            ({"title": "Telecommunications Technician", "summary": ""}, {"Job Network": "Information and Telecommunication Technology", "Job Family": "Telecommunications Technology"}, "Computer Science & IT"),
            ({"title": "Reports Assistant", "summary": ""}, {"Job Family": "Statistics"}, "Education & Research"),
            ({"title": "Asistente de investigación sobre asuntos macroeconómicos, fiscales y de precios", "summary": ""}, {"Job Family": "Economic Affairs"}, "Business & Finance"),
            ({"title": "Sustainable Development Officer", "summary": ""}, {"Job Family": "Sustainable Development"}, "Humanitarian & Development"),
            ({"title": "Field Translator", "summary": ""}, {"Job Family": "Language"}, "Education & Research"),
            ({"title": "Language Assistant (Pashto/Dari)", "summary": ""}, {"Job Family": "Language"}, "Education & Research"),
            ({"title": "Part-Time Language Teachers (English) - Candidate Pool", "summary": ""}, {"Job Family": "Language"}, "Education & Research"),
            ({"title": "Intern", "summary": ""}, {"Recruitment Type": "Intern"}, "Internships & Graduate"),
        )
        for entry, metadata, expected_name in cases:
            with self.subTest(entry=entry, metadata=metadata):
                category = infer_opportunity_category(self.category, entry, metadata)
                self.assertEqual(category.name, expected_name)

    def test_category_classifier_recognises_specific_technology_and_economic_titles(self):
        cases = (
            ({"title": "Data Analyst", "summary": ""}, "Computer Science & IT"),
            ({"title": "Consultant AI Track", "summary": ""}, "Computer Science & IT"),
            ({"title": "Consultancy on Post-Quantum Cryptography", "summary": ""}, "Computer Science & IT"),
            ({"title": "Research Assistant on Macroeconomic and Fiscal Affairs", "summary": ""}, "Business & Finance"),
            ({"title": "Air Operations Assistant", "summary": ""}, "Logistics & Transport"),
            ({"title": "Data Analysis Consultant", "summary": ""}, "Computer Science & IT"),
            ({"title": "Energy Efficiency Specialist", "summary": ""}, "Environment & Sustainability"),
            ({"title": "Consultant AI Track", "summary": "Supports a conference programme."}, "Computer Science & IT"),
            ({"title": "Data Specialist, Data Analysis", "summary": "Data analytics role."}, "Computer Science & IT"),
            ({"title": "Consultant: Consultant on Regional Environmental Assessment, Monitoring and Data Analysis", "summary": ""}, "Environment & Sustainability"),
            ({"title": "Consultant International Trade Specialist", "summary": ""}, "Business & Finance"),
            ({"title": "Associate Programme Officer, Export Quality Management, DECI/SEC", "summary": ""}, "Business & Finance"),
            ({"title": "Charging Infrastructure & Transport Data Consultant", "summary": ""}, "Logistics & Transport"),
            ({"title": "Expert(e) en communication climat et mobilisation des partenaires", "summary": ""}, "Environment & Sustainability"),
        )
        for entry, expected_name in cases:
            with self.subTest(entry=entry):
                category = infer_opportunity_category(self.category, entry)
                self.assertEqual(category.name, expected_name)

    def test_un_metadata_does_not_treat_next_label_as_missing_level_value(self):
        entry = {
            "summary": (
                "Level : Job ID : 288899 Job Network : Management and Administration "
                "Job Family : Human Resources Department/Office : United Nations"
            )
        }
        metadata = un_metadata(entry)
        self.assertNotIn("Level", metadata)
        self.assertEqual(metadata["Job ID"], "288899")
        self.assertEqual(metadata["Job Family"], "Human Resources")

    def test_un_feed_dates_are_timezone_aware_and_use_calendar_dates(self):
        posted = un_feed_date("11/03/2026 00:00:00 AM (New York time)")
        deadline = un_feed_date("12/18/2026 23:59:59 PM (New York time)", end_of_day=True)
        self.assertEqual(posted.strftime("%Y-%m-%d %H:%M:%S"), "2026-11-03 00:00:00")
        self.assertEqual(deadline.strftime("%Y-%m-%d %H:%M:%S"), "2026-12-18 23:59:59")
        self.assertEqual(posted.tzinfo.key, "America/New_York")
        self.assertIsNone(un_feed_date("date unavailable"))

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

    def test_opportunity_links_must_be_well_formed_https_urls(self):
        valid_urls = (
            "https://example.org/jobs/123",
            "https://careers.example.org/apply?id=123",
        )
        invalid_urls = (
            "",
            "http://example.org/jobs/123",
            "https://",
            "https:///jobs/123",
            "https://user:password@example.org/jobs/123",
            "javascript:alert(1)",
        )
        for url in valid_urls:
            with self.subTest(url=url):
                self.assertTrue(is_valid_opportunity_url(url))
        for url in invalid_urls:
            with self.subTest(url=url):
                self.assertFalse(is_valid_opportunity_url(url))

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

        source = OpportunitySource.objects.create(
            name="Publisher feed",
            feed_url="https://publisher.example.org/feed.xml",
            category=self.category,
        )
        refreshed, created, skipped = upsert_opportunity(
            source, "https://publisher.example.org/opportunity/1", defaults
        )

        self.assertFalse(created)
        self.assertFalse(skipped)
        self.assertEqual(refreshed.pk, opportunity.pk)
        self.assertEqual(refreshed.title, "Updated opportunity title")
        self.assertEqual(refreshed.status, Opportunity.Status.PUBLISHED)
        self.assertEqual(refreshed.verification, Opportunity.Verification.VERIFIED)

    def test_duplicate_url_from_another_source_is_skipped_without_overwriting_record(self):
        original = Opportunity.objects.create(
            title="Original listing",
            organisation="Original Publisher",
            summary="Original summary",
            description="Original details",
            category=self.category,
            source_name="Original feed",
            source_url="https://shared.example.org/opportunity/1",
            status=Opportunity.Status.PUBLISHED,
            verification=Opportunity.Verification.VERIFIED,
        )
        second_source = OpportunitySource.objects.create(
            name="Secondary feed",
            feed_url="https://secondary.example.org/feed.xml",
            category=self.category,
        )
        defaults = {
            "title": "Conflicting imported title",
            "organisation": "Different Publisher",
            "summary": "Conflicting summary",
            "description": "Conflicting details",
            "category": self.category,
            "source_name": second_source.name,
            "source_url": "https://shared.example.org/opportunity/1",
            "status": Opportunity.Status.DRAFT,
            "verification": Opportunity.Verification.UNREVIEWED,
        }

        result, created, skipped = upsert_opportunity(
            second_source, original.source_url, defaults
        )

        self.assertEqual(result.pk, original.pk)
        self.assertFalse(created)
        self.assertTrue(skipped)
        original.refresh_from_db()
        self.assertEqual(original.title, "Original listing")
        self.assertEqual(original.organisation, "Original Publisher")
        self.assertEqual(original.summary, "Original summary")
        self.assertEqual(original.source_name, "Original feed")
        self.assertEqual(original.status, Opportunity.Status.PUBLISHED)
        self.assertEqual(original.verification, Opportunity.Verification.VERIFIED)

    def test_sync_continues_after_an_individual_entry_fails(self):
        previous_success = timezone.now() - timedelta(days=1)
        source = OpportunitySource.objects.create(
            name="University opportunities",
            feed_url="https://example.org/feed.xml",
            category=self.category,
            last_success_at=previous_success,
        )
        response = _mock_stream_response(b"<feed />")
        parsed = SimpleNamespace(
            bozo=False,
            entries=[
                {"title": "First listing", "link": "https://example.org/1", "summary": "Details"},
                {"title": "Second listing", "link": "https://example.org/2", "summary": "Details"},
                {"title": "Third listing", "link": "https://example.org/3", "summary": "Details"},
            ],
        )
        with (
            patch("opportunities.management.commands.sync_opportunity_sources.safe_feed_url", return_value=source.feed_url),
            patch("opportunities.management.commands.sync_opportunity_sources.requests.get", return_value=response),
            patch("opportunities.management.commands.sync_opportunity_sources.feedparser.parse", return_value=parsed),
            patch(
                "opportunities.management.commands.sync_opportunity_sources.upsert_opportunity",
                side_effect=[
                    RuntimeError("simulated entry failure"),
                    (object(), True, False),
                    (object(), True, False),
                ],
            ),
        ):
            counts = SyncOpportunitySourcesCommand().sync_source(source)

        log = SourceSyncLog.objects.get(source=source)
        source.refresh_from_db()
        self.assertEqual(counts, {"created": 2, "updated": 0, "skipped": 1})
        self.assertEqual(log.fetched_count, 3)
        self.assertEqual(log.created_count, 2)
        self.assertEqual(log.updated_count, 0)
        self.assertEqual(log.skipped_count, 1)
        self.assertIn("simulated entry failure", log.error)
        self.assertIn("simulated entry failure", source.last_error)
        self.assertEqual(source.last_success_at, previous_success)
        self.assertIsNotNone(log.finished_at)

    def test_feed_level_failure_still_marks_the_sync_as_failed(self):
        previous_success = timezone.now() - timedelta(days=1)
        source = OpportunitySource.objects.create(
            name="University opportunities",
            feed_url="https://example.org/feed.xml",
            category=self.category,
            last_success_at=previous_success,
        )

        def raise_feed_error():
            raise RuntimeError("simulated feed unavailable")

        response = _mock_stream_response(b"", raise_for_status=raise_feed_error)
        with (
            patch("opportunities.management.commands.sync_opportunity_sources.safe_feed_url", return_value=source.feed_url),
            patch("opportunities.management.commands.sync_opportunity_sources.requests.get", return_value=response),
        ):
            counts = SyncOpportunitySourcesCommand().sync_source(source)

        log = SourceSyncLog.objects.get(source=source)
        source.refresh_from_db()
        self.assertEqual(counts, {"created": 0, "updated": 0, "skipped": 0})
        self.assertIn("simulated feed unavailable", log.error)
        self.assertIn("simulated feed unavailable", source.last_error)
        self.assertEqual(source.last_success_at, previous_success)
        self.assertIsNotNone(log.finished_at)

    def test_malformed_feed_without_recoverable_entries_is_a_failed_sync(self):
        previous_success = timezone.now() - timedelta(days=1)
        source = OpportunitySource.objects.create(
            name="University opportunities",
            feed_url="https://example.org/feed.xml",
            category=self.category,
            last_success_at=previous_success,
        )
        response = _mock_stream_response(b"<feed>")
        parsed = SimpleNamespace(
            bozo=True,
            bozo_exception=ValueError("malformed XML with no recoverable entries"),
            entries=[],
        )
        with (
            patch("opportunities.management.commands.sync_opportunity_sources.safe_feed_url", return_value=source.feed_url),
            patch("opportunities.management.commands.sync_opportunity_sources.requests.get", return_value=response),
            patch("opportunities.management.commands.sync_opportunity_sources.feedparser.parse", return_value=parsed),
        ):
            counts = SyncOpportunitySourcesCommand().sync_source(source)

        source.refresh_from_db()
        log = SourceSyncLog.objects.get(source=source)
        self.assertEqual(counts, {"created": 0, "updated": 0, "skipped": 0})
        self.assertEqual(log.fetched_count, 0)
        self.assertIn("malformed XML with no recoverable entries", log.error)
        self.assertEqual(source.last_success_at, previous_success)
        self.assertIn("malformed XML with no recoverable entries", source.last_error)
        self.assertIsNotNone(log.finished_at)

    def test_malformed_feed_with_entries_imports_them_but_does_not_mark_sync_successful(self):
        previous_success = timezone.now() - timedelta(days=1)
        source = OpportunitySource.objects.create(
            name="University opportunities",
            feed_url="https://example.org/feed.xml",
            category=self.category,
            last_success_at=previous_success,
        )
        response = _mock_stream_response(b"<feed>")
        parsed = SimpleNamespace(
            bozo=True,
            bozo_exception=ValueError("malformed XML near closing tag"),
            entries=[
                {"title": "Recovered listing", "link": "https://example.org/recovered", "summary": "Details"},
            ],
        )
        with (
            patch("opportunities.management.commands.sync_opportunity_sources.safe_feed_url", return_value=source.feed_url),
            patch("opportunities.management.commands.sync_opportunity_sources.requests.get", return_value=response),
            patch("opportunities.management.commands.sync_opportunity_sources.feedparser.parse", return_value=parsed),
        ):
            counts = SyncOpportunitySourcesCommand().sync_source(source)

        source.refresh_from_db()
        log = SourceSyncLog.objects.get(source=source)
        self.assertEqual(counts, {"created": 1, "updated": 0, "skipped": 0})
        self.assertTrue(Opportunity.objects.filter(source_url="https://example.org/recovered").exists())
        self.assertEqual(source.last_success_at, previous_success)
        self.assertIn("malformed XML", source.last_error)
        self.assertEqual(log.error, source.last_error)
        self.assertEqual(log.created_count, 1)

    def test_clean_sync_updates_success_timestamp_and_clears_previous_error(self):
        previous_success = timezone.now() - timedelta(days=1)
        source = OpportunitySource.objects.create(
            name="University opportunities",
            feed_url="https://example.org/feed.xml",
            category=self.category,
            last_success_at=previous_success,
            last_error="previous sync error",
        )
        response = _mock_stream_response(b"<feed />")
        parsed = SimpleNamespace(bozo=False, entries=[])
        with (
            patch("opportunities.management.commands.sync_opportunity_sources.safe_feed_url", return_value=source.feed_url),
            patch("opportunities.management.commands.sync_opportunity_sources.requests.get", return_value=response),
            patch("opportunities.management.commands.sync_opportunity_sources.feedparser.parse", return_value=parsed),
        ):
            counts = SyncOpportunitySourcesCommand().sync_source(source)

        source.refresh_from_db()
        log = SourceSyncLog.objects.get(source=source)
        self.assertEqual(counts, {"created": 0, "updated": 0, "skipped": 0})
        self.assertGreater(source.last_success_at, previous_success)
        self.assertEqual(source.last_error, "")
        self.assertEqual(log.error, "")
        self.assertIsNotNone(log.finished_at)


class OpportunityExpiryCommandTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Expiry test category")

    def create_opportunity(self, title, *, status, deadline):
        return Opportunity.objects.create(
            title=title,
            organisation="Example Organisation",
            summary="A test opportunity.",
            description="Test details.",
            category=self.category,
            source_name="Example source",
            source_url=f"https://example.org/{title.lower().replace(' ', '-')}",
            status=status,
            deadline=deadline,
        )

    def test_expiry_command_expires_only_published_listings_with_past_deadlines(self):
        from django.core.management import call_command
        from io import StringIO

        past_deadline = timezone.now() - timedelta(days=1)
        future_deadline = timezone.now() + timedelta(days=1)
        # Create while the deadline is still in the future, then move it
        # into the past directly to simulate a listing that aged out after save.
        expired_candidate = self.create_opportunity(
            "Past published listing",
            status=Opportunity.Status.PUBLISHED,
            deadline=future_deadline,
        )
        Opportunity.objects.filter(pk=expired_candidate.pk).update(deadline=past_deadline)
        future_listing = self.create_opportunity(
            "Future published listing",
            status=Opportunity.Status.PUBLISHED,
            deadline=future_deadline,
        )
        no_deadline_listing = self.create_opportunity(
            "Open ended published listing",
            status=Opportunity.Status.PUBLISHED,
            deadline=None,
        )
        draft_listing = self.create_opportunity(
            "Past draft listing",
            status=Opportunity.Status.DRAFT,
            deadline=past_deadline,
        )

        output = StringIO()
        call_command("expire_opportunities", stdout=output)

        expired_candidate.refresh_from_db()
        future_listing.refresh_from_db()
        no_deadline_listing.refresh_from_db()
        draft_listing.refresh_from_db()

        self.assertEqual(expired_candidate.status, Opportunity.Status.EXPIRED)
        self.assertEqual(future_listing.status, Opportunity.Status.PUBLISHED)
        self.assertEqual(no_deadline_listing.status, Opportunity.Status.PUBLISHED)
        self.assertEqual(draft_listing.status, Opportunity.Status.DRAFT)
        self.assertIn("Expired 1 opportunity listing(s).", output.getvalue())

    def test_expiry_command_is_safe_to_run_repeatedly(self):
        from django.core.management import call_command
        from io import StringIO

        self.create_opportunity(
            "Already expired listing",
            status=Opportunity.Status.EXPIRED,
            deadline=timezone.now() - timedelta(days=1),
        )

        output = StringIO()
        call_command("expire_opportunities", stdout=output)

        self.assertIn("Expired 0 opportunity listing(s).", output.getvalue())



class ApplicationTrackingTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Application test category")
        self.opportunity = Opportunity.objects.create(
            title="Graduate Software Developer",
            organisation="Example Labs",
            summary="A graduate software role.",
            description="Role details.",
            category=self.category,
            source_name="Example Labs",
            source_url="https://example.org/jobs/graduate-developer",
            status=Opportunity.Status.PUBLISHED,
            deadline=timezone.now() + timedelta(days=14),
        )
        self.user = get_user_model().objects.create_user(
            username="applicant",
            password="Strong-pass-123",
        )

    def test_application_tracking_requires_login(self):
        response = self.client.post(
            reverse("track_application", args=[self.opportunity.slug])
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Application.objects.exists())

    def test_tracking_an_opportunity_creates_one_application(self):
        self.client.login(username="applicant", password="Strong-pass-123")
        response = self.client.post(
            reverse("track_application", args=[self.opportunity.slug])
        )
        self.assertRedirects(response, reverse("application_list"))
        application = Application.objects.get(user=self.user, opportunity=self.opportunity)
        self.assertEqual(application.status, Application.Status.INTERESTED)
        self.assertIsNone(application.applied_at)

    def test_tracking_the_same_opportunity_twice_does_not_duplicate_application(self):
        self.client.login(username="applicant", password="Strong-pass-123")
        url = reverse("track_application", args=[self.opportunity.slug])
        self.client.post(url)
        self.client.post(url)
        self.assertEqual(
            Application.objects.filter(user=self.user, opportunity=self.opportunity).count(),
            1,
        )

    def test_application_status_update_sets_applied_timestamp(self):
        application = Application.objects.create(
            user=self.user,
            opportunity=self.opportunity,
            status=Application.Status.PREPARING,
        )
        self.client.login(username="applicant", password="Strong-pass-123")
        response = self.client.post(
            reverse("update_application", args=[application.pk]),
            {"status": Application.Status.APPLIED, "notes": "Submitted my application."},
        )
        self.assertRedirects(response, reverse("application_list"))
        application.refresh_from_db()
        self.assertEqual(application.status, Application.Status.APPLIED)
        self.assertEqual(application.notes, "Submitted my application.")
        self.assertIsNotNone(application.applied_at)

    def test_user_cannot_update_another_users_application(self):
        other_user = get_user_model().objects.create_user(
            username="another-applicant",
            password="Strong-pass-456",
        )
        application = Application.objects.create(
            user=other_user,
            opportunity=self.opportunity,
        )
        self.client.login(username="applicant", password="Strong-pass-123")
        response = self.client.post(
            reverse("update_application", args=[application.pk]),
            {"status": Application.Status.APPLIED, "notes": "Not mine."},
        )
        self.assertEqual(response.status_code, 404)
        application.refresh_from_db()
        self.assertEqual(application.status, Application.Status.INTERESTED)
        self.assertEqual(application.notes, "")

    def test_application_list_shows_only_the_signed_in_users_applications(self):
        other_user = get_user_model().objects.create_user(
            username="another-applicant",
            password="Strong-pass-456",
        )
        Application.objects.create(user=self.user, opportunity=self.opportunity)
        other_opportunity = Opportunity.objects.create(
            title="Another graduate role",
            organisation="Other Labs",
            summary="Another role.",
            description="Role details.",
            category=self.category,
            source_name="Other Labs",
            source_url="https://example.org/jobs/other-graduate-role",
            status=Opportunity.Status.PUBLISHED,
        )
        Application.objects.create(user=other_user, opportunity=other_opportunity)

        self.client.login(username="applicant", password="Strong-pass-123")
        response = self.client.get(reverse("application_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.opportunity.title)
        self.assertNotContains(response, other_opportunity.title)

    def test_tracking_is_post_only(self):
        self.client.login(username="applicant", password="Strong-pass-123")
        response = self.client.get(
            reverse("track_application", args=[self.opportunity.slug])
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Application.objects.exists())


class BookmarkWorkflowTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Bookmark test category")
        self.opportunity = Opportunity.objects.create(
            title="Junior Backend Developer",
            organisation="Example Systems",
            summary="A backend development role.",
            description="Role details.",
            category=self.category,
            source_name="Example Systems",
            source_url="https://example.org/jobs/backend-developer",
            status=Opportunity.Status.PUBLISHED,
            deadline=timezone.now() + timedelta(days=14),
        )
        self.user = get_user_model().objects.create_user(
            username="bookmark-user",
            password="Strong-pass-123",
        )

    def test_saving_an_opportunity_redirects_to_its_detail_page_by_default(self):
        self.client.login(username="bookmark-user", password="Strong-pass-123")
        response = self.client.post(
            reverse("toggle_bookmark", args=[self.opportunity.slug])
        )
        self.assertRedirects(
            response,
            reverse("opportunity_detail", args=[self.opportunity.slug]),
        )

    def test_toggling_a_bookmark_twice_removes_it(self):
        self.client.login(username="bookmark-user", password="Strong-pass-123")
        url = reverse("toggle_bookmark", args=[self.opportunity.slug])
        self.client.post(url)
        self.client.post(url)
        self.assertFalse(
            Bookmark.objects.filter(user=self.user, opportunity=self.opportunity).exists()
        )

    def test_bookmark_toggle_is_post_only(self):
        self.client.login(username="bookmark-user", password="Strong-pass-123")
        response = self.client.get(
            reverse("toggle_bookmark", args=[self.opportunity.slug])
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Bookmark.objects.exists())

    def test_saved_page_shows_only_the_signed_in_users_bookmarks(self):
        other_user = get_user_model().objects.create_user(
            username="other-bookmark-user",
            password="Strong-pass-456",
        )
        Bookmark.objects.create(user=self.user, opportunity=self.opportunity)
        other_opportunity = Opportunity.objects.create(
            title="Other user's opportunity",
            organisation="Other Systems",
            summary="Another role.",
            description="Role details.",
            category=self.category,
            source_name="Other Systems",
            source_url="https://example.org/jobs/other-role",
            status=Opportunity.Status.PUBLISHED,
        )
        Bookmark.objects.create(user=other_user, opportunity=other_opportunity)

        self.client.login(username="bookmark-user", password="Strong-pass-123")
        response = self.client.get(reverse("saved_opportunities"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.opportunity.title)
        self.assertNotContains(response, other_opportunity.title)

    def test_saved_page_excludes_unpublished_opportunities(self):
        draft = Opportunity.objects.create(
            title="Unpublished opportunity",
            organisation="Example Systems",
            summary="Draft role.",
            description="Role details.",
            category=self.category,
            source_name="Example Systems",
            source_url="https://example.org/jobs/unpublished-role",
            status=Opportunity.Status.DRAFT,
        )
        Bookmark.objects.create(user=self.user, opportunity=draft)

        self.client.login(username="bookmark-user", password="Strong-pass-123")
        response = self.client.get(reverse("saved_opportunities"))
        self.assertNotContains(response, draft.title)

    def test_saved_page_excludes_opportunities_past_their_deadline(self):
        Bookmark.objects.create(user=self.user, opportunity=self.opportunity)
        Opportunity.objects.filter(pk=self.opportunity.pk).update(
            deadline=timezone.now() - timedelta(days=1)
        )

        self.client.login(username="bookmark-user", password="Strong-pass-123")
        response = self.client.get(reverse("saved_opportunities"))
        self.assertNotContains(response, self.opportunity.title)

    def test_external_next_url_is_rejected(self):
        self.client.login(username="bookmark-user", password="Strong-pass-123")
        response = self.client.post(
            reverse("toggle_bookmark", args=[self.opportunity.slug]),
            {"next": "https://attacker.example/"},
        )
        self.assertRedirects(
            response,
            reverse("opportunity_detail", args=[self.opportunity.slug]),
        )



class ProfileManagementTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="profile-user",
            password="Strong-pass-123",
        )

    def test_profile_page_requires_login(self):
        response = self.client.get(reverse("profile"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

    def test_profile_page_loads_for_signed_in_user(self):
        self.client.login(username="profile-user", password="Strong-pass-123")
        response = self.client.get(reverse("profile"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Build your profile.")
        self.assertIn("form", response.context)

    def test_profile_submission_saves_all_editable_fields(self):
        self.client.login(username="profile-user", password="Strong-pass-123")
        response = self.client.post(reverse("profile"), {
            "headline": "Computer Science Student",
            "country": "Zambia",
            "fields_of_interest": "Software Engineering, AI",
            "skills": "Python, Django",
            "education": "BSc Computer Science",
            "experience": "ICTAZ volunteer",
        })
        self.assertRedirects(response, reverse("profile"))
        profile = self.user.career_profile
        self.assertEqual(profile.headline, "Computer Science Student")
        self.assertEqual(profile.country, "Zambia")
        self.assertEqual(profile.fields_of_interest, "Software Engineering, AI")
        self.assertEqual(profile.skills, "Python, Django")
        self.assertEqual(profile.education, "BSc Computer Science")
        self.assertEqual(profile.experience, "ICTAZ volunteer")
        self.assertTrue(profile.profile_completed)

    def test_interests_alone_count_as_profile_progress(self):
        self.client.login(username="profile-user", password="Strong-pass-123")
        response = self.client.post(reverse("profile"), {
            "headline": "",
            "country": "Zambia",
            "fields_of_interest": "Technology",
            "skills": "",
            "education": "",
            "experience": "",
        })
        self.assertRedirects(response, reverse("profile"))
        self.user.career_profile.refresh_from_db()
        self.assertTrue(self.user.career_profile.profile_completed)

    def test_empty_career_details_leave_profile_incomplete(self):
        self.client.login(username="profile-user", password="Strong-pass-123")
        response = self.client.post(reverse("profile"), {
            "headline": "",
            "country": "Zambia",
            "fields_of_interest": "",
            "skills": "",
            "education": "",
            "experience": "",
        })
        self.assertRedirects(response, reverse("profile"))
        self.user.career_profile.refresh_from_db()
        self.assertFalse(self.user.career_profile.profile_completed)


class DashboardWorkflowTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Dashboard test category")
        self.user = get_user_model().objects.create_user(
            username="dashboard-user",
            password="Strong-pass-123",
        )
        self.other_user = get_user_model().objects.create_user(
            username="other-dashboard-user",
            password="Strong-pass-456",
        )

    def create_opportunity(self, title, source_path, *, status=Opportunity.Status.PUBLISHED, deadline=None):
        return Opportunity.objects.create(
            title=title,
            organisation="Example Organisation",
            summary="A dashboard test opportunity.",
            description="Opportunity details.",
            category=self.category,
            source_name="Example source",
            source_url=f"https://example.org/{source_path}",
            status=status,
            deadline=deadline,
        )

    def test_dashboard_requires_login(self):
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

    def test_dashboard_counts_only_the_users_visible_saved_opportunities(self):
        visible = self.create_opportunity("Visible saved role", "visible")
        expired = self.create_opportunity(
            "Expired saved role",
            "expired",
            deadline=timezone.now() + timedelta(days=1),
        )
        Opportunity.objects.filter(pk=expired.pk).update(
            deadline=timezone.now() - timedelta(days=1)
        )
        unpublished = self.create_opportunity(
            "Draft saved role",
            "draft",
            status=Opportunity.Status.DRAFT,
        )
        other_users_role = self.create_opportunity("Other user's role", "other-user-role")
        Bookmark.objects.create(user=self.user, opportunity=visible)
        Bookmark.objects.create(user=self.user, opportunity=expired)
        Bookmark.objects.create(user=self.user, opportunity=unpublished)
        Bookmark.objects.create(user=self.other_user, opportunity=other_users_role)

        self.client.login(username="dashboard-user", password="Strong-pass-123")
        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["saved_count"], 1)

    def test_dashboard_shows_only_the_signed_in_users_recent_applications(self):
        own_role = self.create_opportunity("My tracked role", "my-tracked-role")
        other_role = self.create_opportunity("Other tracked role", "other-tracked-role")
        Application.objects.create(user=self.user, opportunity=own_role)
        Application.objects.create(user=self.other_user, opportunity=other_role)

        self.client.login(username="dashboard-user", password="Strong-pass-123")
        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["application_count"], 1)
        self.assertEqual(
            list(response.context["applications"].values_list("opportunity__title", flat=True)),
            ["My tracked role"],
        )


class DiscoveryFiltersAndSortingTests(TestCase):
    def setUp(self):
        self.tech = Category.objects.create(name="Technology & Data")
        self.finance = Category.objects.create(name="Finance & Accounting")
        now = timezone.now()

        self.remote_paid = Opportunity.objects.create(
            title="Alpha Remote Python Engineer",
            organisation="ZedTech",
            summary="Remote paid engineering role.",
            description="Python and Django.",
            category=self.tech,
            kind=Opportunity.Kind.JOB,
            country="Zambia",
            location="Lusaka",
            is_remote=True,
            work_mode=Opportunity.WorkMode.REMOTE,
            is_paid=True,
            source_name="ZedTech",
            source_url="https://example.org/jobs/alpha",
            application_url="https://example.org/apply/alpha",
            published_at=now - timedelta(days=2),
            deadline=now + timedelta(days=3),
            status=Opportunity.Status.PUBLISHED,
            verification=Opportunity.Verification.SOURCE_CHECKED,
        )
        self.unpaid_internship = Opportunity.objects.create(
            title="Beta Volunteer Research Intern",
            organisation="Global Policy Lab",
            summary="Unpaid hybrid internship.",
            description="Policy research.",
            category=self.finance,
            kind=Opportunity.Kind.INTERNSHIP,
            country="International",
            location="Geneva",
            is_remote=False,
            work_mode=Opportunity.WorkMode.HYBRID,
            is_paid=False,
            source_name="Global Policy Lab",
            source_url="https://example.org/jobs/beta",
            published_at=now - timedelta(days=1),
            deadline=now + timedelta(days=20),
            status=Opportunity.Status.PUBLISHED,
        )
        self.open_ended = Opportunity.objects.create(
            title="Gamma Open-Ended Analyst",
            organisation="Nairobi Analytics",
            summary="Rolling recruitment.",
            description="Data analysis.",
            category=self.tech,
            kind=Opportunity.Kind.JOB,
            country="Kenya",
            location="Nairobi",
            is_remote=False,
            work_mode=Opportunity.WorkMode.ONSITE,
            is_paid=True,
            source_name="Nairobi Analytics",
            source_url="https://example.org/jobs/gamma",
            published_at=now,
            deadline=None,
            status=Opportunity.Status.PUBLISHED,
            is_featured=True,
        )

    def test_combined_filters_paid_mode_category_and_location(self):
        response = self.client.get(
            reverse("opportunity_list"),
            {
                "category": self.tech.slug,
                "mode": "remote",
                "paid": "paid",
                "location": "Lusaka",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.remote_paid.title)
        self.assertNotContains(response, self.unpaid_internship.title)
        self.assertNotContains(response, self.open_ended.title)

    def test_unpaid_and_deadline_filters(self):
        response = self.client.get(reverse("opportunity_list"), {"paid": "unpaid"})
        self.assertContains(response, self.unpaid_internship.title)
        self.assertNotContains(response, self.remote_paid.title)

        closing_soon = self.client.get(reverse("opportunity_list"), {"deadline": "closing_soon"})
        self.assertContains(closing_soon, self.remote_paid.title)
        self.assertNotContains(closing_soon, self.unpaid_internship.title)
        self.assertNotContains(closing_soon, self.open_ended.title)

        open_ended = self.client.get(reverse("opportunity_list"), {"deadline": "open_ended"})
        self.assertContains(open_ended, self.open_ended.title)
        self.assertNotContains(open_ended, self.remote_paid.title)

    def test_sorting_options(self):
        deadline_sorted = self.client.get(reverse("opportunity_list"), {"sort": "deadline_soon"})
        titles = [opp.title for opp in deadline_sorted.context["opportunities"]]
        self.assertEqual(
            titles,
            [self.remote_paid.title, self.unpaid_internship.title, self.open_ended.title],
        )

        title_sorted = self.client.get(reverse("opportunity_list"), {"sort": "title"})
        self.assertEqual(
            [opp.title for opp in title_sorted.context["opportunities"]],
            [self.remote_paid.title, self.unpaid_internship.title, self.open_ended.title],
        )

    def test_pagination_preserves_active_filters(self):
        for idx in range(13):
            Opportunity.objects.create(
                title=f"Paginated Role {idx}",
                organisation="Org",
                summary="Summary",
                description="Details",
                category=self.tech,
                kind=Opportunity.Kind.JOB,
                country="Zambia",
                is_paid=True,
                source_name="Org",
                source_url=f"https://example.org/jobs/page-{idx}",
                status=Opportunity.Status.PUBLISHED,
            )
        response = self.client.get(
            reverse("opportunity_list"),
            {"category": self.tech.slug, "paid": "paid"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["page_obj"].has_next())
        self.assertIn(f"category={self.tech.slug}", response.content.decode())
        self.assertIn("paid=paid", response.content.decode())

    def test_api_supports_mode_and_paid_filters(self):
        response = self.client.get("/api/opportunities/", {"mode": "remote", "paid": "true"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.remote_paid.title)
        self.assertNotContains(response, self.unpaid_internship.title)


class EditorialWorkflowAndAdminTests(TestCase):
    def setUp(self):
        from django.contrib.admin.sites import AdminSite
        from .admin import OpportunityAdmin

        self.site = AdminSite()
        self.admin_instance = OpportunityAdmin(Opportunity, self.site)
        self.staff = get_user_model().objects.create_superuser(
            username="editor",
            email="editor@example.org",
            password="Strong-pass-123",
        )
        self.category = Category.objects.create(name="Editorial Category")
        now = timezone.now()
        self.valid_draft = Opportunity.objects.create(
            title="Valid Reviewed Role",
            organisation="Trusted Org",
            summary="Open role.",
            description="Full description.",
            category=self.category,
            source_name="Trusted Org",
            source_url="https://example.org/valid-draft",
            deadline=now + timedelta(days=10),
            status=Opportunity.Status.DRAFT,
            verification=Opportunity.Verification.UNREVIEWED,
        )
        self.expired_draft = Opportunity.objects.create(
            title="Expired Draft Role",
            organisation="Trusted Org",
            summary="Expired.",
            description="Expired.",
            category=self.category,
            source_name="Trusted Org",
            source_url="https://example.org/expired-draft",
            deadline=now - timedelta(days=2),
            status=Opportunity.Status.DRAFT,
            verification=Opportunity.Verification.UNREVIEWED,
        )
        self.flagged_draft = Opportunity.objects.create(
            title="Flagged Draft Role",
            organisation="Suspicious Org",
            summary="Flagged.",
            description="Flagged.",
            category=self.category,
            source_name="Suspicious Org",
            source_url="https://example.org/flagged-draft",
            deadline=now + timedelta(days=10),
            status=Opportunity.Status.DRAFT,
            verification=Opportunity.Verification.FLAGGED,
        )

    def _mock_request(self):
        from django.contrib.messages.storage.fallback import FallbackStorage
        from django.test import RequestFactory

        request = RequestFactory().post("/admin/opportunities/opportunity/")
        request.user = self.staff
        request.session = {}
        request._messages = FallbackStorage(request)
        return request

    def test_publish_action_publishes_only_valid_non_expired_non_flagged_and_never_falsely_verifies(self):
        request = self._mock_request()
        queryset = Opportunity.objects.filter(
            pk__in=[self.valid_draft.pk, self.expired_draft.pk, self.flagged_draft.pk]
        )
        self.admin_instance.publish_approved_opportunities(request, queryset)

        self.valid_draft.refresh_from_db()
        self.expired_draft.refresh_from_db()
        self.flagged_draft.refresh_from_db()

        self.assertEqual(self.valid_draft.status, Opportunity.Status.PUBLISHED)
        # Publishing must NOT falsely mark unreviewed items as verified.
        self.assertEqual(self.valid_draft.verification, Opportunity.Verification.UNREVIEWED)
        self.assertIsNotNone(self.valid_draft.published_at)
        self.assertEqual(self.expired_draft.status, Opportunity.Status.DRAFT)
        self.assertEqual(self.flagged_draft.status, Opportunity.Status.DRAFT)

        # Published opportunity now appears in Explore Opportunities.
        response = self.client.get(reverse("opportunity_list"))
        self.assertContains(response, self.valid_draft.title)
        self.assertNotContains(response, self.expired_draft.title)
        self.assertNotContains(response, self.flagged_draft.title)

    def test_mark_source_checked_and_publish_skips_flagged_and_expired(self):
        request = self._mock_request()
        queryset = Opportunity.objects.filter(
            pk__in=[self.valid_draft.pk, self.expired_draft.pk, self.flagged_draft.pk]
        )
        self.admin_instance.mark_source_checked_and_publish(request, queryset)

        self.valid_draft.refresh_from_db()
        self.expired_draft.refresh_from_db()
        self.flagged_draft.refresh_from_db()
        self.assertEqual(self.valid_draft.status, Opportunity.Status.PUBLISHED)
        self.assertEqual(self.valid_draft.verification, Opportunity.Verification.SOURCE_CHECKED)
        self.assertEqual(self.expired_draft.status, Opportunity.Status.DRAFT)
        self.assertEqual(self.flagged_draft.status, Opportunity.Status.DRAFT)

    def test_opportunity_source_rejects_auto_publish_without_trusted_source(self):
        from django.core.exceptions import ValidationError

        source = OpportunitySource(
            name="Untrusted Feed",
            feed_url="https://example.org/feed.xml",
            trusted_source=False,
            auto_publish=True,
        )
        with self.assertRaises(ValidationError):
            source.full_clean()

    def test_sync_past_deadline_expires_previously_published_listing(self):
        published = Opportunity.objects.create(
            title="Live Role",
            organisation="Publisher",
            summary="Summary",
            description="Details",
            category=self.category,
            source_name="Publisher feed",
            source_url="https://publisher.example.org/opportunity/99",
            status=Opportunity.Status.PUBLISHED,
            verification=Opportunity.Verification.SOURCE_CHECKED,
            deadline=timezone.now() + timedelta(days=5),
        )
        source = OpportunitySource.objects.create(
            name="Publisher feed",
            feed_url="https://publisher.example.org/feed.xml",
            category=self.category,
        )
        defaults = {
            "title": "Live Role",
            "organisation": "Publisher",
            "summary": "Summary",
            "description": "Details",
            "category": self.category,
            "source_name": "Publisher feed",
            "source_url": "https://publisher.example.org/opportunity/99",
            "deadline": timezone.now() - timedelta(days=1),
            "status": Opportunity.Status.DRAFT,
            "verification": Opportunity.Verification.UNREVIEWED,
        }
        refreshed, created, skipped = upsert_opportunity(source, published.source_url, defaults)
        self.assertFalse(created)
        self.assertFalse(skipped)
        refreshed.refresh_from_db()
        self.assertEqual(refreshed.status, Opportunity.Status.EXPIRED)
        self.assertEqual(refreshed.verification, Opportunity.Verification.SOURCE_CHECKED)


class AuthResetAndAccountWorkflowTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Auth Test Category")
        self.opportunity = Opportunity.objects.create(
            title="Security Analyst",
            organisation="SafeOrg",
            summary="Role.",
            description="Details.",
            category=self.category,
            source_name="SafeOrg",
            source_url="https://example.org/jobs/sec",
            status=Opportunity.Status.PUBLISHED,
        )

    def test_password_reset_pages_render_and_send_email(self):
        from django.core import mail

        user = get_user_model().objects.create_user(
            username="resetuser",
            email="resetuser@example.org",
            password="Strong-pass-123",
        )
        page = self.client.get(reverse("password_reset"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Reset your password.")

        response = self.client.post(reverse("password_reset"), {"email": user.email})
        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)

    def test_unauthenticated_save_or_track_redirects_to_login_with_detail_next(self):
        save_resp = self.client.post(reverse("toggle_bookmark", args=[self.opportunity.slug]))
        self.assertEqual(save_resp.status_code, 302)
        expected_detail = reverse("opportunity_detail", args=[self.opportunity.slug])
        self.assertIn(f"next={expected_detail}", save_resp.url)

        track_resp = self.client.post(reverse("track_application", args=[self.opportunity.slug]))
        self.assertEqual(track_resp.status_code, 302)
        self.assertIn(f"next={expected_detail}", track_resp.url)

    def test_application_delete_and_status_filtering_and_isolation(self):
        user = get_user_model().objects.create_user(username="u1", password="Strong-pass-123")
        other = get_user_model().objects.create_user(username="u2", password="Strong-pass-123")
        app = Application.objects.create(
            user=user,
            opportunity=self.opportunity,
            status=Application.Status.APPLIED,
        )
        self.client.login(username="u2", password="Strong-pass-123")
        forbidden_del = self.client.post(reverse("delete_application", args=[app.pk]))
        self.assertEqual(forbidden_del.status_code, 404)
        self.assertTrue(Application.objects.filter(pk=app.pk).exists())

        self.client.login(username="u1", password="Strong-pass-123")
        filtered = self.client.get(reverse("application_list"), {"status": Application.Status.APPLIED})
        self.assertContains(filtered, self.opportunity.title)

        deleted = self.client.post(reverse("delete_application", args=[app.pk]))
        self.assertRedirects(deleted, reverse("application_list"))
        self.assertFalse(Application.objects.filter(pk=app.pk).exists())

    def test_dashboard_profile_recommendations_and_upcoming_deadlines(self):
        user = get_user_model().objects.create_user(username="recuser", password="Strong-pass-123")
        self.client.login(username="recuser", password="Strong-pass-123")
        matching_opp = Opportunity.objects.create(
            title="Cloud Security Specialist",
            organisation="CloudSec",
            summary="Cloud security work.",
            description="Details.",
            category=self.category,
            country="Zambia",
            is_remote=True,
            work_mode=Opportunity.WorkMode.REMOTE,
            source_name="CloudSec",
            source_url="https://example.org/jobs/cloud-sec",
            deadline=timezone.now() + timedelta(days=5),
            status=Opportunity.Status.PUBLISHED,
        )
        Bookmark.objects.create(user=user, opportunity=matching_opp)

        self.client.post(
            reverse("profile"),
            {
                "headline": "Security Engineer",
                "country": "Zambia",
                "preferred_location": "Lusaka",
                "preferred_work_mode": "remote",
                "preferred_categories": [self.category.pk],
                "fields_of_interest": "Cloud Security",
                "skills": "Python, Security",
                "education": "BSc",
                "experience": "2 years",
            },
        )
        dash = self.client.get(reverse("dashboard"))
        self.assertEqual(dash.status_code, 200)
        self.assertEqual(dash.context["completion_percentage"], 100)
        self.assertIn(matching_opp, list(dash.context["upcoming_deadlines"]))
        self.assertIn(matching_opp, list(dash.context["recommended_opportunities"]))

    def test_security_headers_and_custom_404(self):
        response = self.client.get(reverse("opportunity_detail", args=["does-not-exist-999"]))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response["X-Frame-Options"], "DENY")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")


class ProductionHardeningTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Hardening Category")
        self.opportunity = Opportunity.objects.create(
            title="Primary Hardening Role",
            organisation="SafeOrg",
            summary="Summary.",
            description="Details.",
            category=self.category,
            source_name="SafeOrg",
            source_url="https://example.org/jobs/primary",
            application_url="https://example.org/apply/primary",
            status=Opportunity.Status.PUBLISHED,
        )

    def test_safe_http_url_filter_and_template_defense_against_javascript_urls(self):
        from opportunities.templatetags.opportunity_extras import safe_http_url

        self.assertEqual(safe_http_url("https://example.org/apply"), "https://example.org/apply")
        self.assertEqual(safe_http_url("javascript:alert(1)"), "")
        self.assertEqual(safe_http_url("data:text/html,<script>alert(1)</script>"), "")

        unsafe_opp = Opportunity.objects.create(
            title="Unsafe Link Test",
            organisation="SafeOrg",
            summary="Summary.",
            description="Details.",
            category=self.category,
            source_name="SafeOrg",
            source_url="https://example.org/jobs/unsafe-test",
            application_url="javascript:alert(1)",
            status=Opportunity.Status.PUBLISHED,
        )
        detail_resp = self.client.get(reverse("opportunity_detail", args=[unsafe_opp.slug]))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertNotContains(detail_resp, "javascript:alert(1)")

        list_resp = self.client.get(reverse("opportunity_list"))
        self.assertEqual(list_resp.status_code, 200)
        self.assertNotContains(list_resp, "javascript:alert(1)")

    def test_admin_bulk_actions_require_change_permission(self):
        from django.contrib.admin.sites import AdminSite
        from django.contrib.auth.models import Permission
        from django.test import RequestFactory
        from .admin import OpportunityAdmin

        admin_instance = OpportunityAdmin(Opportunity, AdminSite())
        view_only_staff = get_user_model().objects.create_user(
            username="auditor",
            password="Strong-pass-123",
            is_staff=True,
        )
        view_perm = Permission.objects.get(codename="view_opportunity")
        view_only_staff.user_permissions.add(view_perm)

        request = RequestFactory().get("/admin/opportunities/opportunity/")
        request.user = view_only_staff
        self.assertEqual(admin_instance.get_actions(request), {})

        change_perm = Permission.objects.get(codename="change_opportunity")
        view_only_staff.user_permissions.add(change_perm)
        view_only_staff = get_user_model().objects.get(pk=view_only_staff.pk)
        request.user = view_only_staff
        self.assertIn("publish_approved_opportunities", admin_instance.get_actions(request))

    def test_api_returns_paginated_payload(self):
        response = self.client.get("/api/opportunities/")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("count", payload)
        self.assertIn("results", payload)
        self.assertEqual(payload["count"], 1)

    def test_detail_page_passes_saved_and_tracked_state_to_related_cards(self):
        related = Opportunity.objects.create(
            title="Related Hardening Role",
            organisation="SafeOrg",
            summary="Related role.",
            description="Details.",
            category=self.category,
            source_name="SafeOrg",
            source_url="https://example.org/jobs/related",
            status=Opportunity.Status.PUBLISHED,
        )
        user = get_user_model().objects.create_user(username="reluser", password="Strong-pass-123")
        Bookmark.objects.create(user=user, opportunity=related)
        Application.objects.create(user=user, opportunity=related)

        self.client.login(username="reluser", password="Strong-pass-123")
        response = self.client.get(reverse("opportunity_detail", args=[self.opportunity.slug]))
        self.assertEqual(response.status_code, 200)
        self.assertIn(related.id, response.context["bookmarked_ids"])
        self.assertIn(related.id, response.context["tracked_applications"])

    def test_sync_streaming_enforces_size_limit_and_closes_response(self):
        from opportunities.management.commands.sync_opportunity_sources import (
            MAX_FEED_BYTES,
            read_bounded_feed_bytes,
        )

        # 1. Valid feed below the size limit (missing Content-Length) succeeds and closes response.
        source = OpportunitySource.objects.create(
            name="Streamed Feed",
            feed_url="https://example.org/stream.xml",
            category=self.category,
        )
        valid_xml = (
            b'<?xml version="1.0" encoding="utf-8"?>'
            b"<rss version=\"2.0\"><channel><title>Streamed</title>"
            b"<item><title>Streamed Role</title><link>https://example.org/roles/1</link>"
            b"<description>Role summary.</description></item></channel></rss>"
        )
        valid_resp = _mock_stream_response([valid_xml[:60], b"", valid_xml[60:]])
        with (
            patch("opportunities.management.commands.sync_opportunity_sources.safe_feed_url", return_value=source.feed_url),
            patch("opportunities.management.commands.sync_opportunity_sources.requests.get", return_value=valid_resp) as mock_get,
        ):
            counts = SyncOpportunitySourcesCommand().sync_source(source)

        self.assertEqual(counts, {"created": 1, "updated": 0, "skipped": 0})
        self.assertTrue(valid_resp.closed)
        mock_get.assert_called_once()
        self.assertEqual(mock_get.call_args.kwargs["stream"], True)
        self.assertEqual(mock_get.call_args.kwargs["allow_redirects"], False)
        self.assertEqual(mock_get.call_args.kwargs["timeout"], (5, 15))

        # 2. Declared Content-Length exceeding MAX_FEED_BYTES rejects before reading chunks and closes response.
        header_too_large = _mock_stream_response(
            [b"<feed>should-not-be-read</feed>"],
            headers={"Content-Length": str(MAX_FEED_BYTES + 1024)},
        )
        with (
            patch("opportunities.management.commands.sync_opportunity_sources.safe_feed_url", return_value=source.feed_url),
            patch("opportunities.management.commands.sync_opportunity_sources.requests.get", return_value=header_too_large),
        ):
            counts = SyncOpportunitySourcesCommand().sync_source(source)
        self.assertEqual(counts, {"created": 0, "updated": 0, "skipped": 0})
        self.assertEqual(header_too_large.chunks_read, 0)
        self.assertTrue(header_too_large.closed)
        source.refresh_from_db()
        self.assertIn("10 MB safety limit", source.last_error)

        # 3. Misleadingly small Content-Length with chunked stream exceeding limit stops on crossing chunk.
        misleading_resp = _mock_stream_response(
            [b"a" * 600, b"b" * 600, b"c" * 600],
            headers={"Content-Length": "100"},
        )
        with self.assertRaisesMessage(ValueError, "10 MB safety limit"):
            read_bounded_feed_bytes(misleading_resp, max_bytes=1000, chunk_size=512)
        self.assertEqual(misleading_resp.chunks_read, 2)
        self.assertTrue(misleading_resp.closed)

        # 4. Malformed Content-Length is ignored safely while streaming size limit is still enforced.
        malformed_header_ok = _mock_stream_response(
            [b"<rss>", b"</rss>"],
            headers={"Content-Length": "not-a-number"},
        )
        self.assertEqual(read_bounded_feed_bytes(malformed_header_ok, max_bytes=100), b"<rss></rss>")
        self.assertTrue(malformed_header_ok.closed)

        # 5. Stream without Content-Length exceeding real MAX_FEED_BYTES stops immediately and logs error.
        half = (MAX_FEED_BYTES // 2) + 1
        oversized_chunked = _mock_stream_response([b"x" * half, b"y" * half, b"z" * 1024])
        with (
            patch("opportunities.management.commands.sync_opportunity_sources.safe_feed_url", return_value=source.feed_url),
            patch("opportunities.management.commands.sync_opportunity_sources.requests.get", return_value=oversized_chunked),
        ):
            counts = SyncOpportunitySourcesCommand().sync_source(source)
        self.assertEqual(counts, {"created": 0, "updated": 0, "skipped": 0})
        self.assertEqual(oversized_chunked.chunks_read, 2)
        self.assertTrue(oversized_chunked.closed)
        source.refresh_from_db()
        self.assertIn("10 MB safety limit", source.last_error)

        # 6. Redirect (302) and HTTP error (503) are rejected and always close the response.
        redirect_resp = _mock_stream_response(b"", status_code=302)
        with (
            patch("opportunities.management.commands.sync_opportunity_sources.safe_feed_url", return_value=source.feed_url),
            patch("opportunities.management.commands.sync_opportunity_sources.requests.get", return_value=redirect_resp),
        ):
            SyncOpportunitySourcesCommand().sync_source(source)
        self.assertTrue(redirect_resp.closed)
        source.refresh_from_db()
        self.assertIn("redirects are not followed", source.last_error)

        import requests
        http_err_resp = _mock_stream_response(
            b"Service Unavailable",
            status_code=503,
            raise_for_status=lambda: (_ for _ in ()).throw(requests.HTTPError("503 Server Error")),
        )
        with (
            patch("opportunities.management.commands.sync_opportunity_sources.safe_feed_url", return_value=source.feed_url),
            patch("opportunities.management.commands.sync_opportunity_sources.requests.get", return_value=http_err_resp),
        ):
            SyncOpportunitySourcesCommand().sync_source(source)
        self.assertTrue(http_err_resp.closed)
        source.refresh_from_db()
        self.assertIn("503 Server Error", source.last_error)

    def test_sync_rejects_oversized_compressed_feed_responses(self):
        import gzip
        import io
        import random
        import zlib
        import requests
        import urllib3
        from opportunities.management.commands.sync_opportunity_sources import (
            FEED_CHUNK_BYTES,
            MAX_FEED_BYTES,
            read_bounded_feed_bytes,
        )

        class _CountingBytesIO(io.BytesIO):
            def __init__(self, initial_bytes):
                super().__init__(initial_bytes)
                self.bytes_read = 0

            def read(self, size=-1):
                data = super().read(size)
                self.bytes_read += len(data)
                return data

        def build_compressed_response(payload, *, encoding, include_content_length=True):
            compressed = gzip.compress(payload) if encoding == "gzip" else zlib.compress(payload)
            body_stream = _CountingBytesIO(compressed)
            headers = {"Content-Encoding": encoding}
            if include_content_length:
                headers["Content-Length"] = str(len(compressed))
            raw = urllib3.HTTPResponse(
                body=body_stream,
                headers=headers,
                status=200,
                preload_content=False,
            )
            resp = requests.Response()
            resp.status_code = 200
            resp.headers = raw.headers
            resp.raw = raw
            return resp, raw, body_stream, len(compressed)

        source = OpportunitySource.objects.create(
            name="Compressed Feed",
            feed_url="https://example.org/compressed.xml",
            category=self.category,
        )

        # 1. Valid gzip-compressed feed under the limit succeeds and closes response.
        valid_xml = (
            b'<?xml version="1.0" encoding="utf-8"?>'
            b'<rss version="2.0"><channel><title>Compressed</title>'
            b"<item><title>Gzipped Role</title><link>https://example.org/roles/gzip</link>"
            b"<description>Role summary.</description></item></channel></rss>"
        )
        valid_resp, valid_raw, _, _ = build_compressed_response(valid_xml, encoding="gzip")
        with (
            patch("opportunities.management.commands.sync_opportunity_sources.safe_feed_url", return_value=source.feed_url),
            patch("opportunities.management.commands.sync_opportunity_sources.requests.get", return_value=valid_resp),
        ):
            counts = SyncOpportunitySourcesCommand().sync_source(source)

        self.assertEqual(counts, {"created": 1, "updated": 0, "skipped": 0})
        self.assertTrue(valid_raw.closed)

        # 2. Gzip bomb: compressed Content-Length is well below 10 MB, but decompressed
        # bytes exceed 10 MB; must abort incrementally before reading full wire stream or
        # calling feedparser.parse, and close the raw stream.
        oversized_payload = (b"A" * (MAX_FEED_BYTES + 1024 * 1024)) + random.Random(0).randbytes(256 * 1024)
        gzip_resp, gzip_raw, gzip_body, gzip_wire_len = build_compressed_response(oversized_payload, encoding="gzip")
        self.assertGreater(gzip_wire_len, FEED_CHUNK_BYTES * 2)
        self.assertLess(gzip_wire_len, MAX_FEED_BYTES)
        chunks_yielded = 0
        orig_iter_content = gzip_resp.iter_content

        def counting_iter_content(*args, **kwargs):
            nonlocal chunks_yielded
            for chunk in orig_iter_content(*args, **kwargs):
                chunks_yielded += 1
                yield chunk

        gzip_resp.iter_content = counting_iter_content
        with (
            patch("opportunities.management.commands.sync_opportunity_sources.safe_feed_url", return_value=source.feed_url),
            patch("opportunities.management.commands.sync_opportunity_sources.requests.get", return_value=gzip_resp),
            patch("opportunities.management.commands.sync_opportunity_sources.feedparser.parse") as mock_parse,
        ):
            counts = SyncOpportunitySourcesCommand().sync_source(source)

        self.assertEqual(counts, {"created": 0, "updated": 0, "skipped": 0})
        self.assertEqual(chunks_yielded, (MAX_FEED_BYTES // FEED_CHUNK_BYTES) + 1)
        self.assertLess(gzip_body.bytes_read, gzip_wire_len)
        mock_parse.assert_not_called()
        self.assertTrue(gzip_raw.closed)
        source.refresh_from_db()
        self.assertIn("10 MB safety limit", source.last_error)
        latest_log = SourceSyncLog.objects.filter(source=source).first()
        self.assertIn("10 MB safety limit", latest_log.error)

        # 3. Deflate-compressed stream (and missing Content-Length) exceeding limit is also
        # rejected incrementally on decompressed bytes and closed.
        deflate_resp, deflate_raw, _, deflate_wire_len = build_compressed_response(b"B" * 120000, encoding="deflate")
        self.assertLess(deflate_wire_len, 50000)
        with self.assertRaisesMessage(ValueError, "10 MB safety limit"):
            read_bounded_feed_bytes(deflate_resp, max_bytes=50000, chunk_size=8192)
        self.assertTrue(deflate_raw.closed)

        no_len_resp, no_len_raw, _, _ = build_compressed_response(
            b"C" * 120000,
            encoding="gzip",
            include_content_length=False,
        )
        with self.assertRaisesMessage(ValueError, "10 MB safety limit"):
            read_bounded_feed_bytes(no_len_resp, max_bytes=50000, chunk_size=8192)
        self.assertTrue(no_len_raw.closed)

    def test_production_settings_validation_and_local_dev_compatibility(self):
        import os
        import subprocess
        import sys

        def run_check(overrides):
            env = os.environ.copy()
            env.update(overrides)
            return subprocess.run(
                [sys.executable, "manage.py", "check"],
                env=env,
                capture_output=True,
                text=True,
            )

        base_prod = {
            "DEBUG": "False",
            "SECRET_KEY": "a" * 60,
            "ALLOWED_HOSTS": "example.com",
            "CSRF_TRUSTED_ORIGINS": "https://example.com",
            "DATABASE_URL": "sqlite:////tmp/jobsiker_test_prod_check.sqlite3",
            "USE_HTTPS": "True",
        }

        proc_ok = run_check(base_prod)
        self.assertEqual(proc_ok.returncode, 0, proc_ok.stderr)

        proc_bad_secret = run_check({**base_prod, "SECRET_KEY": "django-insecure-short"})
        self.assertNotEqual(proc_bad_secret.returncode, 0)
        self.assertIn("ImproperlyConfigured", proc_bad_secret.stderr)

        proc_empty_hosts = run_check({**base_prod, "ALLOWED_HOSTS": ""})
        self.assertNotEqual(proc_empty_hosts.returncode, 0)
        self.assertIn("ALLOWED_HOSTS", proc_empty_hosts.stderr)

        proc_missing_db = run_check({**base_prod, "DATABASE_URL": ""})
        self.assertNotEqual(proc_missing_db.returncode, 0)
        self.assertIn("DATABASE_URL", proc_missing_db.stderr)

        proc_missing_csrf = run_check({**base_prod, "CSRF_TRUSTED_ORIGINS": ""})
        self.assertNotEqual(proc_missing_csrf.returncode, 0)
        self.assertIn("CSRF_TRUSTED_ORIGINS", proc_missing_csrf.stderr)

        for bad_origin in ("example.com", "http://example.com", "https://example.com/app", "https://example.com/"):
            with self.subTest(bad_origin=bad_origin):
                proc_bad_csrf = run_check({**base_prod, "CSRF_TRUSTED_ORIGINS": bad_origin})
                self.assertNotEqual(proc_bad_csrf.returncode, 0)
                self.assertIn("CSRF_TRUSTED_ORIGINS", proc_bad_csrf.stderr)

        proc_local_dev = run_check({
            "DEBUG": "True",
            "SECRET_KEY": "replace-this-with-a-long-random-secret",
            "ALLOWED_HOSTS": "127.0.0.1,localhost",
            "CSRF_TRUSTED_ORIGINS": "",
            "DATABASE_URL": "",
            "USE_HTTPS": "True",
        })
        self.assertEqual(proc_local_dev.returncode, 0, proc_local_dev.stderr)

    def test_hsts_configuration_defaults_overrides_and_gating(self):
        import json
        import os
        import subprocess
        import sys

        def inspect_hsts(overrides):
            env = os.environ.copy()
            env.update(overrides)
            script = (
                "import json, django; "
                "from django.conf import settings; "
                "print(json.dumps({"
                "'seconds': settings.SECURE_HSTS_SECONDS, "
                "'subdomains': settings.SECURE_HSTS_INCLUDE_SUBDOMAINS, "
                "'preload': settings.SECURE_HSTS_PRELOAD"
                "}))"
            )
            proc = subprocess.run(
                [sys.executable, "-c", script],
                env={**env, "DJANGO_SETTINGS_MODULE": "config.settings"},
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return json.loads(proc.stdout.strip())

        base_prod = {
            "DEBUG": "False",
            "SECRET_KEY": "a" * 60,
            "ALLOWED_HOSTS": "example.com",
            "CSRF_TRUSTED_ORIGINS": "https://example.com",
            "DATABASE_URL": "sqlite:////tmp/jobsiker_test_hsts.sqlite3",
            "USE_HTTPS": "True",
        }

        defaults = inspect_hsts(base_prod)
        self.assertEqual(defaults, {"seconds": 3600, "subdomains": False, "preload": False})

        overridden = inspect_hsts({
            **base_prod,
            "SECURE_HSTS_SECONDS": "86400",
            "SECURE_HSTS_INCLUDE_SUBDOMAINS": "True",
            "SECURE_HSTS_PRELOAD": "True",
        })
        self.assertEqual(overridden, {"seconds": 86400, "subdomains": True, "preload": True})

        debug_on = inspect_hsts({
            "DEBUG": "True",
            "USE_HTTPS": "True",
            "SECURE_HSTS_SECONDS": "86400",
            "SECURE_HSTS_INCLUDE_SUBDOMAINS": "True",
            "SECURE_HSTS_PRELOAD": "True",
        })
        self.assertEqual(debug_on, {"seconds": 0, "subdomains": False, "preload": False})

        https_off = inspect_hsts({
            **base_prod,
            "USE_HTTPS": "False",
            "SECURE_HSTS_SECONDS": "86400",
            "SECURE_HSTS_INCLUDE_SUBDOMAINS": "True",
            "SECURE_HSTS_PRELOAD": "True",
        })
        self.assertEqual(https_off, {"seconds": 0, "subdomains": False, "preload": False})
