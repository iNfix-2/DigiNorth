"""Brain Break figures for the Behaviour page: counts of members only (never staff or test accounts), never names.

Each figure answers one question the committee asked: do members come back for it, does it lead to Week 1 and to a
team, and where do people get stuck. Stars and time played are never used to judge a member."""
from statistics import median

from django.db.models import Count

from config.behaviour import populations as pop
from config.behaviour.models import Event
from config.engage.models import JoinRequest, Unsubscribe
from config.operations.models import Submission

from . import catalogue
from .models import Attempt, FirstTask, Preference, Reminder, StageProgress


def share(part, whole):
    return f"{round(100 * part / whole)}%" if whole else "–"


def summary(start, end):
    ids = pop.member_ids()
    events = Event.objects.filter(workspace_id__in=ids, at__gte=start, at__lt=end)

    def who(kind, **extra):
        return set(events.filter(kind=kind, **extra).values_list("workspace_id", flat=True))

    players = who("bb_stage_start")
    attempts = Attempt.objects.filter(member_id__in=ids, started__gte=start, started__lt=end)
    finished = attempts.filter(finished__isnull=False)
    seconds = [row for row in finished.values_list("seconds", flat=True) if row]
    days = {}
    for member, moment in finished.values_list("member_id", "finished"):
        days.setdefault(member, set()).add(moment.date())
    hints = list(finished.values_list("hints", flat=True))
    reminders = Reminder.objects.filter(member_id__in=ids, created__gte=start, created__lt=end)
    opened = {source: len(who("bb_link_open", key__endswith=f":{source}")) for source in ("email", "push", "daily")}
    invited, week1 = who("bb_week1_invite"), who("bb_week1_open")
    week1_sent = set(Submission.objects.filter(author_id__in=week1, created__gte=start, created__lt=end,
                                               task__title__istartswith="Week 1").values_list("author_id", flat=True))
    asked = JoinRequest.objects.filter(member_id__in=players, created__gte=start, created__lt=end)
    tasks = FirstTask.objects.filter(member_id__in=ids, created__gte=start, created__lt=end)
    stuck = (attempts.filter(finished__isnull=True).values("game", "level", "stage").annotate(n=Count("id")).order_by("-n")[:5])
    return {
        "members": len(ids),
        "players": len(players), "players_share": share(len(players), len(ids)),
        "back": sum(1 for seen in days.values() if len(seen) >= 2),
        "solved": finished.count(), "started": attempts.count(), "solve_rate": share(finished.count(), attempts.count()),
        "median_seconds": round(median(seconds)) if seconds else "–",
        "no_hint": share(sum(1 for n in hints if n == 0), len(hints)),
        "three_stars": StageProgress.objects.filter(member_id__in=ids, best_at__gte=start, best_at__lt=end, stars=3).count(),
        "reminders": reminders.count(), "by_email": reminders.filter(channel="email").count(), "by_push": reminders.filter(channel="push").count(),
        "opened_email": opened["email"], "opened_push": opened["push"],
        "opted_out": Unsubscribe.objects.filter(workspace_id__in=ids, kind="brainbreak").count()
                     + Preference.objects.filter(member_id__in=ids, email=False).count(),
        "invited": len(invited), "week1_opened": len(week1), "week1_sent": len(week1_sent),
        "asked": asked.count(), "with_role": asked.exclude(role="").count(), "accepted": asked.filter(accepted=True).count(),
        "first_tasks": tasks.count(), "answered": tasks.filter(answered__isnull=False).count(),
        "replied": len(who("bb_first_task_reply")),
        "stuck": [{"label": stage_label(row), "n": row["n"]} for row in stuck],
    }


def stage_label(row):
    try:
        built = catalogue.stage_of(row["game"], row["level"], row["stage"])
    except (KeyError, ValueError):
        return f"{row['game']} {row['level']}-{row['stage']}"
    return f"{catalogue.game(row['game']).title}, level {row['level']} stage {row['stage']}: {built.title}"
