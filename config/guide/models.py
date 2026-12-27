"""What the workspace says to help people: page explanations, tours, help articles, terms and next-step wording.
Management edits all of it on the Guidance page, so none of it needs a code change."""
from django.core.exceptions import ValidationError
from django.db import models

from config.accounts.models import EmailIdentity, Role

ROLES = [("", "Everyone"), *Role.choices]


def safe_link(value):
    """A page on this site (/work/) or a web address (https://...). Anything else, such as javascript:, could run code when clicked."""
    if not value:
        return
    if value.startswith("/") and not value.startswith(("//", "/\\")):
        return
    if value.lower().startswith(("https://", "http://")):
        return
    raise ValidationError("Use a page on this site starting with /, such as /work/, or a web address starting with https://.")


class PageGuide(models.Model):
    """Where am I, what can I do here, and what to do next, for one page."""
    key = models.SlugField(max_length=60, help_text="The page this explains, for example work, campaigns or task.")
    role = models.CharField(max_length=20, blank=True, choices=ROLES, help_text="Leave as Everyone unless this role needs different words.")
    title = models.CharField(max_length=120)
    purpose = models.CharField(max_length=300, help_text="One sentence: what this page is for. Put a term in double square brackets, such as [[cohort]], to explain it.")
    can_do = models.TextField("What you can do here", blank=True, help_text="One thing per line.")
    next_label = models.CharField("Next step button", max_length=60, blank=True)
    next_url = models.CharField("Next step address", max_length=300, blank=True, validators=[safe_link], help_text="A page on this site, such as /work/?tab=mine.")
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("key", "role")
        constraints = [models.UniqueConstraint(fields=("key", "role"), name="guide_page_role")]

    def __str__(self):
        return f"{self.title} ({self.get_role_display()})"


class Term(models.Model):
    """A word that may need explaining, shown with an ⓘ beside it."""
    key = models.SlugField(max_length=40, unique=True)
    name = models.CharField(max_length=80)
    meaning = models.CharField(max_length=300)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class HelpArticle(models.Model):
    title = models.CharField(max_length=160, help_text="Write it as people ask it, such as How do I submit my task?")
    body = models.TextField(help_text="Short paragraphs. Start a line with - for a bullet.")
    keywords = models.CharField(max_length=300, blank=True, help_text="Other words people might search with.")
    pages = models.CharField(max_length=300, blank=True, help_text="Page keys where it is most useful, separated by spaces. Leave empty for everywhere.")
    roles = models.CharField(max_length=60, blank=True, help_text="member, ambassador or management, separated by spaces. Leave empty for everyone.")
    faq = models.BooleanField("Frequently asked", default=False)
    video_url = models.URLField("Video tutorial", blank=True)
    link_label = models.CharField(max_length=60, blank=True)
    link_url = models.CharField("Link address", max_length=300, blank=True, validators=[safe_link], help_text="A page in the workspace, such as /work/, or a full web address.")
    order = models.PositiveSmallIntegerField(default=100)
    published = models.BooleanField(default=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("order", "title")

    def __str__(self):
        return self.title


class TourStep(models.Model):
    """One stop on a guided tour. The welcome tour runs on the home page; others belong to one page."""
    tour = models.SlugField(max_length=60, help_text="welcome for the first-visit tour, or a page key for a tour of that page.")
    role = models.CharField(max_length=20, blank=True, choices=ROLES)
    order = models.PositiveSmallIntegerField(default=10)
    target = models.CharField(max_length=200, blank=True, help_text="What to point at, as a CSS selector such as [data-tour=nav-work]. Leave empty for a message in the middle.")
    title = models.CharField(max_length=120)
    text = models.CharField(max_length=400)

    class Meta:
        ordering = ("tour", "order", "pk")

    def __str__(self):
        return f"{self.tour} {self.order}: {self.title}"


class Suggestion(models.Model):
    """The words for a recommended next step that does not name a particular record."""
    key = models.SlugField(max_length=60, unique=True)
    situation = models.CharField(max_length=160, help_text="When this is shown.")
    title = models.CharField(max_length=120)
    detail = models.CharField(max_length=300)
    label = models.CharField("Button", max_length=60)
    minutes = models.PositiveSmallIntegerField("Minutes it takes", null=True, blank=True)

    class Meta:
        ordering = ("key",)

    def __str__(self):
        return self.situation


class GuideProgress(models.Model):
    """What one person has seen and chosen, kept with their account so it follows them to any device."""
    identity = models.OneToOneField(EmailIdentity, on_delete=models.CASCADE, related_name="guide")
    welcomed = models.DateTimeField(null=True)
    tours = models.JSONField(default=dict)
    folded = models.JSONField(default=list)
    checklist_hidden = models.BooleanField(default=False)
    drafts = models.JSONField(default=dict)


class GuideEvent(models.Model):
    """One thing someone did with the guidance, to see where people stop or get stuck."""
    identity = models.ForeignKey(EmailIdentity, null=True, on_delete=models.SET_NULL, related_name="+")
    role = models.CharField(max_length=20, blank=True)
    kind = models.CharField(max_length=30)
    page = models.CharField(max_length=60, blank=True)
    detail = models.CharField(max_length=200, blank=True)
    step = models.SmallIntegerField(null=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=("kind", "created"))]
