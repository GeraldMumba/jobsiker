import hashlib
from html import unescape
import ipaddress
import re
import socket
from datetime import datetime, timezone as dt_timezone
from urllib.parse import urlparse

import feedparser
import requests
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from django.utils.html import strip_tags
from django.utils.text import slugify

from opportunities.models import Category, Opportunity, OpportunitySource, SourceSyncLog


USER_AGENT = "JobSikerOpportunityIndexer/1.0 (+https://github.com/GeraldMumba/jobsiker)"
MAX_FEED_BYTES = 10 * 1024 * 1024
FEED_CHUNK_BYTES = 64 * 1024


def read_bounded_feed_bytes(response, *, max_bytes=MAX_FEED_BYTES, chunk_size=FEED_CHUNK_BYTES):
    """
    Read a streamed HTTP feed response incrementally and enforce max_bytes while
    reading, always closing the response on success or failure.
    """
    try:
        if 300 <= response.status_code < 400:
            raise ValueError("Feed redirects are not followed. Update the configured URL to its final HTTPS address.")
        response.raise_for_status()

        headers = getattr(response, "headers", None) or {}
        raw_content_length = None
        for key in ("Content-Length", "content-length"):
            val = headers.get(key)
            if val is not None:
                raw_content_length = str(val).strip()
                break
        if raw_content_length:
            try:
                declared_length = int(raw_content_length)
            except ValueError:
                declared_length = None
            if declared_length is not None and declared_length > max_bytes:
                raise ValueError("Feed response exceeds the 10 MB safety limit.")

        buffer = bytearray()
        for chunk in response.iter_content(chunk_size=chunk_size):
            if not chunk:
                continue
            if len(buffer) + len(chunk) > max_bytes:
                buffer.clear()
                raise ValueError("Feed response exceeds the 10 MB safety limit.")
            buffer.extend(chunk)
        payload = bytes(buffer)
        buffer.clear()
        return payload
    finally:
        close = getattr(response, "close", None)
        if callable(close):
            close()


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


def is_valid_opportunity_url(value):
    """Accept only well-formed HTTPS listing URLs without embedded credentials."""
    try:
        parsed = urlparse(value)
        return (
            parsed.scheme.lower() == "https"
            and bool(parsed.hostname)
            and not parsed.username
            and not parsed.password
        )
    except ValueError:
        return False


def entry_datetime(entry):
    for key in ("published_parsed", "updated_parsed"):
        value = entry.get(key)
        if value:
            return datetime(*value[:6], tzinfo=dt_timezone.utc)
    return None


def un_summary(entry):
    """Return the feed summary as readable plain text."""
    raw = entry.get("summary", "") or ""
    return " ".join(unescape(strip_tags(raw)).replace("\xa0", " ").split())


def un_metadata(entry):
    """
    Parse the labelled fields embedded in United Nations Careers RSS summaries.
    Dates are published in New York local time; use the calendar date because
    the feed's time strings contain inconsistent AM/PM markers (e.g. 23:59 PM).
    """
    text = un_summary(entry)
    labels = (
        "Level", "Job ID", "Job Network", "Job Family", "Department/Office",
        "Duty Station", "Staffing Exercise", "Recruitment Type", "Posted Date", "Deadline",
    )
    # Use a lookahead for the next label instead of consuming its leading
    # whitespace. This also handles entries where a field is empty, e.g.
    # "Level : Job ID : 288899", without swallowing the following label.
    label_pattern = "|".join(re.escape(item) for item in sorted(labels, key=len, reverse=True))
    field_pattern = re.compile(
        rf"(?<!\w)(?P<label>{label_pattern})\s*:\s*"
        rf"(?P<value>.*?)(?=(?<!\w)(?:{label_pattern})\s*:|$)",
        flags=re.IGNORECASE,
    )
    canonical = {label.lower(): label for label in labels}
    metadata = {}
    for match in field_pattern.finditer(text):
        label = canonical[match.group("label").lower()]
        value = " ".join(match.group("value").split()).strip(" ;")
        if value and value.lower() != "undefined":
            metadata[label] = value
    return metadata


