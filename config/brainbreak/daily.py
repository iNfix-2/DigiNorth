"""Today's Brain Break: one featured game per Lagos date, and each member's own next stage in it.

The games take turns in catalogue order, all 15 before any repeats, unless management has chosen one for the date. The
stage is the member's next unlocked, unfinished one; a member who has cleared the game gets a replay challenge. The
choice is saved for the member and date, so the email, the push and Home all open the same puzzle, and an old link
still works later.
"""
from datetime import date, datetime
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.urls import reverse

from . import catalogue
from .engine import current, games, skipped, stars_of
from .models import DailyPick, Featured

LAGOS = ZoneInfo("Africa/Lagos")
CYCLE_START = date(2027, 1, 1)


def today(now=None):
    return (now or datetime.now(LAGOS)).astimezone(LAGOS).date()


def featured(day):
    """The game for a date: management's choice if it's published, otherwise the next in the 15-game rotation."""
    live = games()
    if not live:
        return None
    chosen = Featured.objects.filter(day=day).values_list("game", flat=True).first()
    if chosen and any(game.id == chosen for game in live):
        return catalogue.game(chosen)
    slots = len(catalogue.GAMES) if len(catalogue.GAMES) >= 15 else 15
    start = (day - CYCLE_START).days % slots
    numbers = {game.number: game for game in live}
    for step in range(slots):
        number = (start + step) % slots + 1
        if number in numbers:
            return numbers[number]
    return live[0]


def choose(member, game):
    """(level, stage, replay): the next unlocked unfinished stage, or a replay challenge once the game is cleared."""
    stars, skip = stars_of(member, game.id), skipped(game.id)
    now = current(stars, skip)
    if now:
        return now[0], now[1], False
    weaker = next((key for key in catalogue.order() if stars.get(key, 0) < 3 and key not in skip), None)
    level, stage = weaker or catalogue.order()[-1]
    return level, stage, True


def pick(member, day=None):
    """The saved pick for this member and date, made on first ask. None when no game is published."""
    day = day or today()
    found = DailyPick.objects.filter(member=member, day=day).first()
    if found:
        return found
    game = featured(day)
    if game is None:
        return None
    level, stage, replay = choose(member, game)
    try:
        with transaction.atomic():
            return DailyPick.objects.create(member=member, day=day, game=game.id, level=level, stage=stage, replay=replay)
    except IntegrityError:
        return DailyPick.objects.get(member=member, day=day)


def done(member, row):
    """Has the member solved the picked stage on or after its date? Then today's reminder isn't needed."""
    from .models import Attempt
    since = datetime.combine(row.day, datetime.min.time(), tzinfo=LAGOS)
    return Attempt.objects.filter(member=member, game=row.game, level=row.level, stage=row.stage, finished__gte=since,
                                  stars__isnull=False).exists()


def link(row, source="email"):
    return reverse("brainbreak:daily", args=[row.day.isoformat()]) + f"?from={source}"


def stage_url(game_id, level, stage, source=""):
    url = reverse("brainbreak:play", args=[game_id, level, stage])
    return url + (f"?from={source}" if source else "")


def card(member, day=None):
    """What Home and the library show for today: the game, the stage and whether it's done."""
    row = pick(member, day)
    if row is None:
        return None
    game = catalogue.game(row.game)
    built = catalogue.stage_of(row.game, row.level, row.stage)
    solved = done(member, row)
    return {"game": game, "level": row.level, "stage": row.stage, "title": built.title, "replay": row.replay,
            "solved": solved, "url": stage_url(row.game, row.level, row.stage, "home"),
            "levelName": catalogue.LEVEL_NAMES[row.level]}
