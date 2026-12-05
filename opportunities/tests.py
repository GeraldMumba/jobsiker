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
        response = SimpleNamespace(
            status_code=200,
            content=b"<feed />",
            raise_for_status=lambda: None,
        )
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

        response = SimpleNamespace(
            status_code=200,
            content=b"",
            raise_for_status=raise_feed_error,
        )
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
        response = SimpleNamespace(
            status_code=200,
            content=b"<feed>",
            raise_for_status=lambda: None,
        )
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
        response = SimpleNamespace(
            status_code=200,
            content=b"<feed>",
            raise_for_status=lambda: None,
        )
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
        response = SimpleNamespace(
            status_code=200,
            content=b"<feed />",
            raise_for_status=lambda: None,
        )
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
        self.assertContains(response, "Visible saved role")
        self.assertNotContains(response, "Other user's role")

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
