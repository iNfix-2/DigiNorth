"""Playing Brain Break: who may play, what's unlocked, saving moves, hints and judging a solve.

The server is the judge. A client sends its moves; they are replayed from the stage's start under its rules. Stars come
from that replay: one for a solve, a second for no hints, a third for also meeting the published target. The best result
per stage is kept, a weaker replay never lowers it, and completing twice never counts twice.
"""
from dataclasses import dataclass

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from config.accounts.models import Role, RoleAssignment
from config.behaviour.record import once

from . import catalogue
from .catalogue import Invalid
from .models import Attempt, GameState, PilotCohort, StageProgress

SWITCH = "brain_break"        # the member experience
REMIND = "bb_remind"          # the daily email and push
SUGGEST = "bb_suggest"        # Week 1 suggestions and project matches from a game


class Locked(Exception):
    """The stage isn't open to this member yet."""


class Stale(Exception):
    """A newer save exists (another device, or a repeated tap). Carries the server's attempt."""
    def __init__(self, attempt):
        super().__init__("A newer save exists.")
        self.attempt = attempt


def on(key=SWITCH):
    from config.behaviour.features import feature
    return feature(key)


def can_play(workspace):
    """Members only, with the switch on, and in a pilot cohort when management has named any."""
    if workspace is None or workspace.role != Role.MEMBER or not workspace.active or not on():
        return False
    pilots = list(PilotCohort.objects.values_list("cohort_id", flat=True))
    if not pilots:
        return True
    from config.operations.models import Cohort
    return Cohort.objects.filter(pk__in=pilots, enrollments__member__identity=workspace.identity).exists()


def retired():
    """{(game, level, stage)} retired by management; (game, 0, 0) retires the whole game."""
    return set(GameState.objects.filter(retired__isnull=False).values_list("game", "level", "stage"))


def games(out=None):
    out = retired() if out is None else out
    return [game for game in catalogue.GAMES if (game.id, 0, 0) not in out]


def stage_open(game_id, level, stage, out=None):
    out = retired() if out is None else out
    return (game_id, 0, 0) not in out and (game_id, level, stage) not in out


def stars_of(member, game_id):
    """{(level, stage): best stars} for one member and game."""
    return {(row.level, row.stage): row.stars for row in StageProgress.objects.filter(member=member, game=game_id)}


def skipped(game_id, out=None):
    """{(level, stage)} retired in this game. A retired stage is stepped over: it never blocks the next one."""
    out = retired() if out is None else out
    return {(level, stage) for game, level, stage in out if game == game_id and level}


def unlocked(stars, level, stage, skip=frozenset()):
    earlier = catalogue.before(level, stage)
    while earlier is not None and earlier in skip:
        earlier = catalogue.before(*earlier)
    return earlier is None or earlier in stars


def current(stars, skip=frozenset()):
    """The first stage in play not yet solved (the next unlocked one), or None when the whole game is solved."""
    return next((key for key in catalogue.order() if key not in stars and key not in skip), None)


def after(level, stage, skip=frozenset()):
    """The next stage in play after this one, or None."""
    following = catalogue.after(level, stage)
    while following is not None and following in skip:
        following = catalogue.after(*following)
    return following


def game_summary(member, game, stars=None, skip=None):
    stars = stars_of(member, game.id) if stars is None else stars
    now = current(stars, skipped(game.id) if skip is None else skip)
    total = len(catalogue.order())
    return {"id": game.id, "number": game.number, "title": game.title, "skill": game.skill, "blurb": game.blurb,
            "minutes": game.minutes, "stars": sum(stars.values()), "maxStars": total * 3, "solved": len(stars),
            "stages": total, "mastered": now is None, "started": bool(stars),
            "level": (now or (len(catalogue.LEVELS), catalogue.STAGES_PER_LEVEL))[0],
            "stage": (now or (len(catalogue.LEVELS), catalogue.STAGES_PER_LEVEL))[1],
            "levelName": catalogue.LEVEL_NAMES[(now or (len(catalogue.LEVELS), 1))[0]]}


def level_map(member, game):
    stars, out = stars_of(member, game.id), retired()
    skip = skipped(game.id, out)
    now = current(stars, skip)
    levels = []
    for number, name, goal in catalogue.LEVELS:
        rows = []
        for stage in range(1, catalogue.STAGES_PER_LEVEL + 1):
            built = catalogue.stage_of(game.id, number, stage)
            state = ("done" if (number, stage) in stars else "current" if (number, stage) == now
                     else "open" if unlocked(stars, number, stage, skip) else "locked")
            if not stage_open(game.id, number, stage, out):
                state = "retired"
            rows.append({"level": number, "stage": stage, "title": built.title, "state": state,
                         "stars": stars.get((number, stage), 0)})
        levels.append({"level": number, "name": name, "goal": goal, "stages": rows,
                       "stars": sum(stars.get((number, s), 0) for s in range(1, catalogue.STAGES_PER_LEVEL + 1))})
    return {"game": game_summary(member, game, stars, skip), "levels": levels,
            "unlockRule": "Solve a stage to open the next one. Stage 5 opens the next level."}


