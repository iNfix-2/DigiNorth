from django.utils.text import slugify
from django.db import IntegrityError, transaction


def build_unique_slug(instance, value: str, *, field_name: str = "slug") -> str:
    """Return a readable slug that is unique for an instance's model."""
    field = instance._meta.get_field(field_name)
    max_length = field.max_length
    base = slugify(value, allow_unicode=True).strip("-") or "untitled"
    base = base[:max_length].rstrip("-") or "untitled"
    candidate = base
    queryset = type(instance).objects.all()
    if instance.pk:
        queryset = queryset.exclude(pk=instance.pk)
    suffix = 2
    while queryset.filter(**{field_name: candidate}).exists():
        tail = f"-{suffix}"
        candidate = f"{base[: max_length - len(tail)].rstrip('-')}{tail}"
        suffix += 1
    return candidate


def save_with_unique_slug(instance, source_value, save_callable):
    """Save a generated slug and retry a concurrent collision safely."""
    if instance.slug:
        return save_callable()
    last_error = None
    for _ in range(5):
        instance.slug = build_unique_slug(instance, source_value)
        try:
            with transaction.atomic():
                return save_callable()
        except IntegrityError as exc:
            last_error = exc
            instance.slug = ""
    raise last_error
