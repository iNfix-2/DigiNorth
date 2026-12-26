from django.conf import settings
from django.core.files.storage import FileSystemStorage


def private_evidence_storage():
    """Return storage that never exposes an unauthenticated public URL."""
    if settings.USE_S3:
        from storages.backends.s3 import S3Storage

        return S3Storage(
            location="private-evidence",
            default_acl="private",
            querystring_auth=True,
            file_overwrite=False,
        )
    return FileSystemStorage(
        location=settings.BASE_DIR / "private_media",
        base_url=None,
    )
