import re
from urllib.parse import urlparse

from django import template

register = template.Library()

_FEED_LABELS = (
    "Level",
    "Job ID",
    "Job Network",
    "Job Family",
    "Department/Office",
    "Duty Station",
    "Staffing Exercise",
    "Recruitment Type",
    "Posted Date",
    "Deadline",
)
_LABEL_PATTERN = "|".join(re.escape(label) for label in sorted(_FEED_LABELS, key=len, reverse=True))
_FIELD_RE = re.compile(
    rf"(?<!\w)(?P<label>{_LABEL_PATTERN})\s*:\s*"
    rf"(?P<value>.*?)(?=(?<!\w)(?:{_LABEL_PATTERN})\s*:|$)",
    flags=re.IGNORECASE,
)
_CANONICAL_LABELS = {label.lower(): label for label in _FEED_LABELS}


def _extract_feed_fields(text):
    if not text:
        return {}
    normalized = " ".join(text.replace("\xa0", " ").split())
    extracted = {}
    for match in _FIELD_RE.finditer(normalized):
        label = _CANONICAL_LABELS[match.group("label").lower()]
        value = match.group("value").strip(" ;·-")
        if not value or value.lower() == "undefined":
            continue
        extracted[label] = value
    return extracted


def _looks_like_raw_feed_blob(text):
    if not text:
        return False
    lowered = text.lower()
    return ("job id :" in lowered or "duty station :" in lowered) and (
        "level :" in lowered or "recruitment type :" in lowered or "department/office :" in lowered
    )


def _clean_recruitment_type(value):
    if not value:
        return ""
    cleaned = value.strip()
    replacements = {
        "Position Specific Job Openings": "Position-specific opening",
        "Candidate Pool - Intern": "Internship candidate pool",
        "Candidate Pool - Consultant / Individual Contractor": "Consultant / contractor pool",
        "Consultant": "Consultancy opening",
    }
    return replacements.get(cleaned, cleaned)


def _format_summary_from_fields(opportunity, *, include_org=False):
    raw_summary = (getattr(opportunity, "summary", "") or "").strip()
    fields = _extract_feed_fields(getattr(opportunity, "description", "") or raw_summary)
    level = (getattr(opportunity, "experience_level", "") or fields.get("Level", "")).strip()
    family = fields.get("Job Family", "").strip()
    network = fields.get("Job Network", "").strip()
    rec_type = _clean_recruitment_type(fields.get("Recruitment Type", ""))
    org = (getattr(opportunity, "organisation", "") or fields.get("Department/Office", "")).strip()
    duty_station = fields.get("Duty Station", "").strip()
    if duty_station.isupper() and len(duty_station) > 3:
        duty_station = duty_station.title()
    location = duty_station or getattr(opportunity, "display_location", "")

    role_type = rec_type or (f"{opportunity.get_kind_display()} opening" if hasattr(opportunity, "get_kind_display") else "Opening")
    area = family or network

    sentence = role_type
    if area:
        sentence += f" in {area}"
    if include_org and org:
        sentence += f" with {org}"
    if location:
        sentence += f", based in {location}"
    if level:
        sentence += f" (Level {level})"
    return sentence + "."


@register.filter
def readable_summary(opportunity):
    """
    Return a concise, human-readable summary for opportunity cards.
    Converts noisy raw feed metadata blobs into natural prose while preserving
    normal editorial summaries untouched.
    """
    raw_summary = (getattr(opportunity, "summary", "") or "").strip()
    if not _looks_like_raw_feed_blob(raw_summary):
        return raw_summary
    return _format_summary_from_fields(opportunity, include_org=False)


@register.filter
def structured_feed_details(opportunity):
    """
    Extract clean key-value metadata pairs when an opportunity description
    comes from structured feed fields, omitting 'undefined' or empty entries.
    """
    description = (getattr(opportunity, "description", "") or "").strip()
    if not _looks_like_raw_feed_blob(description):
        return []

    fields = _extract_feed_fields(description)
    rows = []
    display_order = (
        ("Level", "Level / Grade"),
        ("Recruitment Type", "Recruitment type"),
        ("Job Family", "Job family"),
        ("Job Network", "Job network"),
        ("Department/Office", "Department / Office"),
        ("Duty Station", "Duty station"),
        ("Job ID", "Reference ID"),
    )
    for key, label in display_order:
        val = fields.get(key)
        if not val:
            continue
        if key == "Duty Station" and val.isupper() and len(val) > 3:
            val = val.title()
        rows.append({"label": label, "value": val})
    return rows


@register.filter
def prose_description(opportunity):
    """
    Return clean prose paragraphs from description when not just a raw feed
    metadata dump; otherwise return a clear human-readable overview.
    """
    description = (getattr(opportunity, "description", "") or "").strip()
    if not _looks_like_raw_feed_blob(description):
        return description
    return _format_summary_from_fields(opportunity, include_org=True)


@register.filter
def safe_http_url(value):
    """Return the URL only when it uses http/https with a valid hostname."""
    url = (value or "").strip()
    if not url:
        return ""
    parsed = urlparse(url)
    if parsed.scheme.lower() in {"http", "https"} and parsed.hostname:
        return url
    return ""
