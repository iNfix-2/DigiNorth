"""The community: a feed where people share and reply, weekly challenges, and a directory of who is here.

Everyone signed in can read the feed, post, reply and cheer. Management can pin posts, hide posts or replies and set
challenges. The directory shows each person's name, photo, institution, skills, interests, projects and cohort, never
their email or phone, and anyone can leave it.
"""
from datetime import datetime, time, timedelta
from io import BytesIO

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Exists, F, OuterRef, Prefetch, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from config.accounts.models import Role
from config.dashboard.layout import workspace_context
from config.operations import models as m
from config.operations import services as s
from config.people.models import Profile

from . import points as P
from .models import Challenge, Cheer, Comment, DirectoryChoice, Post

PAGE_SIZE = 15
IMAGE_LIMIT = 5 * 1024 * 1024
POSTS_PER_HOUR, COMMENTS_PER_HOUR = 10, 40
ROLE_NAMES = {Role.MANAGEMENT: "DigiNorth team", Role.AMBASSADOR: "Ambassador", Role.MEMBER: "Member"}


def community_context(request):
    context = workspace_context(request)
    if context is None:
        raise PermissionDenied
    workspace = context["workspace"]
    found = {**context, "active_nav": "Community", "operations_page": True, "community_page": True,
             "can_moderate": can_moderate(workspace), "challenge_now": P.current_challenge(workspace)}
    if workspace.role == Role.MEMBER:
        from .models import Follow
        found["following_projects"] = set(Follow.objects.filter(member=workspace).values_list("project_id", flat=True))
        found["member_page"] = True
    return found


def page_for(context, name):
    """The member design's template for members; the shared one for everyone else."""
    return f"member/pages/{name}.html" if context.get("member_page") else f"engage/{name}.html"


def can_moderate(workspace):
    return workspace.role == Role.MANAGEMENT


def tabs(current, workspace):
    rows = [("feed", "Feed", "Feed", reverse("community-feed"), "message-square"),
            ("members", "Members", "Members", reverse("members"), "users"),
            ("challenges", "Challenges", "Challenges", reverse("challenges"), "flag"),
            ("announcements", "Announcements" if workspace.role == Role.MEMBER else "Announcements and outreach", "News",
             reverse("operations:index", args=["community"]), "megaphone")]
    return [{"key": key, "name": name, "short": short, "url": url, "icon": icon, "current": key == current}
            for key, name, short, url, icon in rows]


def back_to(request, fallback):
    target = request.POST.get("next") or ""
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}) and target.startswith("/"):
        return redirect(target)
    return redirect(fallback)


def my_projects(workspace):
    """Projects this person can post an update for: ones they lead, mentor or are on the team of. Management: all open ones."""
    scoped = m.Project.objects.filter(scope=workspace.scope, demo=workspace.identity.development_only)
    if workspace.role == Role.MANAGEMENT:
        return scoped.filter(Q(opening__closed=None) | Q(lead=workspace)).distinct().order_by("title")
    return scoped.filter(Q(lead=workspace) | Q(mentor=workspace) |
                         Q(roster__participant=workspace, roster__ended=None)).distinct().order_by("title")


# Switch reply_starters: taps under the reply box that start a sentence for the member to finish. Never a whole reply.
REPLY_STARTERS = (("Welcome! I’m also…", "Welcome! I’m also "), ("I’ve seen this at…", "I’ve seen this at "),
                  ("Have you tried…", "Have you tried "), ("One question:…", "One question: "))


def duty_list(workspace):
    from .responders import duty_list as rows
    return rows(workspace)


def reply_starters():
    from config.behaviour.features import for_web
    return [{"label": label, "text": text} for label, text in REPLY_STARTERS] if for_web("reply_starters") else []


def tell(workspace, key, title, body, link, target=0):
    """A notice in DigiNorth (the bell and Notifications). Community notices never send an email on their own."""
    if not workspace.active:
        return
    m.Notice.objects.get_or_create(workspace=workspace, event_key=key[:100], defaults={
        "module": "community", "kind": "community", "target": target, "title": title[:160], "body": body[:2000], "link": link[:500]})


def clean_image(upload):
    """A safe copy of a picture: re-drawn as a JPEG no larger than 1600 pixels, with location and camera details removed."""
    from PIL import Image, ImageOps
    if upload.size > IMAGE_LIMIT:
        raise forms.ValidationError("Choose a picture no larger than 5 MB.")
    try:
        with Image.open(upload, formats=("JPEG", "PNG", "WEBP")) as image:
            image.verify()
        upload.seek(0)
        with Image.open(upload, formats=("JPEG", "PNG", "WEBP")) as image:
            if image.width * image.height > 40_000_000 or getattr(image, "is_animated", False):
                raise ValueError
            picture = ImageOps.exif_transpose(image).convert("RGB")
            picture.thumbnail((1600, 1600))
            result = BytesIO()
            picture.save(result, format="JPEG", quality=82)
            return result.getvalue()
    except (OSError, ValueError, SyntaxError, EOFError, Image.DecompressionBombError):
        raise forms.ValidationError("Choose a JPEG, PNG or WebP picture (not an animation).")


