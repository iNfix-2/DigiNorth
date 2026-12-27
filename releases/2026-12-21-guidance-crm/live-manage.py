"""Run a manage.py command with the NEW code in new/ and the LIVE site's settings (its .env), as the live service would.

go-live.sh and rollback.sh use it for the database step, because only the new code has the guidance tables.
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIVE = Path(os.environ.get("LIVE", "/home/digihosting/Documents/Apzs/Diginorth"))

settings = LIVE / ".env"
for line in settings.read_text(encoding="utf-8").splitlines() if settings.is_file() else []:
    entry = line.strip()
    if entry and not entry.startswith("#") and "=" in entry:
        name, value = entry.split("=", 1)
        os.environ.setdefault(name.strip(), value.strip().strip('"').strip("'"))
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
os.chdir(HERE / "new")
sys.path.insert(0, str(HERE / "new"))

from django.core.management import execute_from_command_line  # noqa: E402

execute_from_command_line(["manage.py", *sys.argv[1:]])
