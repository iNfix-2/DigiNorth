"""Small, private portraits from existing profile photos."""

import base64
from io import BytesIO

from PIL import Image

from config.engage.community import visible_people
from config.people.models import Profile


def thumbnail(raw):
    if not raw:
        return None
    try:
        with Image.open(BytesIO(raw), formats=("JPEG",)) as original:
            if original.width * original.height > 12_000_000:
                return None
            picture = original.convert("RGB")
            picture.thumbnail((128, 128))
            output = BytesIO()
            picture.save(output, format="JPEG", quality=80)
            if output.tell() <= 16 * 1024:
                return base64.b64encode(output.getvalue()).decode("ascii")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None
    return None


def counterpart_photos(workspace, people):
    identities = visible_people(workspace).filter(
        pk__in=[person.pk for person in people],
    ).values("identity_id")
    return dict(Profile.objects.filter(
        identity_id__in=identities, photo__isnull=False,
    ).values_list("identity_id", "photo"))
