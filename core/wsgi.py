"""
WSGI entry point kept for the existing diginorth.service unit.

The DigiNorth dashboard now lives in the ``config`` project, so this module
simply forwards to ``config.wsgi``. The service ExecStart references
``core.wsgi:application`` and cannot be changed without root access.
"""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

application = get_wsgi_application()