class PostForm(forms.Form):
    body = forms.CharField(max_length=3000, widget=forms.Textarea(attrs={"rows": 3}))
    kind = forms.ChoiceField(choices=[(Post.Kind.UPDATE, "Update"), (Post.Kind.QUESTION, "Question"), (Post.Kind.SHOWCASE, "Show and tell"),
                                      (Post.Kind.PROJECT, "Project update")], required=False)
    link = forms.URLField(max_length=500, required=False, assume_scheme="https")
    image = forms.FileField(required=False)
    project = forms.IntegerField(required=False)

    def clean_image(self):
        upload = self.cleaned_data.get("image")
        return clean_image(upload) if upload else None


def create_post(request, workspace, challenge=None):
    """Make a post from the composer. Returns the post, or None with a message shown."""
    form = PostForm(request.POST, request.FILES)
    if not form.is_valid():
        for errors in form.errors.values():
            messages.error(request, errors[0])
        return None
    if Post.objects.filter(author=workspace, created__gte=timezone.now() - timedelta(hours=1)).count() >= POSTS_PER_HOUR:
        messages.error(request, "That's a lot of posts in one hour. Please wait a little before posting again.")
        return None
    data = form.cleaned_data
    kind = data.get("kind") or Post.Kind.UPDATE
    project = None
    if data.get("project"):
        project = my_projects(workspace).filter(pk=data["project"]).first()
        if project is None:
            messages.error(request, "You can post updates only for projects you're part of.")
            return None
        from .projects import held
        if held(project):
            # Community is seen by everyone: a project waiting for the team's look (or not listed) stays with its team.
            messages.error(request, "Updates show in Community once the DigiNorth team has had a quick look at your project. "
                                    "Until then, use the to-do list to keep your team up to date.")
            return None
        kind = Post.Kind.PROJECT
    elif kind == Post.Kind.PROJECT:
        kind = Post.Kind.UPDATE
    if challenge is not None:
        kind, project = Post.Kind.ENTRY, None
    try:
        with transaction.atomic():
            post = Post.objects.create(author=workspace, kind=kind, body=data["body"].strip(), link=data.get("link") or "",
                                       image=data.get("image"), project=project, challenge=challenge)
    except IntegrityError:
        messages.info(request, "You've already taken part in this challenge. You can reply to other entries.")
        return None
    return post


def feed_rows(workspace, rows):
    """Posts ready to show, in the order given: author, replies, cheers and whether this person cheered.

    rows may be one page of a longer list, so only their ids are taken from it."""
    ids = list(rows.values_list("pk", flat=True))
    visible_comments = Comment.objects.select_related("author__identity__user")
    if not can_moderate(workspace):
        from config.mobile.safety import apart
        visible_comments = apart(visible_comments.filter(hidden=None), workspace)
    found = (Post.objects.filter(pk__in=ids).select_related("author__identity__user", "project", "challenge")
             .annotate(cheer_count=Count("cheers", distinct=True))
             .prefetch_related(Prefetch("comments", queryset=visible_comments, to_attr="shown_comments")).defer("image"))
    order = {pk: index for index, pk in enumerate(ids)}
    posts = sorted(found, key=lambda post: order[post.pk])
    mine = set(Cheer.objects.filter(member=workspace, post__in=[p.pk for p in posts]).values_list("post_id", flat=True))
    from .models import Dismissal
    muted = set(Dismissal.objects.filter(member=workspace, kind="mute", target__in=[p.pk for p in posts]).values_list("target", flat=True))
    with_image = set(Post.objects.filter(pk__in=[p.pk for p in posts], image__isnull=False).values_list("pk", flat=True))
    unlisted = left_directory() - {workspace.identity_id}
    photos = photo_owners([p.author.identity_id for p in posts] + [c.author.identity_id for p in posts for c in p.shown_comments]) - unlisted
    for post in posts:
        post.author_listed = post.author.identity_id not in unlisted
        post.cheered = post.pk in mine
        post.muted = post.pk in muted
        post.has_image = post.pk in with_image
        post.author_photo = post.author.identity_id in photos
        post.author_name = P.name_of(post.author)
        post.role_name = ROLE_NAMES.get(post.author.role, "")
        post.mine = post.author_id == workspace.pk
        for comment in post.shown_comments:
            comment.author_name = P.name_of(comment.author)
            comment.author_photo = comment.author.identity_id in photos
            comment.author_listed = comment.author.identity_id not in unlisted
            comment.mine = comment.author_id == workspace.pk
    # The member design's faces, for every author at once (face_of would otherwise look each one up).
    from config.dashboard.member_home import faces
    faces(workspace, [post.author for post in posts] + [c.author for post in posts for c in post.shown_comments])
    return posts


def left_directory():
    """People who asked to be left out of the member directory: their photo and card are not shown to others."""
    return set(DirectoryChoice.objects.filter(hidden=True).values_list("workspace__identity_id", flat=True))


def photo_owners(identity_ids):
    return set(Profile.objects.filter(identity_id__in=set(identity_ids), photo__isnull=False).values_list("identity_id", flat=True))


