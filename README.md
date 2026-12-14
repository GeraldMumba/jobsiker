# JobSiker

**Discover opportunities. Build your future.**

JobSiker is a Django-powered opportunity discovery and career tracking platform focused on trustworthy jobs, internships, scholarships, grants, fellowships, hackathons, and professional events in Zambia, Africa, and worldwide.

> JobSiker does not fabricate listings or mark opportunities as verified without evidence. Every listing retains its original source URL, source name, and last-checked timestamp. Expired listings are excluded from public results and retained for audit history.

## Main features

- **Public opportunity directory**: Search, filter (category, type, country, city/duty station, work arrangement, paid/unpaid, deadline window), sort, and paginate published open opportunities.
- **Transparent detail pages**: Human-readable feed formatting, structured metadata, source attribution, direct publisher application links, and related open listings.
- **User accounts & workspace**: Registration, sign-in, password change/reset flows, saved shortlist (`Bookmark`), full application pipeline tracker (`Interested` → `Preparing` → `Applied` → `Interview` → `Offer` / `Not selected` / `Withdrawn`), and private career profile with completion checklist and profile-matched recommendations.
- **Editorial review & source syncing**: Django Admin triage queues (`Drafts awaiting review`, `Source-checked drafts`, `Verified drafts`, `Flagged`, `Past deadline`), safe bulk publishing actions, SSRF-hardened RSS/Atom importer (`sync_opportunity_sources`), and expiry management (`expire_opportunities`).
- **Public read-only API**: Paginated, throttled JSON API at `/api/opportunities/`.

## Technology stack

- **Backend**: Python 3.12+, Django 5.2 LTS, Django REST Framework 3.16
- **Database**: SQLite locally (`db.sqlite3`); PostgreSQL via `DATABASE_URL` (`dj-database-url` + `psycopg`) in production
- **Frontend**: Django server-rendered templates, Tailwind CSS v4 (`@tailwindcss/cli`), custom design system (`static/css/app.css`), vanilla JS (`static/js/app.js`)
- **Static serving & WSGI**: WhiteNoise (`CompressedManifestStaticFilesStorage` in production) and Gunicorn

## Local installation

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

Open `http://127.0.0.1:8000` for the web application and `http://127.0.0.1:8000/admin/` for editorial management.

## Environment configuration

Copy `.env.example` to `.env` and configure values appropriate for your environment. Never commit `.env` or real secrets.

| Variable | Local default | Production requirement |
|---|---|---|
| `DEBUG` | `True` | Must be `False` |
| `SECRET_KEY` | Dev placeholder | Required when `DEBUG=False`; random string >= 50 chars, never starting with `django-insecure-` |
| `ALLOWED_HOSTS` | `127.0.0.1,localhost` | Comma-separated production hostnames/domains (required when `DEBUG=False`) |
| `CSRF_TRUSTED_ORIGINS` | Empty | Required when `DEBUG=False` and `USE_HTTPS=True`; comma-separated `https://` origins with host only, no path or trailing slash |
| `DATABASE_URL` | Empty (`db.sqlite3` when `DEBUG=True`) | Required when `DEBUG=False`; PostgreSQL connection URI (`postgresql://user:pass@host:5432/dbname`) or explicit `sqlite:///...` URI if intentionally running SQLite |
| `DB_SSL_REQUIRE` | `True` when `DEBUG=False` | Set `False` only if your Postgres server does not use TLS |
| `TIME_ZONE` | `Africa/Lusaka` | IANA timezone name |
| `USE_HTTPS` | `True` in `.env.example` (inactive while `DEBUG=True`) | Keep `True` in production; when `DEBUG=False`, enables SSL redirect, secure cookies, HSTS, and `SECURE_PROXY_SSL_HEADER` |
| `SECURE_HSTS_SECONDS` | `3600` when `DEBUG=False` and `USE_HTTPS=True` | Cautious 1-hour initial HSTS max-age for first deployment; increase gradually (e.g. `86400` → `2592000` → `31536000`) only after verifying HTTPS, redirects, and TLS renewals are stable across all endpoints |
| `SECURE_HSTS_INCLUDE_SUBDOMAINS` | `False` | Keep `False` initially; set `True` only after confirming every subdomain supports HTTPS |
| `SECURE_HSTS_PRELOAD` | `False` | Set `True` only after increasing `SECURE_HSTS_SECONDS` (>= `31536000`), enabling subdomains, and intending browser preload submission |
| `EMAIL_BACKEND` | Console backend | `django.core.mail.backends.smtp.EmailBackend` |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL` | Local defaults | Configured SMTP relay for password reset and optional admin error emails |
| `ADMIN_EMAILS` | Empty | Optional comma-separated emails notified on unhandled 500 errors (requires SMTP) |
| `LOG_LEVEL` | `WARNING` when `DEBUG=True`; `INFO` when `DEBUG=False` | Root logger level (e.g., `INFO`, `WARNING`, `ERROR`); `django.request` and `django.security` remain at `WARNING`+ |

Generate a strong `SECRET_KEY` with Python:

```bash
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

## Database setup

Initialize schema and seed starter categories on a fresh database:

```bash
python manage.py migrate --noinput
python manage.py seed_categories
```

Verify migration consistency without modifying the database:

```bash
python manage.py makemigrations --check --dry-run
python manage.py migrate --check
```

## Static files & frontend assets

Rebuild the minified Tailwind CSS bundle whenever template classes or `static/src/tailwind.css` change (Node.js required):

```bash
npm install
npm run build:css
```

During development, watch for changes with `npm run watch:css`.

For production (`DEBUG=False`), `CompressedManifestStaticFilesStorage` requires collecting static files before starting Gunicorn:

```bash
python manage.py collectstatic --noinput --clear
```

