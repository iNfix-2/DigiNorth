# Running DigiNorth from a clean checkout

Use Python 3.13 in a fresh PowerShell session without hosting environment variables. The active manage.py uses config.settings. The public portal, dashboards, authentication, learning, engagement, operations and management intelligence live under config/. Static source files and templates also live there. The older core.settings, pages and hub application is separate.

```powershell
git clone --branch main https://github.com/john-okojere/DigiNorth.git DigiNorth-local
Set-Location DigiNorth-local
py -3.13 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
if (!(Test-Path local.sqlite3)) { New-Item local.sqlite3 -ItemType File }
& $py manage.py check
& $py manage.py makemigrations --check --dry-run
& $py manage.py migrate --noinput
& $py manage.py migrate --check
& $py manage.py test config
& $py manage.py runserver 127.0.0.1:8000
```

For an existing clean checkout on main, use `git pull --ff-only origin main` and start at the venv step. Review any existing .env first. Use an isolated database. Host variables take precedence and SQLite requires a pre-existing file. Keep credentials blank, integrations off and scheduled workers stopped. The default email backend stores mail in memory but some code calls Resend directly. Blank provider credentials prevent those deliveries. The public site opens at http://127.0.0.1:8000/. A new database has no members or published learning steps. Only on disposable local data, enable DIGINORTH_DEV_ACCOUNTS=1 and run `& $py manage.py seed_dev_accounts` to generate private local credentials.

Use `& $py manage.py test pages hub accounts --settings=core.settings` separately for the legacy project with DB_ENGINE=sqlite and MAINTENANCE_MODE=false. The two projects have distinct models and migration histories. Never point them at a shared database.

For hosting, supply a private DJANGO_SECRET_KEY, set DJANGO_DEBUG=0 and DIGINORTH_DEV_ACCOUNTS=0, use explicit HTTPS origins and hosts, configure the selected database and private file storage, and collect static assets. MySQL uses the included PyMySQL driver. PostgreSQL additionally requires psycopg. The optional assistant requires the anthropic SDK and credentials. Leave it off to use reports only. See releases/README.md for historical deployment records. Do not run historical data or mail scripts for local setup.