def require(member, game_id, level, stage):
    """The stage, if it exists, is published and is unlocked for this member. Raises Locked or returns the Stage."""
    found = catalogue.game(game_id)
    built = catalogue.stage_of(game_id, level, stage) if found else None
    if built is None or not stage_open(game_id, level, stage):
        raise Locked("This stage isn't available.")
    if not unlocked(stars_of(member, game_id), level, stage, skipped(game_id)):
        raise Locked("Solve the stage before this one to open it.")
    return found, built


def open_attempt(member, game_id, level, stage, source="", device=""):
    """The member's attempt at this stage: the open one, or a new one. A board changed since (new version) starts over.

    The member's row is locked while looking, so two tabs opening the stage at the same moment share one attempt. (MySQL
    doesn't enforce the "one open attempt" constraint, which has a condition; this lock is what keeps it true there.)"""
    found, built = require(member, game_id, level, stage)
    version = found.module.VERSION
    created = False
    with transaction.atomic():
        list(RoleAssignment.objects.select_for_update().filter(pk=member.pk).values_list("pk", flat=True))
        attempt = Attempt.objects.filter(member=member, game=game_id, level=level, stage=stage, finished=None).order_by("pk").first()
        if attempt and attempt.version != version:
            attempt.finished = timezone.now()  # its moves were for another board: keep it as history, start afresh
            attempt.save(update_fields=["finished"])
            attempt = None
        if attempt is None:
            attempt = Attempt.objects.create(member=member, game=game_id, level=level, stage=stage, version=version,
                                             source=source[:16], device=device[:8])
            created = True
    if created:
        once("bb_stage_start", member, "bb_stage", None, key=f"bb_stage_start:{member.pk}:{built.key}", detail=f"{built.key} {source}"[:200])
        once("bb_game_start", member, "bb_game", None, key=f"bb_game_start:{member.pk}:{game_id}", detail=game_id)
    return attempt


def state_of(game, built, moves):
    module = game.module
    defn = built.public(module.VERSION)
    state = catalogue.replay(game.id, defn, moves)
    return defn, state, module.won(defn, state), module.progress(defn, state)


def payload(game, built, attempt, stars=None):
    """A stage as a client needs it: board and rules, the saved moves, progress and the member's best result."""
    defn, _state, solved, progress = state_of(game, built, attempt.moves)
    best = StageProgress.objects.filter(member=attempt.member, game=game.id, level=built.level, stage=built.stage).first()
    return {"stage": defn, "attempt": {"id": attempt.pk, "revision": attempt.revision, "moves": attempt.moves,
                                       "hints": attempt.hints, "seconds": attempt.seconds, "solved": solved},
            "progress": progress, "best": best.stars if best else 0, "game": {"id": game.id, "title": game.title}}


def save(member, game_id, level, stage, moves, revision, seconds=0):
    """Keep the moves so far. A save from an older revision is refused (Stale) so it can't overwrite a newer one."""
    found, built = require(member, game_id, level, stage)
    with transaction.atomic():
        attempt = Attempt.objects.select_for_update().filter(member=member, game=game_id, level=level, stage=stage,
                                                            finished=None).order_by("pk").first()
        if attempt is None:
            raise Stale(None)
        if int(revision) != attempt.revision:
            raise Stale(attempt)
        state_of(found, built, moves)  # raises Invalid for a move the rules refuse; the last good save stays
        attempt.moves = list(moves)
        attempt.seconds = max(attempt.seconds, min(int(seconds or 0), 24 * 3600))
        attempt.revision += 1
        attempt.save(update_fields=["moves", "seconds", "revision", "updated"])
    return attempt


def hint(member, game_id, level, stage, moves, revision):
    """The next hint for the board as it is now. Each one counts against the second star."""
    found, built = require(member, game_id, level, stage)
    attempt = save(member, game_id, level, stage, moves, revision)
    with transaction.atomic():
        attempt = Attempt.objects.select_for_update().get(pk=attempt.pk)
        attempt.hints += 1
        attempt.revision += 1
        attempt.save(update_fields=["hints", "revision", "updated"])
    defn, state, _solved, _progress = state_of(found, built, attempt.moves)
    once("bb_hint", member, "bb_stage", None, key=f"bb_hint:{attempt.pk}:{attempt.hints}", detail=built.key)
    return attempt, found.module.hint(built, state, attempt.hints)


