"""Community in the phone app, the website's way (app capability feed_filters).

The same filters, order, pinned posts, starters and words as the website's feed (engage/community.py), so a member sees
one Community in both places. Builds that don't declare feed_filters keep the earlier newest-first list in member.py.
Nothing here invents a post, a reply or a count: an empty or quiet feed says so, and offers a real question or the
next meeting instead."""
from django.contrib.messages import get_messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404

from config.behaviour.features import app_can
from config.behaviour.record import once
from config.engage import community, first_step, points
from config.engage.models import Comment, Dismissal, Follow, Post
from config.engage.projects import held
from config.engage.templatetags.member_shell import since

from .api import Problem, check
from .safety import apart

POSTED = "Posted. People will see it on the feed, and you'll get a notice when someone replies."


def showcase_of(post):
    return getattr(getattr(post, "contribution", None), "pk", None)


def comment_row(post, comment):
    return {
        "id": comment.pk,
        "author": comment.author_name,
        "body": comment.body,
        "mine": comment.mine,
        "created": comment.created,
        "when": since(comment.created),
        "useful": bool(comment.useful),
        "canMarkUseful": post.mine and not comment.mine,
    }


def rows_for(ws, posts, thread=False):
    """The website's post rows (community.feed_rows) in the app's shape. Replies are the ones every member may see:
    not hidden, and not between people who blocked each other, whoever is asking."""
    posts = community.feed_rows(ws, posts)
    ids = [post.pk for post in posts]
    allowed = set(apart(Comment.objects.filter(post__in=ids, hidden=None), ws).values_list("pk", flat=True))
    following = set(Follow.objects.filter(member=ws).values_list("project_id", flat=True))
    shown = {}
    for post in posts:
        shown[post.pk] = [c for c in post.shown_comments if c.pk in allowed]
    return [
        {
            "id": post.pk,
            "author": post.author_name,
            "role": post.role_name,
            "body": post.body,
            "has_image": post.has_image,
            "created": post.created,
            "when": since(post.created),
            "mine": post.mine,
            "kind": post.kind,
            "kindLabel": post.get_kind_display(),
            "pinned": post.pinned,
            "hidden": bool(post.hidden),
            "muted": post.muted,
            "cheers": post.cheer_count,
            "cheered": post.cheered,
            "count": len(shown[post.pk]),
            "link": post.link,
            "project": {"id": post.project_id, "title": post.project.title, "following": post.project_id in following}
            if post.project_id else None,
            "challenge": {"id": post.challenge_id, "title": post.challenge.title} if post.challenge_id else None,
            "showcase": showcase_of(post),
            "comments": [comment_row(post, c) for c in shown[post.pk]] if thread else [],
        }
        for post in posts
    ]


def starter_row(ws):
    """The website's card for a quiet or empty feed: a real question from a staffed project, or the next meeting."""
    found = community.starter(ws)
    if not found:
        return None
    item = found["item"]
    if found["kind"] == "question":
        return {"kind": "question", "id": item.pk, "tag": f"A question from {item.project.title}", "title": item.prompt,
                "label": f"Answer in {item.minutes} min", "route": f"question:{item.pk}"}
    return {"kind": "meeting", "id": item.pk, "tag": "Next get-together", "title": item.title, "starts": item.starts,
            "label": "See the details", "route": f"event:{item.pk}"}


def composer_projects(ws):
    """Projects this member can post an update for, leaving out ones still waiting for the team's look."""
    return [{"id": p.pk, "title": p.title} for p in community.my_projects(ws) if not held(p)]


def feed(request, ws):
    show = community.pick_filter(request.GET.get("show", "")) or "foryou"
    ordered, thin, quiet = community.feed_query(ws, show)
    page = Paginator(ordered, community.PAGE_SIZE).get_page(request.GET.get("page"))
    return {
        "filters": [[key, label] for key, label in community.FILTERS],
        "show": show,
        "thin": thin,
        "page": page.number,
        "pages": page.paginator.num_pages,
        "starter": starter_row(ws) if quiet or not page.object_list else None,
        "starters": community.post_starters(ws) if app_can("post_starters") else [],
        "projects": composer_projects(ws),
        "items": rows_for(ws, page.object_list),
    }


def thread(ws, pk):
    post = get_object_or_404(points.posts_for(ws), pk=pk)
    if post.author_id == ws.pk and Comment.objects.filter(post=post, hidden=None).exclude(author=ws).exists():
        # The website's Release 1 measure: did the author come back and read the replies to their post?
        once("reply_seen", ws, "post", post.pk, key=f"reply_seen:{post.pk}")
    return {
        "items": rows_for(ws, Post.objects.filter(pk=post.pk), thread=True),
        "replyStarters": community.reply_starters(),
    }


def refused(request, fallback):
    """The first reason the website's composer gave for not posting, so the app can show the same words."""
    for message in get_messages(request):
        return str(message)
    return fallback


def create(request, ws, d):
    """A post from the app's composer, handled as the website's feed handles one: the post type, a project, a starter's
    name (only recorded, to see which starters help people post) and the hello's optional last line."""
    kind = d.get("kind") or "update"
    check(kind in ("question", "update", "showcase"), "Choose a post type.", 422)
    used = d.get("starter", "")[:20]
    wish = " ".join(d.get("wish", "").split())[:300].rstrip(" .")
    fields = request.POST.copy()
    if used == "hello" and wish:
        fields.setlist("body", [d.get("body", "").rstrip() + f" One thing I'd like to learn or build here is {wish}."])
    request.POST = fields
    post = community.create_post(request, ws)
    if not post:
        raise Problem(422, refused(request, "Check your post or wait before posting again."))
    if used in community.STARTERS:
        once("post_starter", ws, "post", post.pk, key=f"post_starter:{post.pk}", detail=used)
    if used == "hello" and d.get("first_step") == "1":
        first_step.link_hello(ws, post)
    return {"id": post.pk, "message": POSTED}


def act(ws, post, op, d):
    """This helped, mute, and deleting your own post or reply: the website's post menu and reply buttons."""
    if op == "useful":
        comment = get_object_or_404(post.comments.filter(hidden=None), pk=int(d["comment"]))
        on = community.mark_useful(post, ws, comment, d.get("on") == "yes")
        return {"useful": on, "message": "Marked as useful. They'll be told." if on else "No longer marked useful."}
    if op == "mute":
        if d.get("on") == "yes":
            Dismissal.objects.get_or_create(member=ws, kind="mute", target=post.pk)
            return {"muted": True, "message": "Muted. You won't be told about new replies to this post."}
        Dismissal.objects.filter(member=ws, kind="mute", target=post.pk).delete()
        return {"muted": False, "message": "You'll be told about new replies again."}
    if op == "delete-reply":
        get_object_or_404(post.comments, pk=int(d["comment"]), author=ws).delete()
        return {"message": "Your reply was deleted."}
    return None


def delete(ws, pk):
    """Delete your own post. A hidden post is out of sight for its author, but they can always delete it."""
    post = get_object_or_404(Post.objects.filter(author=ws), pk=pk)
    post.delete()
    return {"message": "Your post was deleted."}
