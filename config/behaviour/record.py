"""Writing behavioural events. Never raises: a measurement must not break the page a member is using."""
import logging

from django.db import IntegrityError, transaction

log = logging.getLogger(__name__)


def once(kind, workspace=None, object_type="", object_id=None, *, key=None, detail=""):
    """Record an occasion. With a key it is recorded once, however often it happens; returns True the first time."""
    from .models import Event
    try:
        with transaction.atomic():
            if key:
                _row, made = Event.objects.get_or_create(key=key[:120], defaults={
                    "workspace": workspace, "kind": kind[:40], "object_type": object_type[:20], "object_id": object_id,
                    "detail": detail[:200]})
                return made
            Event.objects.create(workspace=workspace, kind=kind[:40], object_type=object_type[:20], object_id=object_id, detail=detail[:200])
            return True
    except IntegrityError:
        return False
    except Exception:  # noqa: BLE001 - measuring must never stop the page
        log.exception("Could not record behaviour event %s", kind)
        return False
