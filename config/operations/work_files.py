import logging
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import PurePath
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from PIL import Image
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import storages

logger = logging.getLogger(__name__)
saved_files = ContextVar("work_saved_files", default=None)

IMAGES = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}
OFFICE = {".docx": "word/document.xml", ".xlsx": "xl/workbook.xml", ".pptx": "ppt/presentation.xml"}


def private_storage():
    return storages["work_private"]


def validate_upload(upload):
    name = upload.name
    suffix = PurePath(name).suffix.lower()
    if (not name or len(name) > 140 or any(character in name for character in '/\\:<>"|?*')
            or any(ord(character) < 32 or ord(character) == 127 for character in name)):
        raise ValidationError("Choose a file with a safe filename of up to 140 characters.")
    if not 0 < upload.size <= settings.DIGINORTH_WORK_FILE_MAX_BYTES:
        raise ValidationError("The file is empty or exceeds the upload size limit.")
    valid = False
    try:
        if suffix in IMAGES:
            with Image.open(upload, formats=[IMAGES[suffix]]) as image:
                if image.width * image.height <= 25_000_000:
                    image.verify()
                    upload.seek(0)
                    with Image.open(upload, formats=[IMAGES[suffix]]) as decoded:
                        decoded.load()
                    valid = True
        elif suffix in OFFICE:
            with ZipFile(upload) as archive:
                entries = archive.infolist()
                names = set(archive.namelist())
                valid = (
                    len(entries) <= 2000 and sum(item.file_size for item in entries) <= 100 * 1024 * 1024
                    and not any("vbaproject" in name.lower() for name in names)
                    and {"[Content_Types].xml", OFFICE[suffix]} <= names
                    and archive.testzip() is None
                )
        elif suffix == ".pdf":
            header = upload.read(8)
            upload.seek(max(0, upload.size - 1024))
            valid = header.startswith(b"%PDF-") and upload.read().rstrip().endswith(b"%%EOF")
        elif suffix == ".txt":
            value = upload.read().decode("utf-8")
            valid = all(character.isprintable() or character in "\r\n\t" for character in value)
    except (BadZipFile, OSError, ValueError, RuntimeError, NotImplementedError, Image.DecompressionBombError):
        valid = False
    finally:
        upload.seek(0)
    if not valid:
        raise ValidationError("Choose a valid PDF, DOCX, XLSX, PPTX, TXT, JPEG, PNG or WebP file.")


@contextmanager
def cleanup_on_failure():
    files = []
    token = saved_files.set(files)
    try:
        yield
    except BaseException:
        for storage, name in files:
            try:
                storage.delete(name)
            except OSError:
                logger.exception("Could not remove rolled-back work attachment %s", name)
        raise
    finally:
        saved_files.reset(token)


def save_uploads(uploads, **parent):
    from .models import Evidence

    for upload in uploads:
        validate_upload(upload)
        item = Evidence(filename=upload.name, **parent)
        item.file.save(f"{uuid4().hex}{PurePath(upload.name).suffix.lower()}", upload, save=False)
        files = saved_files.get()
        if files is not None:
            files.append((item.file.storage, item.file.name))
        item.save()
