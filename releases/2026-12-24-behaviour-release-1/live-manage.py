"""Run a manage.py command with the NEW code in new/ and the LIVE site's settings (its .env), as the live service would.

go-live.sh uses it to check, read-only, that the new code starts with the live settings and that no database change is waiting.
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIVE = Path(os.environ.get("LIVE", "/home/digihosting/Documents/Apzs/Diginorth"))

settings = LIVE / ".env"
if not settings.is_file():
    sys.exit(f"No settings file at {settings}. Nothing was run.")
# The site's .env is the only source of settings, as for the service. A value left in the calling shell (a development
# database path, debug on, an empty email key) must never reach a command meant for the live site, so every name the
# settings read is cleared first and then taken from the .env alone.
SETTING_PREFIXES = ("DJANGO_", "DIGINORTH_", "RESEND_", "MYSQL_", "POSTGRES_")
SETTING_NAMES = {"EMAIL_PROVIDER", "INVITATION_EXPIRY_HOURS", "PROFILE_PHOTO_MAX_BYTES", "PUBLIC_BASE_URL", "STATIC_ROOT"}
for name in [name for name in os.environ if name.startswith(SETTING_PREFIXES) or name in SETTING_NAMES]:
    del os.environ[name]
for line in settings.read_text(encoding="utf-8").splitlines():
    entry = line.strip()
    if entry and not entry.startswith("#") and "=" in entry:
        name, value = entry.split("=", 1)
        os.environ[name.strip()] = value.strip().strip('"').strip("'")
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
os.chdir(HERE / "new")
sys.path.insert(0, str(HERE / "new"))

from django.core.management import execute_from_command_line  # noqa: E402

execute_from_command_line(["manage.py", *sys.argv[1:]])
