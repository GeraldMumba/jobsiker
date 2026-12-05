import hashlib
import ipaddress
import re
import socket
from datetime import datetime, timezone as dt_timezone
from urllib.parse import urlparse

import feedparser
import requests
from django.core.management.base import BaseCommand
from django.utils import timezone
from django.utils.html import strip_tags
from django.utils.text import slugify

from opportunities.models import Opportunity, OpportunitySource, SourceSyncLog


USER_AGENT = "JobSikerOpportunityIndexer/1.0 (+https://github.com/GeraldMumba/jobsiker)"


def safe_feed_url(url):
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Feed URL must be a public HTTPS URL.")
    try:
        addresses = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError(f"Could not resolve feed host: {exc}") from exc
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        if not ip.is_global:
            raise ValueError("Feed host resolves to a non-public IP address.")
    return url


def entry_datetime(entry):
    for key in ("published_parsed", "updated_parsed"):
        value = entry.get(key)
        if value:
            return datetime(*value[:6], tzinfo=dt_timezone.utc)
    return None


def infer_opportunity_kind(default_kind, entry):
    """
    Preserve the source's configured kind, but recognise clearly labelled
    internships in mixed feeds such as the UN Careers feed.
    """
    title = strip_tags(entry.get("title", "")).strip()
    summary = strip_tags(entry.get("summary", "")).strip()
    content = " ".join((title, summary)).lower()
    if re.search(r"\\bintern(?:ship)?\\b", content):
        return Opportunity.Kind.INTERNSHIP
    return default_kind


def upsert_opportunity(source, link, defaults):
    """
    Refresh imported content without allowing a feed refresh to change
    an administrator's publication or verification decision.
    """
    existing = Opportunity.objects.filter(source_url=link).first()
    if existing is None:
        return Opportunity.objects.create(**defaults), True

    editorial_fields = {"status", "verification"}
    updated_fields = []
    for field, value in defaults.items():
        if field in editorial_fields:
            continue
        setattr(existing, field, value)
        updated_fields.append(field)
    if updated_fields:
        existing.save(update_fields=updated_fields + ["updated_at"])
    return existing, False


class Command(BaseCommand):
    help = "Fetch configured, approved RSS/Atom sources and import source-attributed opportunities."

    def add_arguments(self, parser):
        parser.add_argument("--source", help="Only sync the source with this exact name.")
        parser.add_argument("--include-inactive", action="store_true", help="Include inactive sources (for diagnostics).")

    def handle(self, *args, **options):
        sources = OpportunitySource.objects.all()
        if options.get("source"):
            sources = sources.filter(name=options["source"])
        elif not options["include_inactive"]:
            sources = sources.filter(is_active=True)
        if not sources.exists():
            self.stdout.write(self.style.WARNING("No matching opportunity sources are configured. Add reviewed feeds in Django admin."))
            return
        totals = {"created": 0, "updated": 0, "skipped": 0}
        for source in sources:
            counts = self.sync_source(source)
            for key in totals:
                totals[key] += counts[key]
        self.stdout.write(self.style.SUCCESS(
            f"Sync complete: {totals['created']} created, {totals['updated']} updated, {totals['skipped']} skipped."
        ))

    def sync_source(self, source):
        log = SourceSyncLog.objects.create(source=source)
        counts = {"created": 0, "updated": 0, "skipped": 0}
        source.last_fetched_at = timezone.now()
        try:
            url = safe_feed_url(source.feed_url)
            response = requests.get(url, headers={"User-Agent": USER_AGENT, "Accept": "application/atom+xml, application/rss+xml, application/xml, text/xml"}, timeout=(5, 15), allow_redirects=False)
            response.raise_for_status()
            if 300 <= response.status_code < 400:
                raise ValueError("Feed redirects are not followed. Update the configured URL to its final HTTPS address.")
            parsed = feedparser.parse(response.content)
            if parsed.bozo and not parsed.entries:
                raise ValueError(f"Feed parsing failed: {parsed.bozo_exception}")
            log.fetched_count = len(parsed.entries)
            if not source.category_id:
                raise ValueError("Choose a default category for this source before syncing.")
            for entry in parsed.entries:
                link = (entry.get("link") or "").strip()
                title = strip_tags(entry.get("title", "")).strip()
                if not link or not title or not link.startswith("https://"):
                    counts["skipped"] += 1
                    continue
                summary = strip_tags(entry.get("summary", "")).strip()
                if not summary:
                    summary = f"Opportunity published by {source.name}."
                summary = " ".join(summary.split())[:320]
                published_at = entry_datetime(entry)
                safe_slug = slugify(title)[:220] or "opportunity"
                link_hash = hashlib.sha256(link.encode("utf-8")).hexdigest()[:10]
                should_publish = bool(source.trusted_source and source.auto_publish)
                defaults = {
                    "title": title[:220],
                    "slug": f"{safe_slug}-{link_hash}",
                    "organisation": source.name,
                    "summary": summary,
                    "description": summary,
                    "category": source.category,
                    "kind": infer_opportunity_kind(source.default_kind, entry),
                    "country": source.default_country,
                    "location": source.default_country,
                    "source_name": source.name,
                    "source_url": link,
                    "application_url": link,
                    "published_at": published_at,
                    "last_checked_at": timezone.now(),
                    "status": Opportunity.Status.PUBLISHED if should_publish else Opportunity.Status.DRAFT,
                    "verification": Opportunity.Verification.SOURCE_CHECKED if should_publish else Opportunity.Verification.UNREVIEWED,
                }
                obj, created = upsert_opportunity(source, link, defaults)
                counts["created" if created else "updated"] += 1
            source.last_success_at = timezone.now()
            source.last_error = ""
            log.created_count = counts["created"]
            log.updated_count = counts["updated"]
            log.skipped_count = counts["skipped"]
        except Exception as exc:
            source.last_error = str(exc)[:4000]
            log.error = source.last_error
            self.stderr.write(self.style.ERROR(f"{source.name}: {source.last_error}"))
        finally:
            source.save(update_fields=["last_fetched_at", "last_success_at", "last_error"])
            log.finished_at = timezone.now()
            log.save()
        self.stdout.write(f"{source.name}: {counts['created']} created, {counts['updated']} updated, {counts['skipped']} skipped.")
        return counts
