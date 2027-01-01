"""The Brain Break catalogue: 15 games, each with 5 levels of 5 stages.

A game is one mechanic, a level is a difficulty tier within it, a stage is one solvable puzzle. Stage definitions are
made by each game's module from fixed seeds, so the same catalogue version always gives the same boards. The server is
the judge: clients get a stage's board and rules, never its solution, and every win is replayed here from the moves.

Each game module offers:
    VERSION                      catalogue version of this game; bump it when any stage changes
    build(level, stage)          -> Stage (the definition clients see, plus the server-only solution and hints)
    start(defn)                  -> the board state before any move
    apply(defn, state, move)     -> the state after one move (raises Invalid for a move the rules don't allow)
    won(defn, state)             -> True when the stage is solved
    progress(defn, state)        -> {"done": n, "of": m, "text": "..."} for the progress line
    efficient(stage, moves)      -> True when the published efficiency target is met
    hint(stage, state, n)        -> the n-th hint (1, 2, 3...) for this state
    check(stage)                 -> a list of problems; [] means the stage is fit to publish
"""
import hashlib
import random
from dataclasses import dataclass, field

# The difficulty guide, in members' words: small and guided first, then bigger, then two things at once, then planning.
LEVELS = ((1, "Explorer", "Small puzzles to learn how it works."),
          (2, "Builder", "A little bigger, with fewer hints."),
          (3, "Solver", "Two things to get right at once."),
          (4, "Innovator", "Plan ahead: there's more than one way."),
          (5, "Master", "Big puzzles that bring it all together."))
LEVEL_NAMES = {number: name for number, name, _goal in LEVELS}
STAGES_PER_LEVEL = 5
MAX_MOVES = 600


class Invalid(ValueError):
    """A move the rules don't allow. The message says why, in words a member understands."""


@dataclass
class Stage:
    game: str
    level: int
    stage: int
    title: str
    goal: str
    board: dict
    estimate: int                       # seconds, a realistic guess for a first solve
    target: dict                        # {"moves": n, "label": "..."}: the published efficiency target (third star)
    solution: dict = field(repr=False)  # server-only
    explain: str = ""                   # shown after a solve: why the solution worked
    teach: dict | None = None           # the first move, taught interactively (Level 1, Stage 1)
    tags: tuple = ()

    @property
    def key(self):
        return f"{self.game}-{self.level}-{self.stage}"

    def public(self, version):
        """What a client may see. Never the solution."""
        return {"id": self.key, "game": self.game, "level": self.level, "stage": self.stage, "version": version,
                "levelName": LEVEL_NAMES[self.level], "title": self.title, "goal": self.goal, "board": self.board,
                "estimate": self.estimate, "target": self.target, "teach": self.teach}


def rng(*parts):
    """A random generator fixed by its name, so a stage is the same on every server and every run."""
    seed = int.from_bytes(hashlib.sha256(":".join(str(part) for part in parts).encode()).digest()[:8], "big")
    return random.Random(seed)


@dataclass(frozen=True)
class Game:
    id: str
    number: int
    title: str
    skill: str
    blurb: str                  # the one-sentence "what you do"
    minutes: str                # "About 60 seconds"
    project: str                # the suggested project direction (a staging example name)
    tags: tuple                 # words that match projects and Week 1 topics
    topic: dict                 # Week 1: the area, the question and the example problem this game leads to
    subject: str                # the daily email's subject, with {name}
    module: object = None

    def stage(self, level, stage):
        return stage_of(self.id, level, stage)


from . import campus  # noqa: E402  (the games register below)

GAMES = (
    Game("campus", 1, "Light Up the Campus", "Planning paths", "Rotate the tiles to bring solar power to campus.",
         "About 60 seconds", "Solar Study Hub", ("solar", "energy", "power", "charging", "electricity", "campus", "light"),
         {"area": "Power and environment", "question": "Where do students struggle to charge their phones?",
          "problem": "Students struggle to charge their phones during power cuts.", "lit": "The campus is lit!"},
         "{name}, can you light up the campus?", campus),
)
BY_ID = {game.id: game for game in GAMES}
_CACHE = {}


def game(game_id):
    return BY_ID.get(game_id)


def stage_of(game_id, level, stage):
    """The stage, built once per process. None when it doesn't exist."""
    found = BY_ID.get(game_id)
    if not found or not (1 <= level <= len(LEVELS)) or not (1 <= stage <= STAGES_PER_LEVEL):
        return None
    key = (game_id, level, stage)
    if key not in _CACHE:
        _CACHE[key] = found.module.build(level, stage)
    return _CACHE[key]


def order():
    """Every (level, stage) in play order."""
    return [(level, stage) for level, *_ in LEVELS for stage in range(1, STAGES_PER_LEVEL + 1)]


def after(level, stage):
    """The stage a solve unlocks, or None after Level 5, Stage 5."""
    if stage < STAGES_PER_LEVEL:
        return level, stage + 1
    if level < len(LEVELS):
        return level + 1, 1
    return None


def before(level, stage):
    if stage > 1:
        return level, stage - 1
    if level > 1:
        return level - 1, STAGES_PER_LEVEL
    return None


def replay(game_id, defn, moves):
    """Play the moves from the start. Returns the state; raises Invalid with the first move the rules refuse."""
    module = BY_ID[game_id].module
    if not isinstance(moves, list) or len(moves) > MAX_MOVES:
        raise Invalid("That's more moves than this stage allows. Restart to try again.")
    state = module.start(defn)
    for move in moves:
        state = module.apply(defn, state, move)
    return state


RESERVED = {"manage", "teams", "team-task", "reminders", "week-1", "daily", "api"}   # page addresses under /brain-break/


def check_all():
    """Every published stage, checked: [(stage key, problem)]. Empty when all are fit to publish."""
    problems = []
    seen = {}
    for found in GAMES:
        if found.id in RESERVED:
            problems.append((found.id, "this id is a Brain Break page address"))
        for level, stage in order():
            built = stage_of(found.id, level, stage)
            for problem in found.module.check(built):
                problems.append((built.key, problem))
            fingerprint = repr(built.board)
            if fingerprint in seen:
                problems.append((built.key, f"same board as {seen[fingerprint]}"))
            seen[fingerprint] = built.key
            titles = [stage_of(found.id, level, other).title for other in range(1, STAGES_PER_LEVEL + 1)]
            if len(set(titles)) != STAGES_PER_LEVEL:
                problems.append((built.key, "two stages in this level share a title"))
    return problems
