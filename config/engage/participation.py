"""Counting who contributes, and who comes back to contribute again.

A contribution is something useful a member did: a reply to someone else, a post or challenge entry with real content,
an answer to a project question, feedback on a team's change, a first saved draft of a task, work handed in or revised,
or asking to join a team. Page views, sign-ins, cheers, autosaves and practice accounts never count. Each action counts
once (the key), and no words are copied here.
"""
from django.db import IntegrityError, transaction
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone

from .models import Answer, ChangeReply, Comment, Contribution, JoinRequest, Post

SUBSTANTIAL = 20   # characters: shorter posts and replies ("nice!") are welcome but are not counted


def record(workspace, kind, object_type, object_id, *, at=None, key=None):
    if workspace is None or workspace.identity.development_only or workspace.role != "member":
        return None
    key = (key or f"{kind}:{object_type}:{object_id}:{workspace.pk}")[:120]
    try:
        with transaction.atomic():
            row, _ = Contribution.objects.get_or_create(key=key, defaults={
                "workspace": workspace, "kind": kind, "object_type": object_type, "object_id": object_id, "at": at or timezone.now()})
            return row
    except IntegrityError:
        return None


def substantial(text):
    return len(" ".join((text or "").split())) >= SUBSTANTIAL


@receiver(post_save, sender=Post, dispatch_uid="engage.contribution.post")
def post_saved(sender, instance, created, raw=False, **kwargs):
    if created and not raw and substantial(instance.body):
        record(instance.author, "entry" if instance.challenge_id else "post", "post", instance.pk, at=instance.created)


@receiver(post_save, sender=Comment, dispatch_uid="engage.contribution.comment")
def comment_saved(sender, instance, created, raw=False, **kwargs):
    # Replies to someone else's post count; talking to yourself under your own post does not.
    if created and not raw and substantial(instance.body) and instance.post.author_id != instance.author_id:
        record(instance.author, "reply", "comment", instance.pk, at=instance.created)


@receiver(post_save, sender=Answer, dispatch_uid="engage.contribution.answer")
def answer_saved(sender, instance, created, raw=False, **kwargs):
    if not raw:
        record(instance.member, "answer", "question", instance.question_id, at=instance.created)


@receiver(post_save, sender=ChangeReply, dispatch_uid="engage.contribution.feedback")
def feedback_saved(sender, instance, created, raw=False, **kwargs):
    if created and not raw and substantial(instance.body):
        record(instance.member, "feedback", "changereply", instance.pk, at=instance.created)


@receiver(post_save, sender=JoinRequest, dispatch_uid="engage.contribution.join")
def join_saved(sender, instance, created, raw=False, **kwargs):
    if created and not raw:
        record(instance.member, "join", "project", instance.project_id, at=instance.created)


def submission_saved(sender, instance, created, raw=False, **kwargs):
    if created and not raw:
        kind = "submission" if instance.version == 1 else "revision"
        record(instance.author, kind, "task", instance.task_id, at=instance.created,
               key=f"{kind}:task:{instance.task_id}:v{instance.version}:{instance.author_id}")


def connect():
    from config.operations.models import Submission
    post_save.connect(submission_saved, sender=Submission, dispatch_uid="engage.contribution.submission")