def initials(name):
    return "".join(part[0].upper() for part in name.split()[:2]) or "?"


def sidebar(workspace):
    return {"leaders": P.leaderboard(workspace, limit=5), "standing": P.standing(workspace), "week": P.this_week(workspace, limit=5)}


# ---- The feed ----------------------------------------------------------------------------------------------------------

FILTERS = [("foryou", "For you"), ("answer", "Needs an answer"), ("projects", "Projects"), ("challenges", "Challenges"),
           ("all", "Everything"), ("mine", "My posts")]
ALIASES = {"questions": "answer"}   # older emails link to ?show=questions


def for_you(workspace, rows):
    """Posts most likely to matter to this person: their projects and the ones they follow, conversations they're in,
    questions, and pinned posts. Real posts only: if there are too few, the feed says so and shows everything."""
    from .models import Follow
    projects = set(my_projects(workspace).values_list("pk", flat=True)) | set(Follow.objects.filter(member=workspace).values_list("project_id", flat=True))
    talked = set(Comment.objects.filter(author=workspace).values_list("post_id", flat=True))
    return rows.filter(Q(project_id__in=projects) | Q(pk__in=talked) | Q(author=workspace) | Q(kind=Post.Kind.QUESTION) | Q(pinned=True))


def needs_answer(workspace, rows):
    """Recent posts by someone else that nobody else has replied to: questions first, then first posts."""
    since = timezone.now() - timedelta(days=30)
    return (rows.filter(created__gte=since).exclude(author=workspace)
            .annotate(others=Count("comments", filter=Q(comments__hidden=None) & ~Q(comments__author=F("author"))))
            .filter(others=0))


def models_kind_first():
    from django.db.models import Case, IntegerField, Value, When
    return Case(When(kind=Post.Kind.QUESTION, then=Value(0)), default=Value(1), output_field=IntegerField())


def starter(workspace):
    """For a quiet feed: one real question from a staffed project, or the next meeting. Never invented posts."""
    from config.dashboard.member_home import live_questions
    question = live_questions(workspace).filter(project__isnull=False).first()
    if question:
        return {"kind": "question", "item": question}
    from config.operations import policies as policy
    meeting = policy.records(workspace, "meeting").filter(cancelled=False, starts__gte=timezone.now()).order_by("starts").first()
    return {"kind": "meeting", "item": meeting} if meeting else None


def pick_filter(asked):
    """The filter a link or the app asked for, or None if it isn't one."""
    show = ALIASES.get(asked, asked)
    return show if show in dict(FILTERS) else None


def feed_query(workspace, show):
    """One filter of the feed in the website's order, for the website and the phone app alike.

    Returns (rows, thin, quiet): thin means For you had too little and shows everything; quiet means nobody else has
    posted for a week, when the feed offers a real question or the next meeting instead of inventing posts."""
    everything = P.posts_for(workspace)
    rows = {"foryou": lambda: for_you(workspace, everything), "answer": lambda: needs_answer(workspace, everything),
            "projects": lambda: everything.filter(kind=Post.Kind.PROJECT), "challenges": lambda: everything.filter(challenge__isnull=False),
            "mine": lambda: everything.filter(author=workspace)}.get(show, lambda: everything)()
    thin = show == "foryou" and rows.count() < 3
    if thin:
        rows = everything
    ordered = (rows.order_by("-pinned", "-created", "-pk") if show in ("all", "foryou") else
               rows.order_by(models_kind_first(), "-created", "-pk") if show == "answer" else rows.order_by("-created", "-pk"))
    quiet = not everything.filter(created__gte=timezone.now() - timedelta(days=7)).exclude(author=workspace).exists()
    return ordered, thin, quiet


# Easy start (switch post_starters): taps above the post box that fill in a sentence to finish. The words are the
# member's to change; the starter name is only recorded to see which ones help people post.
STARTERS = {
    "hello": ("Say hello", "update", ""),
    "question": ("Ask a question", "question", "I'm stuck on "),
    "learning": ("What I'm learning", "update", "This week I'm learning "),
    "teammate": ("Looking for a teammate", "update", "I'm looking for someone who can help with "),
}


