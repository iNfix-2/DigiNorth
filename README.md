# DigiNorth

**For the current Django site, follow [local setup and verification](docs/local.md).** The root manage.py starts config.settings. Release history is in [releases](releases/README.md).

---

## Historical documentation for the separate core.settings project

The following instructions predate the current entry point and environment template.

# DigiNorth ecosystem website

DigiNorth is a server-rendered Django website and lightweight CMS for Northern Nigeria's technology and innovation ecosystem. It connects the DigiNorth Community, Emerging Tech Academy, DigiNorth BuildLab, public projects and progress updates, events, stories, applications, partners, and sponsors.

## Architecture

- `core/`: Django settings, root URLs, WSGI, and ASGI entry points.
- `pages/`: public and staff views, models, forms, validation, admin configuration, tests, and migrations.
- `accounts/`: reserved for future member-account extensions; Django's built-in authentication currently provides staff and member identities.
- `templates/`: accessible server-rendered public and dashboard templates.
- `static/`: modular CSS, progressive JavaScript, and local brand assets.
- `media/`: local uploads in development; excluded from Git.

Public content is publication-controlled. Application contact information, private blockers, and review notes are never rendered by public views.

## Local setup

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python manage.py migrate
python manage.py createsuperuser
python manage.py seed_diginorth --demo
python manage.py runserver
```

Use `DEBUG=True` locally. The seed command is explicit, idempotent, and limited to the confirmed BuildLab start date and month-only event placeholders. It never resets tables.

## Environment

Copy `.env.example` and configure it outside version control. Production requires:

- `DEBUG=False` and a long random `SECRET_KEY`;
- exact `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`;
- MySQL credentials or an explicit database configuration;
- HTTPS proxy settings verified against the hosting platform;
- optional S3 credentials and bucket details;
- production email backend and sender details.

With `DEBUG=False`, startup fails if `SECRET_KEY` is missing. A development-only key is used only when debug mode is enabled.

### SQLite development

Keep `DB_ENGINE=sqlite`. `SQLITE_PATH` defaults to `db.sqlite3`.

### MySQL production

Set `DB_ENGINE=mysql`, `MYSQL_DB`, `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_HOST`, and `MYSQL_PORT`. Create credentials outside the repository using the redacted SQL example in `backups/`. Use a restricted application user and managed backups.

### Amazon S3

Set `USE_S3=true`, the AWS credentials, bucket, region, and optional custom domain. Static and public media use separate prefixes. Submitted project-update evidence uses a separate private prefix with signed access; local evidence is stored under the unserved `private_media/` directory.

### Static and media files

WhiteNoise serves collected static files when S3 is disabled. Run:

```powershell
python manage.py collectstatic --noinput
```

Development media is served by Django. The production web server or S3 must serve media in production.

## HTTPS and HSTS rollout

Confirm that the reverse proxy sends `X-Forwarded-Proto: https`, then test redirects with `SECURE_SSL_REDIRECT=true`. Start with `SECURE_HSTS_SECONDS=3600`; increase only after monitoring. Do not enable subdomain coverage or preload until every affected hostname is permanently HTTPS-ready.

## Content and permissions

Use Django groups and model permissions. Staff status alone opens the overview; each content module and mutation checks its corresponding model permission. Destructive dashboard routes are POST-only and CSRF-protected. Events, stories, and projects are archived instead of hard-deleted where history matters.

See [CONTENT_MANAGEMENT.md](CONTENT_MANAGEMENT.md) for publishing workflows.

## Testing and release checks

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
$env:DEBUG='False'; $env:SECRET_KEY='an-ephemeral-check-key-with-more-than-fifty-characters-123456'; python manage.py check --deploy
```

Tests use local/in-memory services and require no live AWS, MySQL, email, CAPTCHA, or third-party network access.

## Deployment and operations

1. Rotate any previously exposed database credential and complete the actions in `SECURITY_REMEDIATION.md`.
2. Back up the database and uploaded media.
3. Install pinned dependencies and set environment secrets.
4. Run `python manage.py migrate`.
5. Run `python manage.py collectstatic --noinput` unless the deployment platform handles it.
6. Run checks and tests in the release environment.
7. Restart WSGI/ASGI workers and verify public pages, forms, dashboard permissions, uploads, email, HTTPS, and storage.

Database and media backup ownership, retention, restore testing, credential rotation, incident response, and privacy-contact ownership must be assigned to named operators before launch.