def un_feed_date(value, *, end_of_day=False):
    """Convert an UN feed date to an aware datetime in New York time."""
    if not value:
        return None
    match = re.search(r"\b(\d{1,2}/\d{1,2}/\d{4})\b", value)
    if not match:
        return None
    try:
        from zoneinfo import ZoneInfo
        parsed = datetime.strptime(match.group(1), "%m/%d/%Y")
        if end_of_day:
            parsed = parsed.replace(hour=23, minute=59, second=59)
        return parsed.replace(tzinfo=ZoneInfo("America/New_York"))
    except (ValueError, KeyError):
        return None


def infer_opportunity_kind(default_kind, entry):
    """
    Preserve the source's configured kind, but recognise clearly labelled
    internships in mixed feeds such as the UN Careers feed.
    """
    title = strip_tags(entry.get("title", "")).strip()
    summary = strip_tags(entry.get("summary", "")).strip()
    content = " ".join((title, summary)).lower()
    if re.search(r"\bintern(?:ship)?\b", content):
        return Opportunity.Kind.INTERNSHIP
    return default_kind


def infer_opportunity_category(default_category, entry, metadata=None):
    """
    Choose a category only when the title or UN classification metadata
    provides a reasonably clear signal. Prefer specific role/title signals
    over broad organisational or job-network labels.
    """
    title = strip_tags(entry.get("title", "")).strip()
    summary = strip_tags(entry.get("summary", "")).strip()
    metadata = metadata or {}
    title_text = title.lower()
    content = " ".join([
        title,
        summary,
        metadata.get("Job Family", ""),
        metadata.get("Job Network", ""),
        metadata.get("Department/Office", ""),
        metadata.get("Recruitment Type", ""),
    ]).lower()
    family = metadata.get("Job Family", "").lower()
    network = metadata.get("Job Network", "").lower()
    recruitment_type = metadata.get("Recruitment Type", "").lower()

    # Strong signals that should not be lost among broad UN network labels.
    if re.search(r"\b(intern|internship)\b", title_text) or re.search(r"\bintern\b", recruitment_type):
        category_name = "Internships & Graduate"
    elif re.search(r"\b(scholarship|bursary|tuition award|grant funding|funding opportunity|fellowship)\b", content):
        category_name = "Scholarships & Grants"
    elif re.search(r"\b(hackathon|buildathon|coding challenge|innovation challenge|competition)\b", content):
        category_name = "Hackathons & Competitions"
    # Event words in UN network metadata (e.g. "Public Information and Conference Management")
    # describe the organisation, not the vacancy. Only classify event-like titles here.
    elif re.search(r"\b(conference|workshop|seminar|summit|webinar|meetup)\b", title_text):
        category_name = "Events & Conferences"
    elif re.search(r"\b(environmental affairs officer|environmental affairs|environmental assessment|environmental monitoring|environmental data|environment officer|environment|climate change|climat|sustainability|biodiversity|ecosystem|agrobiodiversity|critical minerals|urban resilience|energy efficiency|renewable energy|clean energy|energy transition)\b", title_text) or family == "environmental affairs":
        category_name = "Environment & Sustainability"
    elif re.search(r"\b(software|information technology|\bit\b|cybersecurity|data science|data analytics|data analysis|data analyst|data specialist|artificial intelligence|\bai\b|computer science|programmer|developer|information and telecommunication technology|information management systems and technology|telecommunication technolog(?:y|ies)|post-quantum cryptography|cryptography|digital forensics?|geospatial information)\b", content):
        category_name = "Computer Science & IT"
    elif re.search(r"\b(engineer(?:ing)?|civil works|mechanical|electrical engineering)\b", content):
        category_name = "Engineering"
    elif re.search(r"\b(health(?:care)?|medical|medicine|nurse|nursing|clinical|public health|epidemiology)\b", content):
        category_name = "Healthcare & Nursing"
    elif re.search(r"\b(macroeconomic|macroecon[oó]mic|fiscal|account(?:ing|ancy)?|audit|banking|finance|financial|economist|economics|precios|salarios|comercio exterior|international trade|export quality management)\b", title_text):
        category_name = "Business & Finance"
    elif re.search(r"\badministrative assistant\b", title_text):
        category_name = "Public Service & Administration"
    elif re.search(r"\bchild protection\b", title_text):
        category_name = "Humanitarian & Development"
    elif re.search(r"\b(human rights|human rights affairs|legal affairs|legal officer|lawyer|jurisprudence)\b", title_text) or family in {"human rights affairs", "legal affairs"}:
        category_name = "Law & Governance"
    elif re.search(r"\b(political affairs|political affairs officer|child protection)\b", title_text) or family == "political affairs":
        category_name = "Humanitarian & Development"
    elif family == "investigation" or re.search(r"\binvestigator\b", title_text):
        category_name = "Security & Safety"
    elif re.search(r"\b(education|teacher|teaching|academic|research|learning|statistics|statistician|translator|translation|language assistant|language teacher|scientific coordinator)\b", title_text) or family in {"statistics", "education", "language"}:
        category_name = "Education & Research"
    elif re.search(r"\b(administration|administrative|human resources|hr|ombudsman|office management|operations and resource management)\b", content):
        category_name = "Public Service & Administration"
    elif re.search(r"\b(humanitarian affairs|humanitarian|peacebuilding|programme management|social affairs|sustainable development|development advisor|development officer)\b", content):
        category_name = "Humanitarian & Development"
    elif re.search(r"\b(logistics|supply chain|movement control|transport|transportation|charging infrastructure|fleet management|air operations|aviation|ramp control)\b", content):
        category_name = "Logistics & Transport"
    elif re.search(r"\b(security|safety|fire safety|conduct and discipline)\b", content):
        category_name = "Security & Safety"
    elif re.search(r"\b(economics|economic affairs)\b", content):
        category_name = "Humanitarian & Development"
    else:
        return default_category

    return Category.objects.filter(name=category_name, is_active=True).first() or default_category