def post_starters(workspace, chosen=""):
    """The starter taps for the member post box, or [] when switched off. Say hello is only offered to someone who has
    never posted, and its words come from what they told us."""
    from config.behaviour.features import feature
    if not feature("post_starters"):
        return []
    from config.dashboard.member_home import hello_text
    rows = []
    for key, (label, kind, text) in STARTERS.items():
        if key == "hello":
            if Post.objects.filter(author=workspace).exists():
                continue
            text = hello_text(workspace) + " "
        rows.append({"key": key, "label": label, "kind": kind, "text": text, "on": key == chosen})
    return rows


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def feed(request):
    context = community_context(request)
    workspace = context["workspace"]
    if request.method == "POST":
        used = request.POST.get("starter", "")[:20]
        wish = " ".join(request.POST.get("hello_wish", "").split())[:300].rstrip(" .")
        if used == "hello" and wish:
            # Easy start: the optional last line of a hello, typed in its own box, joins the hello as a full sentence.
            request.POST = request.POST.copy()
            request.POST["body"] = request.POST.get("body", "").rstrip() + f" One thing I'd like to learn or build here is {wish}."
        post = create_post(request, workspace)
        if post:
            if used in STARTERS:
                from config.behaviour.record import once
                once("post_starter", workspace, "post", post.pk, key=f"post_starter:{post.pk}", detail=used)
            if used == "hello" and request.POST.get("first_step") == "1":
                # First win: the hello was offered with their private first step in it, so that step is now shared.
                from .first_step import link_hello
                link_hello(workspace, post)
            messages.success(request, "Posted. People will see it on the feed, and you'll get a notice when someone replies.")
            return redirect(reverse("community-feed") + f"#post-{post.pk}")
        return redirect(request.POST.get("back") if request.POST.get("back") == reverse("dashboard") else "community-feed")
    show = pick_filter(request.GET.get("show", ""))
    if show is None:
        show = request.session.get("feed_show") if request.session.get("feed_show") in dict(FILTERS) else "foryou"
    else:
        request.session["feed_show"] = show   # the feed opens on the member's last choice next time
    ordered, thin, quiet = feed_query(workspace, show)
    page = Paginator(ordered, PAGE_SIZE).get_page(request.GET.get("page"))
    projects = list(my_projects(workspace))
    chosen = request.GET.get("project", "")
    if context.get("member_page"):
        from config.dashboard.member_home import collaborators
        context["people"] = collaborators(workspace)
        context["compose"] = bool(request.GET.get("compose") or chosen.isdecimal() or request.GET.get("start") in STARTERS)
        context["post_starters"] = post_starters(workspace, request.GET.get("start", ""))
    return render(request, page_for(context, "feed"), {
        **context, **sidebar(workspace), "heading": "Community", "tabs": tabs("feed", workspace),
        "intro": "Share what you're working on, ask for help and cheer each other on.",
        "posts": feed_rows(workspace, page.object_list), "page": page, "show": show, "filters": FILTERS, "thin": thin,
        "starter": starter(workspace) if quiet or not page.object_list else None,
        "duty": duty_list(workspace),
        "projects": projects, "chosen_project": int(chosen) if chosen.isdecimal() else None,
        "my_initials": initials(P.name_of(workspace)), "my_photo": workspace.identity_id in photo_owners([workspace.identity_id]),
    })


@never_cache
@login_required
@require_safe
def post_detail(request, pk):
    context = community_context(request)
    workspace = context["workspace"]
    post = get_object_or_404(P.posts_for(workspace), pk=pk)
    if post.author_id == workspace.pk and Comment.objects.filter(post=post, hidden=None).exclude(author=workspace).exists():
        # Release 1 measure: did the author come back and read the replies to their post?
        from config.behaviour.record import once
        once("reply_seen", workspace, "post", post.pk, key=f"reply_seen:{post.pk}")
    return render(request, page_for(context, "post"), {
        **context, "heading": "Post", "tabs": tabs("feed", workspace), "intro": "",
        "post": feed_rows(workspace, Post.objects.filter(pk=post.pk))[0], "open_replies": True,
    })