Media uploads are not currently used by any user-facing form; `MEDIA_ROOT` / `MEDIA_URL` (`/media/`) are configured if future media features are added (serve via reverse proxy or object storage in production).

## Verification & test commands

```bash
python manage.py check
python manage.py test
python manage.py makemigrations --check --dry-run
DEBUG=False SECRET_KEY="<50+-char-random-secret>" ALLOWED_HOSTS="example.com" CSRF_TRUSTED_ORIGINS="https://example.com" DATABASE_URL="sqlite:////tmp/jobsiker_check.sqlite3" python manage.py check --deploy
npm run build:css
git diff --check
```

## Production configuration & deployment considerations

1. **Dependencies**: Install production requirements only (`pip install -r requirements.txt` / `requirements/base.txt`).
2. **WSGI server & HTTPS reverse proxy**: Run behind a TLS-terminating reverse proxy (e.g., Nginx, Caddy, or platform load balancer):
   ```bash
   gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3 --timeout 60
   ```
   When `DEBUG=False` and `USE_HTTPS=True`, Django configures `SECURE_SSL_REDIRECT=True`, `SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")`, and HSTS (`SECURE_HSTS_SECONDS=3600`, `SECURE_HSTS_INCLUDE_SUBDOMAINS=False`, `SECURE_HSTS_PRELOAD=False` by default). Your reverse proxy **must** set and forward `X-Forwarded-Proto: https` for TLS requests (and strip/overwrite any client-supplied `X-Forwarded-Proto` header); otherwise Django will either reject HTTPS awareness and cause a redirect loop or trust spoofed protocol headers. Only raise `SECURE_HSTS_SECONDS` (for example to `86400`, `2592000`, or `31536000`) after confirming TLS certificates, automated renewals, redirects, and all public routes work reliably over HTTPS with no mixed-content or plain-HTTP requirements, and enable `SECURE_HSTS_INCLUDE_SUBDOMAINS=True` only once every subdomain also serves valid HTTPS.
3. **Database**: Set `DATABASE_URL` explicitly in production (PostgreSQL recommended; explicit `sqlite:///...` URLs remain supported). `conn_max_age=600` and `conn_health_checks=True` are enabled automatically for non-SQLite databases. For local development (`DEBUG=True`), leaving `DATABASE_URL` blank uses `db.sqlite3` and keeping `DEBUG=True` ensures `USE_HTTPS=True` in `.env.example` does not redirect local `runserver` HTTP traffic.
4. **Scheduled jobs**: Run feed ingestion and deadline expiration periodically via cron or a job runner:
   ```bash
   python manage.py sync_opportunity_sources
   python manage.py expire_opportunities
   ```
5. **Email delivery**: Password reset (`/accounts/password_reset/`) requires working SMTP configuration (`EMAIL_BACKEND`, `EMAIL_HOST`, credentials, `DEFAULT_FROM_EMAIL`).
6. **Health & logs**: Logs stream to stdout/stderr (`console` handler) with `django.request` and `django.security` at `WARNING`+.

## Backup and recovery guidance

Always take a backup **before** running migrations or bulk data updates in production.

### PostgreSQL (production)

```bash
# Backup (custom compressed format)
pg_dump --format=custom --no-owner --no-acl "$DATABASE_URL" > jobsiker_$(date +%Y%m%d_%H%M%S).dump

# Verify backup contents before restoring
pg_restore --list jobsiker_YYYYMMDD_HHMMSS.dump

# WARNING: --clean drops and replaces existing database objects in the target
# database. Only run this after verifying both the target $DATABASE_URL and
# the backup file (prefer testing restores against a fresh or staging database).
pg_restore --clean --if-exists --no-owner --no-acl --dbname="$DATABASE_URL" jobsiker_YYYYMMDD_HHMMSS.dump
```

### SQLite (local/staging)

Use SQLite's online `.backup` command rather than copying a live file while the server is writing:

```bash
sqlite3 db.sqlite3 ".backup 'jobsiker_backup_$(date +%Y%m%d_%H%M%S).sqlite3'"
```

### Logical Django JSON backup (portable cross-engine snapshot)

```bash
python manage.py dumpdata --natural-foreign --natural-primary -e contenttypes -e auth.Permission --indent 2 > jobsiker_data.json
# Restore onto a migrated database:
python manage.py loaddata jobsiker_data.json
```

## Opportunity source syncing & editorial workflow

1. In Django Admin under **Opportunity sources**, register reviewed official HTTPS RSS/Atom feeds.
2. Keep `trusted_source` and `auto_publish` disabled until sample entries have been audited (`OpportunitySource.clean()` rejects `auto_publish=True` unless `trusted_source=True`).
3. Run `python manage.py sync_opportunity_sources` (optionally `--source "Publisher name"`). The importer blocks non-HTTPS URLs, private/reserved destination IPs, redirects, and responses exceeding 10 MB.
4. Review imported drafts in **Opportunities** using the **Editorial queue** filters (`Drafts awaiting review`, `Source-checked drafts`, `Past deadline`), inspect `Source ↗` / `Apply ↗` links, and publish via bulk actions. Expired, flagged, and invalid-URL records are automatically skipped, and source re-syncing preserves editorial `status` and `verification`.

## Candidate feeds to evaluate

| Publisher | Feed URL | Suggested type / country |
|---|---|---|
| United Nations Careers | `https://careers.un.org/jobfeed?isPage=true` | Job / International |
| Hackalendar | `https://hackalendar.com/feed.xml` | Hackathon / International |

Zambia's Government Recruitment Portal (`https://jobs.grz.gov.zm/en-US/`) has no confirmed RSS/API feed; link to it directly or curate manually rather than entering HTML pages as RSS feeds.

## License

License to be selected before public distribution.