def upsert_opportunity(source, link, defaults):
    """
    Refresh listings from their original source while preserving editorial
    decisions. If another configured source already owns the exact URL, leave
    that record untouched and report it as skipped.
    """
    existing = Opportunity.objects.filter(source_url=link).first()
    if existing is None:
        return Opportunity.objects.create(**defaults), True, False

    if source is not None and existing.source_name != source.name:
        return existing, False, True

    editorial_fields = {"status", "verification"}
    updated_fields = []
    for field, value in defaults.items():
        if field in editorial_fields:
            continue
        if field == "published_at" and value is None and existing.published_at is not None:
            continue
        setattr(existing, field, value)
        updated_fields.append(field)
    if (
        existing.deadline
        and existing.deadline <= timezone.now()
        and existing.status == Opportunity.Status.PUBLISHED
        and "status" not in updated_fields
    ):
        updated_fields.append("status")
    if updated_fields:
        existing.save(update_fields=updated_fields + ["updated_at"])
    return existing, False, False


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
            response = requests.get(
                url,
                headers={"User-Agent": USER_AGENT, "Accept": "application/atom+xml, application/rss+xml, application/xml, text/xml"},
                timeout=(5, 15),
                allow_redirects=False,
                stream=True,
            )
            feed_bytes = read_bounded_feed_bytes(response)
            parsed = feedparser.parse(feed_bytes)
            del feed_bytes
            if parsed.bozo and not parsed.entries:
                raise ValueError(f"Feed parsing failed: {parsed.bozo_exception}")
            feed_parse_error = str(parsed.bozo_exception)[:300] if parsed.bozo else ""
            log.fetched_count = len(parsed.entries)
            if not source.category_id:
                raise ValueError("Choose a default category for this source before syncing.")
            entry_errors = []
            for entry_number, entry in enumerate(parsed.entries, start=1):
                try:
                    # A savepoint keeps one bad database write from poisoning
                    # the transaction used to process later feed entries.
                    with transaction.atomic():
                        link = (entry.get("link") or "").strip()
                        title = strip_tags(entry.get("title", "")).strip()
                        if not title or not is_valid_opportunity_url(link):
                            counts["skipped"] += 1
                            continue
                        raw_summary = un_summary(entry)
                        metadata = un_metadata(entry) if source.name == "United Nations Careers" else {}
                        if not raw_summary:
                            raw_summary = f"Opportunity published by {source.name}."
                        posted_at = un_feed_date(metadata.get("Posted Date"))
                        deadline = un_feed_date(metadata.get("Deadline"), end_of_day=True)
                        published_at = entry_datetime(entry) or posted_at
                        organisation = metadata.get("Department/Office") or source.name
                        location = metadata.get("Duty Station") or source.default_country
                        detail_lines = [raw_summary]
                        if metadata:
                            detail_lines.extend(
                                f"{label}: {metadata[label]}"
                                for label in ("Level", "Job Family", "Job Network", "Recruitment Type", "Posted Date", "Deadline")
                                if metadata.get(label)
                            )
                        description = "\n".join(detail_lines)
                        if metadata:
                            summary_bits = [organisation]
                            if metadata.get("Duty Station"):
                                summary_bits.append(metadata["Duty Station"].title())
                            if metadata.get("Job Family"):
                                summary_bits.append(metadata["Job Family"])
                            if metadata.get("Level"):
                                summary_bits.append(f"Level {metadata['Level']}")
                            summary = " · ".join(summary_bits)[:320]
                        else:
                            summary = raw_summary[:320]
                        safe_slug = slugify(title)[:220] or "opportunity"
                        link_hash = hashlib.sha256(link.encode("utf-8")).hexdigest()[:10]
                        should_publish = bool(source.trusted_source and source.auto_publish)
                        defaults = {
                            "title": title[:220],
                            "slug": f"{safe_slug}-{link_hash}",
                            "organisation": organisation[:180],
                            "summary": summary,
                            "description": description,
                            "category": infer_opportunity_category(source.category, entry, metadata),
                            "kind": infer_opportunity_kind(source.default_kind, entry),
                            "country": source.default_country,
                            "location": location[:160],
                            "experience_level": metadata.get("Level", "")[:100],
                            "source_name": source.name,
                            "source_url": link,
                            "application_url": link,
                            "published_at": published_at,
                            "deadline": deadline,
                            "last_checked_at": timezone.now(),
                            "status": Opportunity.Status.PUBLISHED if should_publish else Opportunity.Status.DRAFT,
                            "verification": Opportunity.Verification.SOURCE_CHECKED if should_publish else Opportunity.Verification.UNREVIEWED,
                        }
                        obj, created, skipped = upsert_opportunity(source, link, defaults)
                        if skipped:
                            counts["skipped"] += 1
                        else:
                            counts["created" if created else "updated"] += 1
                except Exception as exc:
                    counts["skipped"] += 1
                    entry_errors.append(f"Entry {entry_number}: {str(exc)[:300]}")
            if feed_parse_error or entry_errors:
                error_parts = []
                if feed_parse_error:
                    error_parts.append(f"Feed parsing warning: {feed_parse_error}")
                if entry_errors:
                    entry_summary = (
                        f"{len(entry_errors)} feed entr{'y' if len(entry_errors) == 1 else 'ies'} "
                        f"could not be imported: " + "; ".join(entry_errors[:10])
                    )
                    if len(entry_errors) > 10:
                        entry_summary += f"; and {len(entry_errors) - 10} more"
                    error_parts.append(entry_summary)
                source.last_error = "; ".join(error_parts)[:4000]
                log.error = source.last_error
            else:
                source.last_error = ""
                log.error = ""
                source.last_success_at = timezone.now()
            log.created_count = counts["created"]
            log.updated_count = counts["updated"]
            log.skipped_count = counts["skipped"]
        except Exception as exc:
            source.last_error = str(exc)[:4000]
            log.error = source.last_error
            self.stderr.write(self.style.ERROR(f"{source.name}: {source.last_error}"))
        finally:
            # Persist progress even if a later feed entry fails. Imports are
            # intentionally not rolled back, so the audit log must reflect
            # work completed before the error.
            log.created_count = counts["created"]
            log.updated_count = counts["updated"]
            log.skipped_count = counts["skipped"]
            source.save(update_fields=["last_fetched_at", "last_success_at", "last_error"])
            log.finished_at = timezone.now()
            log.save()
        self.stdout.write(f"{source.name}: {counts['created']} created, {counts['updated']} updated, {counts['skipped']} skipped.")
        return counts