@never_cache
@login_required
@require_safe
def post_image(request, pk):
    context = community_context(request)
    raw = P.posts_for(context["workspace"]).filter(pk=pk, image__isnull=False).values_list("image", flat=True).first()
    if not raw:
        raise Http404
    return HttpResponse(bytes(raw), content_type="image/jpeg", headers={
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=86400", "Content-Disposition": "inline; filename=picture.jpg"})


def add_reply(post, workspace, body):
    """Post a reply and tell the post's author and the earlier repliers (not those who muted it). Used by Community and by
    Behavioural Intelligence's Reply & resolve, so a reply from either place is the same record with the same notices."""
    here = reverse("community-post", args=[post.pk])
    comment = Comment.objects.create(post=post, author=workspace, body=body)
    who = P.name_of(workspace)
    snippet = " ".join(body.split())[:140]
    others = {post.author_id: post.author} if post.author_id != workspace.pk else {}
    for earlier in post.comments.exclude(author=workspace).filter(hidden=None).select_related("author"):
        others.setdefault(earlier.author_id, earlier.author)
    from .models import Dismissal
    from config.mobile.safety import blocked_pair
    muted = set(Dismissal.objects.filter(kind="mute", target=post.pk).values_list("member_id", flat=True))
    for person in others.values():
        if person.pk in muted or blocked_pair(person, workspace):
            continue
        mine = person.pk == post.author_id
        tell(person, f"community:comment:{comment.pk}:{person.pk}", f"{who} replied to {'your post' if mine else 'a post you replied to'}",
             snippet, here, target=post.pk)
    return comment


def mark_useful(post, workspace, comment, on):
    """The person who asked says a reply helped (or takes it back). That confirmation is what counts as a useful answer.
    Returns True when the reply is now marked. Used by the website and the phone app."""
    if post.author_id != workspace.pk or comment.author_id == workspace.pk:
        raise PermissionDenied
    if bool(comment.useful) != bool(on):
        comment.useful = timezone.now() if on else None
        comment.save(update_fields=["useful"])
        if comment.useful:
            from . import participation
            participation.record(comment.author, "useful", "comment", comment.pk, at=comment.created, key=f"useful:{comment.pk}")
            tell(comment.author, f"engage:useful:{comment.pk}", f"{P.name_of(workspace)} found your reply useful",
                 " ".join(comment.body.split())[:140], reverse("community-post", args=[post.pk]) + f"#comment-{comment.pk}",
                 target=post.pk)
    return bool(comment.useful)


def cheer(post, workspace, on):
    """Cheer a post or take the cheer back. The author is told once, as on the website, and never about their own."""
    if not on:
        Cheer.objects.filter(post=post, member=workspace).delete()
        return
    try:
        Cheer.objects.get_or_create(post=post, member=workspace)
    except IntegrityError:
        pass
    if post.author_id != workspace.pk:
        tell(post.author, f"community:cheer:{post.pk}:{workspace.pk}", f"{P.name_of(workspace)} cheered your post",
             " ".join(post.body.split())[:140], reverse("community-post", args=[post.pk]), target=post.pk)


@login_required
@require_POST
def act(request):
    """Reply, cheer, delete your own post or reply; for management also pin and hide."""
    context = community_context(request)
    workspace = context["workspace"]
    op = request.POST.get("op", "")
    pk = request.POST.get("post", "")
    comment_pk = request.POST.get("comment", "0") or "0"
    if not pk.isdecimal() or not comment_pk.isdecimal():
        raise Http404
    post = P.posts_for(workspace).filter(pk=pk).first()
    if post is None and op == "delete":
        # A hidden post is out of sight for its author, but they can always delete it.
        post = Post.objects.filter(pk=pk, author=workspace).first()
    if post is None:
        raise Http404
    here = reverse("community-post", args=[post.pk])
    if op == "comment":
        body = request.POST.get("body", "").strip()[:1500]
        if not body:
            messages.error(request, "Write a reply first.")
            return back_to(request, here)
        if Comment.objects.filter(author=workspace, created__gte=timezone.now() - timedelta(hours=1)).count() >= COMMENTS_PER_HOUR:
            messages.error(request, "That's a lot of replies in one hour. Please wait a little before replying again.")
            return back_to(request, here)
        starts = {text.strip() for _, text in REPLY_STARTERS}
        if reply_starters() and body in starts:
            messages.error(request, "Finish the sentence in your own words, then post it.")
            return back_to(request, here)
        first = reply_starters() and post.author_id != workspace.pk and not post.comments.exclude(author_id=post.author_id).exists()
        comment = add_reply(post, workspace, body)
        messages.success(request, f"Thanks. {P.name_of(post.author)} will get a notice that you replied." if first else "Reply posted.")
        return back_to(request, here + f"#comment-{comment.pk}")
    if op == "cheer":
        cheer(post, workspace, not Cheer.objects.filter(post=post, member=workspace).exists())
        return back_to(request, here)
    if op in ("mute", "unmute"):
        from .models import Dismissal
        if op == "mute":
            Dismissal.objects.get_or_create(member=workspace, kind="mute", target=post.pk)
            messages.success(request, "Muted. You won't be told about new replies to this post.")
        else:
            Dismissal.objects.filter(member=workspace, kind="mute", target=post.pk).delete()
            messages.success(request, "You'll be told about new replies again.")
        return back_to(request, here)
    if op == "useful":
        # The person who asked says a reply helped. That confirmation is what counts as a useful answer.
        comment = get_object_or_404(post.comments.filter(hidden=None), pk=comment_pk)
        if mark_useful(post, workspace, comment, not comment.useful):
            messages.success(request, "Marked as useful. They'll be told.")
        return back_to(request, here + f"#comment-{comment.pk}")
    if op == "delete":
        if post.author_id != workspace.pk:
            raise PermissionDenied
        post.delete()
        messages.success(request, "Your post was deleted.")
        return redirect("community-feed")
    if op == "delete-comment":
        comment = get_object_or_404(post.comments, pk=comment_pk, author=workspace)
        comment.delete()
        messages.success(request, "Your reply was deleted.")
        return back_to(request, here)
    if not can_moderate(workspace):
        raise PermissionDenied
    if op in ("pin", "unpin"):
        post.pinned = op == "pin"
        post.save(update_fields=["pinned"])
        s.audit(workspace, f"community-post-{op}", post.pk)
        messages.success(request, "Pinned to the top of the feed." if post.pinned else "No longer pinned.")
    elif op in ("hide", "show"):
        post.hidden, post.hidden_by = (timezone.now(), workspace) if op == "hide" else (None, None)
        post.save(update_fields=["hidden", "hidden_by"])
        s.audit(workspace, f"community-post-{op}", post.pk)
        messages.success(request, "Hidden: only management can see it now." if op == "hide" else "Everyone can see it again.")
    elif op in ("hide-comment", "show-comment"):
        comment = get_object_or_404(post.comments, pk=comment_pk)
        comment.hidden = timezone.now() if op == "hide-comment" else None
        comment.save(update_fields=["hidden"])
        s.audit(workspace, f"community-comment-{op.split('-')[0]}", comment.pk)
        messages.success(request, "Reply hidden." if comment.hidden else "Reply shown again.")
    else:
        raise PermissionDenied
    return back_to(request, here)


# ---- The member directory ------------------------------------------------------------------------------------------------

def split_words(value):
    return [word.strip() for word in (value or "").replace(";", ",").replace("\n", ",").split(",") if word.strip()][:8]


def directory(workspace):
    """One card per person (their highest role), in name order. People who left the directory are not shown."""
    rank = {Role.MANAGEMENT: 0, Role.AMBASSADOR: 1, Role.MEMBER: 2}
    chosen = {}
    for row in P.people(workspace).filter(role__in=rank).select_related("identity__user"):
        best = chosen.get(row.identity_id)
        if best is None or rank[row.role] < rank[best.role]:
            chosen[row.identity_id] = row
    hidden = left_directory()
    identities = list(chosen)
    profiles = {row.identity_id: row for row in Profile.objects.filter(identity_id__in=identities).defer("photo")}
    photos = photo_owners(identities)
    roles = list(chosen.values())
    by_identity = {w.identity_id: w for w in roles}
    projects = {}
    for title, identity_id in m.Project.objects.filter(lead__identity_id__in=identities).values_list("title", "lead__identity_id"):
        projects.setdefault(identity_id, []).append(title)
    for row in (m.ProjectMember.objects.filter(participant__identity_id__in=identities, ended=None)
                .select_related("project", "participant").only("project__title", "participant__identity_id")):
        projects.setdefault(row.participant.identity_id, [])
        if row.project.title not in projects[row.participant.identity_id]:
            projects[row.participant.identity_id].append(row.project.title)
    cohorts = {}
    for identity_id, title in (m.Enrollment.objects.filter(member__identity_id__in=identities)
                               .values_list("member__identity_id", "cohort__title")):
        cohorts.setdefault(identity_id, title)
    since = timezone.now() - timedelta(days=7)
    from .models import Visit
    active = set(Visit.objects.filter(started__gte=since, workspace__identity_id__in=identities).values_list("workspace__identity_id", flat=True))
    totals = P.scores([w.pk for w in roles], since=timezone.now() - timedelta(days=30))
    cards = []
    for identity_id, person in by_identity.items():
        if identity_id in hidden and person.identity_id != workspace.identity_id:
            continue
        profile = profiles.get(identity_id)
        name = P.name_of(person)
        cards.append({"workspace": person, "name": name, "initials": initials(name), "role": ROLE_NAMES[person.role],
                      "staff": person.role != Role.MEMBER, "photo": identity_id in photos,
                      "institution": profile.institution if profile else "", "skills": split_words(profile.skills if profile else ""),
                      "interests": split_words(profile.interests if profile else ""), "projects": projects.get(identity_id, []),
                      "cohort": cohorts.get(identity_id, ""), "active": identity_id in active, "points": totals.get(person.pk, 0),
                      "me": identity_id == workspace.identity_id, "hidden": identity_id in hidden})
    cards.sort(key=lambda card: (not card["me"], card["name"].lower()))
    return cards


def describe(cards):
    """The member design's one line under a name: what the person does here ("Project lead · AFIT Nest")."""
    leads = {}
    for title, identity_id in m.Project.objects.filter(lead__identity_id__in=[card["workspace"].identity_id for card in cards]).order_by("title").values_list("title", "lead__identity_id"):
        leads.setdefault(identity_id, title)
    for card in cards:
        identity_id = card["workspace"].identity_id
        if identity_id in leads:
            card["line"] = f"Project lead · {leads[identity_id]}"
        elif card["staff"]:
            card["line"] = " · ".join(part for part in (card["role"], card["cohort"]) if part)
        elif card["projects"]:
            card["line"] = f"Team member · {card['projects'][0]}"
        else:
            card["line"] = " · ".join(part for part in ((card["skills"] or card["interests"] or [""])[0], card["institution"] or card["cohort"]) if part) or "Member"
    return cards


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def members(request):
    context = community_context(request)
    workspace = context["workspace"]
    if request.method == "POST":
        choice, _ = DirectoryChoice.objects.get_or_create(workspace=workspace)
        choice.hidden = request.POST.get("op") == "hide"
        choice.save()
        messages.success(request, "You're no longer shown in the member directory." if choice.hidden
                         else "You're shown in the member directory again.")
        return redirect("members")
    cards = directory(workspace)
    q = " ".join(request.GET.get("q", "").split())[:80]
    if q:
        words = q.lower().split()
        cards = [card for card in cards if card["me"] or all(
            word in " ".join([card["name"], card["institution"], " ".join(card["skills"]), " ".join(card["interests"]),
                              " ".join(card["projects"])]).lower() for word in words)]
    me = next((card for card in cards if card["me"]), None)
    others = [card for card in cards if not card["me"]]
    if context.get("member_page"):
        from config.dashboard.member_home import faces
        describe(cards)
        faces(workspace, [card["workspace"] for card in cards])
    return render(request, page_for(context, "members"), {
        **context, "heading": "People" if context.get("member_page") else "Community", "tabs": tabs("members", workspace),
        "intro": "Who's here: find people with the skills you need, or people learning the same things as you.",
        "me": me, "cards": others, "q": q, "total": len(others) + (1 if me and not me["hidden"] else 0),
    })


def visible_people(workspace):
    hidden = DirectoryChoice.objects.filter(hidden=True, workspace__identity_id=OuterRef("identity_id"))
    return P.people(workspace).exclude(~Q(identity_id=workspace.identity_id) & Exists(hidden))


def visible_person(workspace, pk):
    return get_object_or_404(visible_people(workspace).select_related("identity__user"), pk=pk)


@never_cache
@login_required
@require_safe
def member_card(request, pk):
    context = community_context(request)
    workspace = context["workspace"]
    person = visible_person(workspace, pk)
    card = next((card for card in directory(workspace) if card["workspace"].identity_id == person.identity_id), None)
    if card is None:
        raise Http404
    posts = feed_rows(workspace, P.posts_for(workspace).filter(author__identity=person.identity).order_by("-created")[:5])
    if context.get("member_page"):
        describe([card])
    return render(request, page_for(context, "member"), {
        **context, "heading": card["name"], "tabs": tabs("members", workspace), "intro": "",
        "card": card, "standing": P.standing(card["workspace"]), "posts": posts,
        "portfolio": __import__("config.engage.portfolio", fromlist=["shared"]).shared(card["workspace"]),
    })


@never_cache
@login_required
@require_safe
def member_photo(request, pk):
    context = community_context(request)
    person = visible_person(context["workspace"], pk)
    raw = Profile.objects.filter(identity=person.identity, photo__isnull=False).values_list("photo", flat=True).first()
    if not raw:
        raise Http404
    return HttpResponse(bytes(raw), content_type="image/jpeg", headers={
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=3600", "Content-Disposition": "inline; filename=photo.jpg"})


# ---- Weekly challenges ---------------------------------------------------------------------------------------------------

@never_cache
@login_required
@require_safe
def challenges(request):
    context = community_context(request)
    workspace = context["workspace"]
    now = timezone.now()
    rows = Challenge.objects.annotate(entry_count=Count("entries", filter=Q(entries__hidden=None), distinct=True))
    entered = set(Post.objects.filter(author=workspace, challenge__isnull=False).values_list("challenge_id", flat=True))
    current = [c for c in rows.filter(starts__lte=now, ends__gt=now).order_by("ends")]
    coming = list(rows.filter(starts__gt=now).order_by("starts")) if can_moderate(workspace) else []
    past = list(rows.filter(ends__lte=now).order_by("-ends")[:12])
    for challenge in current + coming + past:
        challenge.entered = challenge.pk in entered
    return render(request, "engage/challenges.html", {
        **context, "heading": "Community", "tabs": tabs("challenges", workspace),
        "intro": "A small challenge each week. Take part by sharing a post, earn points and keep your streak going.",
        "current": current, "coming": coming, "past": past, "leaders": P.leaderboard(workspace),
        "standing": P.standing(workspace), "rules": P.RULES,
    })


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def challenge(request, pk):
    context = community_context(request)
    workspace = context["workspace"]
    item = get_object_or_404(Challenge, pk=pk)
    now = timezone.now()
    if item.starts > now and not can_moderate(workspace):
        raise Http404
    mine = Post.objects.filter(author=workspace, challenge=item).first()
    if request.method == "POST":
        if not item.is_open(now):
            messages.error(request, "This challenge is closed, so it can't take new entries.")
            return redirect("challenge", pk=item.pk)
        if request.POST.get("do") == "save-only" and problem_challenge(item):
            # Map one problem, "Save it only for me": the first step, private, with no entry yet.
            from .first_step import first_step as save_step
            request.POST = request.POST.copy()
            for name, value in (("who", request.POST.get("body", "")), ("light", "1"), ("audience", "private")):
                request.POST[name] = value
            return save_step(request)
        post = create_post(request, workspace, challenge=item)
        if post:
            if problem_challenge(item):
                from .first_step import adopt_entry
                adopt_entry(workspace, post, request.POST.get("area", ""))
            messages.success(request, f"You're in! +{item.points} points. Your entry is on the feed for everyone to see.")
            return redirect(reverse("challenge", args=[item.pk]) + f"#post-{post.pk}")
        return redirect("challenge", pk=item.pk)
    entries = feed_rows(workspace, P.posts_for(workspace).filter(challenge=item).order_by("-created"))
    # After taking part: one entry nobody has replied to yet, so the member can help someone else next.
    waiting = None
    if mine:
        waiting = (needs_answer(workspace, P.posts_for(workspace).filter(challenge=item)).exclude(pk=mine.pk)
                   .exclude(comments__author=workspace).select_related("author__identity__user").order_by("created").first())
    return render(request, page_for(context, "challenge"), {
        **context, **sidebar(workspace), "heading": item.title, "tabs": tabs("challenges", workspace), "intro": "",
        **challenge_start(workspace, item),
        "item": item, "entries": entries, "mine": mine, "open": item.is_open(now), "upcoming": item.starts > now, "waiting": waiting,
        "my_initials": initials(P.name_of(workspace)), "my_photo": workspace.identity_id in photo_owners([workspace.identity_id]),
    })


def problem_challenge(item):
    """'Map one problem' uses the same one-sentence box as the first step on Home."""
    return item.title.strip().lower().startswith("map one problem")


def challenge_start(workspace, item):
    """Switch challenge_start (website): the true number of members who took part, and for 'Map one problem' the
    first step's area chips and starters, with their saved first step ready to share."""
    from config.behaviour.features import for_web
    if not for_web("challenge_start"):
        return {"start": False}
    taken = (Post.objects.filter(challenge=item, hidden=None).exclude(author__identity__development_only=True)
             .values("author").distinct().count())
    found = {"start": True, "taken": taken, "problem": False}
    if problem_challenge(item):
        from . import first_step as fs
        from .models import FirstStep
        step = FirstStep.objects.filter(workspace=workspace).first()
        found.update({"problem": True, **fs.light_form(workspace), "can_save_only": bool(fs.can_offer(workspace)),
                      "prefill": fs.first_words(workspace, step) if step else ""})
    return found


class ChallengeForm(forms.ModelForm):
    start_day = forms.DateField(label="Starts on", widget=forms.DateInput(attrs={"type": "date"}))
    end_day = forms.DateField(label="Ends on", help_text="It closes at midnight at the end of this day.", widget=forms.DateInput(attrs={"type": "date"}))

    class Meta:
        model = Challenge
        fields = ("title", "brief", "points")
        widgets = {"brief": forms.Textarea(attrs={"rows": 6})}

    def clean(self):
        data = super().clean()
        start, end = data.get("start_day"), data.get("end_day")
        if start and end and end < start:
            raise forms.ValidationError("The end day must be on or after the start day.")
        if data.get("points") is not None and not 1 <= data["points"] <= 50:
            self.add_error("points", "Choose between 1 and 50 points.")
        return data


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def challenge_form(request, pk=None):
    context = community_context(request)
    workspace = context["workspace"]
    if not can_moderate(workspace):
        raise PermissionDenied
    item = get_object_or_404(Challenge, pk=pk) if pk else None
    zone = timezone.get_current_timezone()
    initial = {}
    if item:
        initial = {"start_day": timezone.localtime(item.starts).date(), "end_day": (timezone.localtime(item.ends) - timedelta(seconds=1)).date()}
    else:
        today = timezone.localdate()
        initial = {"start_day": today, "end_day": today + timedelta(days=(6 - today.weekday()) or 7)}
    form = ChallengeForm(request.POST or None, instance=item, initial=initial)
    if request.method == "POST" and form.is_valid():
        row = form.save(commit=False)
        row.starts = timezone.make_aware(datetime.combine(form.cleaned_data["start_day"], time.min), zone)
        row.ends = timezone.make_aware(datetime.combine(form.cleaned_data["end_day"] + timedelta(days=1), time.min), zone)
        if not item:
            row.created_by = workspace
        row.save()
        s.audit(workspace, "community-challenge-" + ("edited" if item else "created"), row.pk, {}, {"title": row.title})
        announce(row)
        messages.success(request, "Challenge saved. " + ("Members have been told it's on." if row.announced else
                                                          "Members will be told on the day it starts."))
        return redirect("challenge", pk=row.pk)
    return render(request, "engage/challenge_form.html", {
        **context, "heading": "Edit challenge" if item else "New challenge", "tabs": tabs("challenges", workspace),
        "intro": "Keep it small: something a member can do in under an hour, and share as a post.", "form": form, "item": item,
    })


def last_day(item):
    local = timezone.localtime(item.ends - timedelta(seconds=1))
    return f"{local:%A} {local.day} {local:%B}"


def announce(item, now=None):
    """Tell everyone a challenge has started, once. Called when it is saved and by the ten-minute job."""
    now = now or timezone.now()
    if item.announced or not item.is_open(now):
        return 0
    with transaction.atomic():
        row = Challenge.objects.select_for_update().get(pk=item.pk)
        if row.announced:
            return 0
        people = P.people(row.created_by).values_list("pk", flat=True)
        link = reverse("challenge", args=[row.pk])
        from config.behaviour.features import feature
        if feature("challenge_start"):
            # The plan's fix 6a: 77 challenge notices were sent and 9 opened. The weekly email's "This week's challenge"
            # and the activity list on Home already show it, so no notice for everyone.
            people = []
        m.Notice.objects.bulk_create([
            m.Notice(workspace_id=pk, module="community", kind="community", target=row.pk, event_key=f"community:challenge:{row.pk}",
                     title=f"New challenge: {row.title}"[:160], body=f"Take part by {last_day(row)} for {row.points} points.",
                     link=link) for pk in people], batch_size=500, ignore_conflicts=True)
        row.announced = now
        row.save(update_fields=["announced"])
        item.announced = now
    return 1


def announce_due(now=None):
    """For the ten-minute job: announce challenges whose start day has come."""
    now = now or timezone.now()
    return sum(announce(item, now) for item in Challenge.objects.filter(announced=None, starts__lte=now, ends__gt=now))