@dataclass
class Result:
    stars: int
    best: int
    added: int
    moves: int
    hints: int
    seconds: int
    first: bool
    target: dict
    explain: str
    next: tuple | None
    mastered: bool
    key: str

    def as_dict(self):
        return {"stars": self.stars, "best": self.best, "added": self.added, "moves": self.moves, "hints": self.hints,
                "seconds": self.seconds, "first": self.first, "target": self.target, "explain": self.explain,
                "next": {"level": self.next[0], "stage": self.next[1]} if self.next else None,
                "mastered": self.mastered, "stage": self.key}


def complete(member, game_id, level, stage, moves, revision, seconds=0):
    """Judge a solve from its moves and keep the best result. Safe to repeat: the same finished attempt answers again."""
    found, built = require(member, game_id, level, stage)
    now = timezone.now()
    with transaction.atomic():
        attempt = Attempt.objects.select_for_update().filter(member=member, game=game_id, level=level, stage=stage,
                                                            finished=None).order_by("pk").first()
        if attempt is None or int(revision) != attempt.revision:
            done = (Attempt.objects.filter(member=member, game=game_id, level=level, stage=stage, finished__isnull=False)
                    .order_by("-finished").first())
            if done is not None and done.stars and list(done.moves) == list(moves):
                return result_of(found, built, member, done, added=0, first=False)  # a repeated tap or a retry
            raise Stale(attempt)
        _defn, _state, solved, progress = state_of(found, built, moves)
        if not solved:
            raise Invalid(f"Not solved yet: {progress['text']}.")
        stars = 1 + (attempt.hints == 0) + (attempt.hints == 0 and found.module.efficient(built, moves))
        attempt.moves, attempt.finished, attempt.stars = list(moves), now, stars
        attempt.seconds = max(attempt.seconds, min(int(seconds or 0), 24 * 3600))
        attempt.revision += 1
        attempt.save()
        row = StageProgress.objects.select_for_update().filter(member=member, game=game_id, level=level, stage=stage).first()
        first = row is None
        if first:
            row = StageProgress.objects.create(member=member, game=game_id, level=level, stage=stage,
                                               version=found.module.VERSION, stars=stars, fewest_moves=len(moves),
                                               fewest_hints=attempt.hints, first_solved=now, best_at=now)
            added = stars
        else:
            added = max(0, stars - row.stars)
            row.solves += 1
            row.fewest_moves = min(row.fewest_moves, len(moves))
            row.fewest_hints = min(row.fewest_hints, attempt.hints)
            if stars > row.stars:
                row.stars, row.best_at, row.version = stars, now, found.module.VERSION
            row.save()
    once("bb_stage_done", member, "bb_stage", None, key=f"bb_stage_done:{member.pk}:{built.key}", detail=built.key)
    if first and current(stars_of(member, game_id), skipped(game_id)) is None:
        once("bb_mastered", member, "bb_game", None, key=f"bb_mastered:{member.pk}:{game_id}", detail=game_id)
    return result_of(found, built, member, attempt, added=added, first=first)


def result_of(found, built, member, attempt, *, added, first):
    best = StageProgress.objects.filter(member=member, game=found.id, level=built.level, stage=built.stage).values_list("stars", flat=True).first() or 0
    stars, skip = stars_of(member, found.id), skipped(found.id)
    return Result(stars=attempt.stars or 1, best=best, added=added, moves=len(attempt.moves), hints=attempt.hints,
                  seconds=attempt.seconds, first=first, target=built.target, explain=built.explain,
                  next=after(built.level, built.stage, skip), mastered=current(stars, skip) is None, key=built.key)


def totals(member):
    """Stars and stages across every game, for the library header."""
    row = StageProgress.objects.filter(member=member).aggregate(stars=Sum("stars"))
    return {"stars": row["stars"] or 0, "maxStars": len(catalogue.GAMES) * len(catalogue.order()) * 3,
            "solved": StageProgress.objects.filter(member=member).count()}


def continuing(member, limit=3):
    """Games with an unfinished attempt or progress, most recent first."""
    recent = (Attempt.objects.filter(member=member).order_by("-updated").values_list("game", flat=True))
    seen, out = [], []
    for game_id in recent:
        if game_id not in seen and catalogue.game(game_id):
            seen.append(game_id)
    return [catalogue.game(game_id) for game_id in seen[:limit]]


def last_game(member):
    """The game this member played most recently, for Week 1 suggestions on any device."""
    game_id = Attempt.objects.filter(member=member).order_by("-updated").values_list("game", flat=True).first()
    return catalogue.game(game_id) if game_id else None


def played_before_week1(member):
    return Attempt.objects.filter(member=member).exists()


__all__ = ["Locked", "Stale", "Invalid", "can_play", "open_attempt", "save", "hint", "complete", "level_map", "games",
           "game_summary", "totals", "continuing", "last_game", "Q"]
