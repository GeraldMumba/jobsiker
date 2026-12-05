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

Run `python manage.py seed_categories` to create the starter categories, then open http://127.0.0.1:8000. The admin is at http://127.0.0.1:8000/admin/. The directory intentionally starts without fabricated listings; add real opportunities through the admin or future source integrations.

## Frontend assets

The committed CSS includes the complete responsive interface. To rebuild the Tailwind utility bundle after changing templates or Tailwind classes:

```bash
npm install
npm run build:css
```

During development, use `npm run watch:css` in a separate terminal.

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
2. Trusted source integrations, deduplication, scheduled refresh, deadline/expiry monitoring, and notifications.
3. CV/resume builder, cover letters, profile-based matching, and career guidance.
4. Human-approved application assistance and supported form-filling workflows.

## Development checks

```bash
python manage.py check
python manage.py test
```

## License

License to be selected before public distribution.
