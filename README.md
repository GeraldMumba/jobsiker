# JobSiker

**Discover opportunities. Build your future.**

JobSiker is a Django-powered opportunity discovery and career development platform focused on trustworthy jobs, internships, scholarships, grants, hackathons, competitions, and professional events in Zambia, Africa, and worldwide.

## Project status

The project is being built in milestones. The first milestone establishes the Django application, responsive opportunity directory, category and location filters, opportunity detail pages, saved opportunities, application tracking, and an admin workflow for managing listings.

> JobSiker does not fabricate listings or claim that an opportunity is verified without evidence. Listings should retain their original source URL, source name, and last-checked timestamp. Expired listings are automatically excluded from active results and retained for audit/history.

## Stack

- Python 3.12+
- Django 5.2 LTS and Django REST Framework
- HTML templates, modern CSS, JavaScript, and Tailwind CSS 4
- SQLite for local development; PostgreSQL for deployment
- WhiteNoise for production static files
- Optional Celery + Redis integration planned for scheduled source synchronisation

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements/dev.txt
cp .env.example .env
python manage.py migrate
python manage.py seed_categories
python manage.py createsuperuser
python manage.py runserver
```

Run `python manage.py seed_categories` to create the starter categories, then open http://127.0.0.1:8000. The admin is at http://127.0.0.1:8000/admin/. The directory intentionally starts without fabricated listings. Configure publisher feeds in Django admin under **Opportunity sources**; the importer currently supports RSS/Atom over public HTTPS. Imported entries remain drafts unless a source has been manually reviewed as trusted and explicitly enabled for auto-publishing.

## Frontend assets

The committed CSS includes the complete responsive interface. To rebuild the Tailwind utility bundle after changing templates or Tailwind classes:

```bash
npm install
npm run build:css
```

During development, use `npm run watch:css` in a separate terminal.

## Opportunity source syncing

1. Review a publisher and locate its official RSS/Atom feed.
2. In Django admin, create an **Opportunity source** with that HTTPS feed URL.
3. Select a default category, opportunity type, and country. Keep the source untrusted and auto-publishing disabled until you have reviewed sample entries.
4. Run `python manage.py sync_opportunity_sources` to fetch active sources. Use `--source "Publisher name"` to sync one source.
5. Review imported records in Django admin before publishing them.

### Candidate feeds to evaluate

These are discovery candidates, not pre-approved sources. Add them manually in admin, test a sync, inspect the resulting links and content, and keep auto-publishing disabled until quality has been established.

| Publisher | Feed URL | Suggested type / country |
|---|---|---|
| United Nations Careers | `https://careers.un.org/jobfeed?isPage=true` | Job / International |
| Hackalendar | `https://hackalendar.com/feed.xml` | Hackathon / International |

The UN publishes a job-openings RSS feed. Hackalendar documents an upcoming-hackathons RSS feed and asks integrators to link to the event organiser's registration page. Hackalendar data is provided as-is, so listings still need review. See [UN Careers](https://careers.un.org/jobfeed?isPage=true) and [Hackalendar API and feeds](https://hackalendar.com/api).

Zambia's Government Recruitment Portal is a useful official destination, but no supported RSS/API feed has been confirmed for this integration. Do not enter its normal vacancies page as a feed URL. Link users to the official portal or use a manual review workflow until a supported integration is available: https://jobs.grz.gov.zm/en-US/.

The importer blocks non-HTTPS feeds, private/reserved destination IPs, and redirects. It does not scrape arbitrary job-board pages. RSS fields do not reliably include application deadlines, so missing deadlines stay blank rather than being guessed. Run `python manage.py expire_opportunities` periodically to expire known past-deadline listings.

## Environment

See `.env.example`. Never commit real credentials, API keys, or production secrets.

## Trust and safety principles

- Preserve the original publisher and application URL.
- Show a clear source and last-checked date on every listing.
- Treat verification as an evidence-backed status, not a marketing badge.
- Do not silently rewrite employer requirements or application instructions.
- Never submit applications or invent CV credentials without explicit user review and approval.
- Respect source terms, robots directives, API terms, rate limits, and privacy requirements when adding discovery integrations.

## Roadmap

1. Opportunity discovery, browsing, filters, detail pages, accounts, bookmarks, and application tracking.
2. Trusted RSS/Atom source registry, source-attributed imports, duplicate prevention, sync logs, scheduled refresh, deadline/expiry monitoring, and notifications.
3. CV/resume builder, cover letters, profile-based matching, and career guidance.
4. Human-approved application assistance and supported form-filling workflows.

## Development checks

```bash
python manage.py check
python manage.py test
```

## License

License to be selected before public distribution.
