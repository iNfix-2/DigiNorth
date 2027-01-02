"""Meeting flyers: checked, resized and stored once, then shown on the homepage, the member pages and the phone app.

Each flyer is kept as two WebP pictures, a full one and a small one. The address holds an unguessable name, like the
pictures in DigiNorth Mail, so the homepage and the app can both load it without signing in. A new flyer gets a new
address, so nobody sees an old one from their browser's memory.
"""
from io import BytesIO
from uuid import UUID, uuid4

from django import forms
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.http import Http404, HttpResponse
from django.urls import reverse
from django.utils.html import format_html
from django.views.decorators.http import require_safe
from PIL import Image, ImageOps

from .work_files import logger, private_storage, saved_files

FORMATS = ("JPEG", "PNG", "WEBP")
MAX_BYTES, MAX_PIXELS = 10 * 1024 * 1024, 40_000_000
SIZES = {"full": (1080, 1920), "small": (480, 860)}
HINT = "JPEG, PNG or WebP, up to 10 MB. An upright flyer (3:4) fits best."


def path(key, size):
    return f"flyers/{key.hex}{'-small' if size == 'small' else ''}.webp"


def key_of(name):
    try:
        return UUID(hex=(name or "").removeprefix("flyers/").removesuffix(".webp"))
    except ValueError:
        return None


def address(name, size):
    key = key_of(name)
    return reverse("meeting-flyer", args=[key, size]) if key else ""


def render(upload):
    """The two pictures to keep, as bytes. Raises ValidationError in plain words when the file can't be used."""
    if not 0 < upload.size <= MAX_BYTES:
        raise ValidationError("Choose a flyer of up to 10 MB.")
    try:
        upload.seek(0)
        with Image.open(upload, formats=FORMATS) as image:
            if image.width * image.height > MAX_PIXELS:
                raise ValidationError("This flyer is too large. Save a smaller copy and try again.")
            picture = ImageOps.exif_transpose(image).convert("RGBA")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise ValidationError("Choose a JPEG, PNG or WebP picture.") from error
    finally:
        upload.seek(0)
    page = Image.new("RGB", picture.size, "white")
    page.paste(picture, mask=picture.getchannel("A"))
    made = {}
    for size, box in SIZES.items():
        copy, out = page.copy(), BytesIO()
        copy.thumbnail(box, Image.Resampling.LANCZOS)
        copy.save(out, "WEBP", quality=84, method=5)
        made[size] = out.getvalue()
    return made


def forget(name):
    key = key_of(name)
    for size in SIZES if key else ():
        try:
            private_storage().delete(path(key, size))
        except OSError:
            logger.exception("Could not remove a replaced flyer")


def put(meeting, upload):
    """Give the meeting this flyer, or none when upload is False. Call inside a transaction, then save the meeting."""
    old = meeting.flyer.name
    if upload:
        key, storage = uuid4(), private_storage()
        for size, data in render(upload).items():
            name = storage.save(path(key, size), ContentFile(data))
            files = saved_files.get()
            if files is not None:
                files.append((storage, name))
        meeting.flyer.name = path(key, "full")
    else:
        meeting.flyer.name = ""
    if old:
        transaction.on_commit(lambda: forget(old))


class FlyerInput(forms.ClearableFileInput):
    """A file box that shows the flyer in use, with a tick box to remove it."""

    def __init__(self, current="", **kwargs):
        super().__init__(**kwargs)
        self.current = current

    def render(self, name, value, attrs=None, renderer=None):
        box = forms.FileInput(self.attrs).render(name, None, attrs, renderer)
        if not self.current:
            return box
        clear = self.clear_checkbox_name(name)
        return format_html(
            '<span class="flyer-now"><img src="{}" alt="The flyer in use"><label class="choice">'
            '<input type="checkbox" name="{}" id="id_{}"><span>Remove this flyer</span></label></span>{}',
            self.current, clear, clear, box)


class FlyerField(forms.FileField):
    def __init__(self, current="", **kwargs):
        super().__init__(required=False, label="Flyer", widget=FlyerInput(current, attrs={"accept": "image/jpeg,image/png,image/webp"}),
                         help_text=("Choose a picture to replace this flyer. " if current else "") + HINT, **kwargs)

    def clean(self, data, initial=None):
        upload = super().clean(data, initial)
        if upload:
            render(upload)
        return upload


@require_safe
def picture(request, key, size):
    from .models import Meeting

    if size not in SIZES or not Meeting.objects.filter(flyer=path(key, "full")).exists():
        raise Http404
    try:
        with private_storage().open(path(key, size)) as file:
            data = file.read()
    except FileNotFoundError as error:
        raise Http404 from error
    return HttpResponse(data, content_type="image/webp", headers={
        "Cache-Control": "public, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'"})


@require_safe
def share_picture(request, key):
    """A JPEG copy of the flyer for link previews (WhatsApp and others show JPEG more reliably than WebP)."""
    from .models import Meeting

    if not Meeting.objects.filter(flyer=path(key, "full")).exists():
        raise Http404
    try:
        with private_storage().open(path(key, "full")) as file, Image.open(file, formats=("WEBP",)) as image:
            picture = image.convert("RGB")
    except (FileNotFoundError, OSError, ValueError) as error:
        raise Http404 from error
    picture.thumbnail((600, 800), Image.Resampling.LANCZOS)
    out = BytesIO()
    picture.save(out, "JPEG", quality=82, optimize=True, progressive=True)
    return HttpResponse(out.getvalue(), content_type="image/jpeg", headers={
        "Cache-Control": "public, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'"})
