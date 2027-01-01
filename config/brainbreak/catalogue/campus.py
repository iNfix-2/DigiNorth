"""01. Light Up the Campus: rotate cable tiles a quarter turn at a time. Power leaves the solar panel and passes only
where two tile edges meet. The stage is solved when every building is lit. Any arrangement that lights them all counts.

Board: {"w", "h", "cells": [{"t": kind, "r": quarter turns, "f": fixed, "role": "source"|"building", "name": ...}]},
cells row by row. Kinds, with their openings before any turn: E end (north), I straight (north, south), L corner
(north, east), T tee (north, east, south), X cross (all four), O empty. A move is the index of the cell to turn.
"""
from collections import deque

from . import Invalid, Stage, rng

VERSION = 1
N, E, S, W = 1, 2, 4, 8
STEPS = ((N, 0, -1), (E, 1, 0), (S, 0, 1), (W, -1, 0))
OPPOSITE = {N: S, E: W, S: N, W: E}
BASE = {"E": N, "I": N | S, "L": N | E, "T": N | E | S, "X": N | E | S | W, "O": 0}
PERIOD = {"E": 4, "I": 2, "L": 4, "T": 4, "X": 1, "O": 1}
PLACES = ("Library", "Hostel", "Lecture hall", "Clinic", "Cafeteria", "Lab", "Sports hall", "Admin block", "Bookshop",
          "Studio", "Courtyard", "Workshop")


def turn(mask, times):
    for _ in range(times % 4):
        mask = ((mask << 1) | (mask >> 3)) & 15
    return mask


def opens(cell, rotation):
    return turn(BASE[cell["t"]], rotation)


def kind_of(mask):
    """The tile kind and the turns that give exactly these openings."""
    for kind in ("E", "I", "L", "T", "X"):
        for rotation in range(4):
            if turn(BASE[kind], rotation) == mask:
                return kind, rotation
    raise ValueError(mask)


def lit(defn, rotations):
    """Every cell the power reaches from the panel, in the order it reaches them."""
    board, width = defn["board"], defn["board"]["w"]
    cells = board["cells"]
    source = next(i for i, cell in enumerate(cells) if cell.get("role") == "source")
    seen, queue, reached = {source}, deque([source]), [source]
    while queue:
        here = queue.popleft()
        x, y = here % width, here // width
        mask = opens(cells[here], rotations[here])
        for bit, dx, dy in STEPS:
            nx, ny = x + dx, y + dy
            if not (mask & bit) or not (0 <= nx < width and 0 <= ny < board["h"]):
                continue
            there = ny * width + nx
            if there in seen or not (opens(cells[there], rotations[there]) & OPPOSITE[bit]):
                continue
            seen.add(there)
            reached.append(there)
            if cells[there].get("role") != "building":  # power stops at a building
                queue.append(there)
    return reached


def buildings(defn):
    return [i for i, cell in enumerate(defn["board"]["cells"]) if cell.get("role") == "building"]


# ---- The rules ---------------------------------------------------------------------------------------------------------

def start(defn):
    return [cell.get("r", 0) for cell in defn["board"]["cells"]]


def apply(defn, state, move):
    cells = defn["board"]["cells"]
    if not isinstance(move, int) or isinstance(move, bool) or not (0 <= move < len(cells)):
        raise Invalid("That isn't a tile on this board.")
    cell = cells[move]
    if cell["t"] == "O":
        raise Invalid("That square is empty, so there's nothing to turn.")
    if cell.get("f"):
        raise Invalid("That tile has a lock, so it can't turn." if cell.get("role") != "source"
                      else "The solar panel is fixed. Turn the tiles around it.")
    after = list(state)
    after[move] = (after[move] + 1) % 4
    return after


def won(defn, state):
    reached = set(lit(defn, state))
    return all(i in reached for i in buildings(defn))


def progress(defn, state):
    reached = set(lit(defn, state))
    places = buildings(defn)
    done = sum(1 for i in places if i in reached)
    noun = "building" if len(places) == 1 else "buildings"
    return {"done": done, "of": len(places), "text": f"{done} of {len(places)} {noun} lit"}


def efficient(stage, moves):
    return len(moves) <= stage.target["moves"]


def wrong_tiles(stage, state):
    """The solution's tiles that aren't joined the way the solution joins them, nearest the panel first."""
    cells, masks = stage.board["cells"], stage.solution["masks"]
    return [i for i in stage.solution["order"] if opens(cells[i], state[i]) != masks[i]]


def turns_needed(cell, rotation, mask):
    return next(k for k in range(4) if turn(BASE[cell["t"]], rotation + k) == mask)


def hint(stage, state, n):
    cells = stage.board["cells"]
    reached = set(lit(stage.public(VERSION), state))
    wrong = wrong_tiles(stage, state)
    if not wrong:
        return {"text": "Every tile on one working route is in place. Check each building's socket faces its cable.",
                "cells": []}
    # The first wrong tile the power is next to, or the first wrong one at all.
    width = stage.board["w"]
    def beside(i):
        x, y = i % width, i // width
        return any(0 <= x + dx < width and 0 <= y + dy < stage.board["h"] and (y + dy) * width + x + dx in reached
                   for _bit, dx, dy in STEPS)
    target = next((i for i in wrong if beside(i)), wrong[0])
    taps = turns_needed(cells[target], state[target], stage.solution["masks"][target])
    if n <= 1:
        return {"text": "Follow the gold line from the solar panel. It stops where two edges don't meet: turn a tile "
                        "next to that point.", "cells": [target], "level": 1}
    return {"text": f"Turn the highlighted tile {taps} time{'s' if taps != 1 else ''}. Power will pass through it.",
            "cells": [target], "turns": taps, "level": 2}


def check(stage):
    """Problems that would make this stage unfit to publish. [] means it's fine."""
    problems = []
    board, defn = stage.board, stage.public(VERSION)
    cells = board["cells"]
    if len(cells) != board["w"] * board["h"]:
        problems.append("the board has the wrong number of cells")
    if sum(1 for cell in cells if cell.get("role") == "source") != 1:
        problems.append("a stage needs exactly one solar panel")
    if not buildings(defn):
        problems.append("there's no building to light")
    if any(cell["t"] not in BASE for cell in cells):
        problems.append("a tile has an unknown kind")
    if won(defn, start(defn)):
        problems.append("it is already solved before the first move")
    # The known solution must win from the start by turning tiles only, through legal moves.
    moves = []
    for i, cell in enumerate(cells):
        if i in stage.solution["masks"]:
            need = turns_needed(cell, cell.get("r", 0), stage.solution["masks"][i])
            if need and cell.get("f"):
                problems.append(f"tile {i} is locked in the wrong position")
            moves += [i] * need
    try:
        state = start(defn)
        for move in moves:
            state = apply(defn, state, move)
        if not won(defn, state):
            problems.append("the known solution doesn't light every building")
    except Invalid as exc:
        problems.append(f"the known solution breaks a rule: {exc}")
    if len(moves) != stage.solution["fewest"]:
        problems.append("the published target doesn't match the solution")
    if stage.target["moves"] < len(moves):
        problems.append("the efficiency target can't be met")
    if not stage.title or not stage.goal:
        problems.append("the stage needs a title and a goal")
    return problems


# ---- Making the stages -------------------------------------------------------------------------------------------------

def assemble(width, height, links, source, places, rnd, *, decoys, fixed_path=0, fixed_decoys=(), min_wrong=2,
             lock_buildings=False, slack=2):
    """Cells from a tree of links ({cell: mask}), with decoys elsewhere, scrambled until enough tiles are wrong."""
    cells, masks = [], {}
    for i in range(width * height):
        if i in links:
            kind, rotation = kind_of(links[i])
            cell = {"t": kind, "r": rotation}
            masks[i] = links[i]
            if i == source:
                cell.update(role="source", f=1)
            elif i in places:
                cell.update(role="building", name=places[i])
                if lock_buildings:
                    cell["f"] = 1
        elif i in fixed_decoys:
            cell = {"t": rnd.choice(("I", "L")), "r": rnd.randrange(4), "f": 1}
        elif decoys:
            cell = {"t": rnd.choice(decoys), "r": rnd.randrange(4)}
        else:
            cell = {"t": "O", "r": 0}
        cells.append(cell)
    turnable = [i for i in links if i != source and not cells[i].get("f")]
    for i in rnd.sample(turnable, min(fixed_path, max(0, len(turnable) - min_wrong))):
        cells[i]["f"] = 1  # a locked tile that is already right: it shows the way
    turnable = [i for i in turnable if not cells[i].get("f")]
    for _attempt in range(50):
        for i in turnable:
            cells[i]["r"] = rnd.randrange(4)
        wrong = [i for i in turnable if opens(cells[i], cells[i]["r"]) != masks[i]]
        board = {"w": width, "h": height, "cells": cells}
        if len(wrong) >= min(min_wrong, len(turnable)) and not won({"board": board}, start({"board": board})):
            break
    fewest = sum(turns_needed(cells[i], cells[i]["r"], masks[i]) for i in masks)
    # The solution's tiles in the order power reaches them, nearest the panel first (for hints).
    order, queue = [source], deque([source])
    while queue:
        here = queue.popleft()
        for bit, dx, dy in STEPS:
            there = here + dy * width + dx
            if masks.get(here, 0) & bit and there in masks and there not in order:
                order.append(there)
                queue.append(there)
    return {"w": width, "h": height, "cells": cells}, {"masks": masks, "order": order, "fewest": fewest}, fewest + slack


def path_links(steps, width):
    """Links for a path given as cells in order."""
    links = {}
    for a, b in zip(steps, steps[1:]):
        ax, ay, bx, by = a % width, a // width, b % width, b // width
        bit = next(bit for bit, dx, dy in STEPS if (ax + dx, ay + dy) == (bx, by))
        links[a] = links.get(a, 0) | bit
        links[b] = links.get(b, 0) | OPPOSITE[bit]
    return links


def merge(*parts):
    out = {}
    for part in parts:
        for i, mask in part.items():
            out[i] = out.get(i, 0) | mask
    return out


EXPLORER = (
    # (title, goal, path cells on a 3x3 board from the panel to the building, building name, decoys, slack)
    ("First connection", "Turn the middle tile so power reaches the library.", (3, 4, 5), "Library", (), 0),
    ("Turn the corner", "Cables can bend. Turn the tiles so power goes round the corner to the hostel.", (0, 1, 4, 7),
     "Hostel", (), 1),
    ("Reach the library", "Take the power the long way round the campus to the library.", (6, 3, 0, 1, 2, 5, 8),
     "Library", (), 1),
    ("Avoid the dead end", "Some tiles lead nowhere. Find the route that reaches the lecture hall.", (0, 3, 4, 5, 8),
     "Lecture hall", ("E", "I", "L"), 1),
    ("Power the courtyard", "Use everything you've learned to light the courtyard.", (1, 0, 3, 6, 7, 8), "Courtyard",
     ("I", "L", "T"), 1),
)

# Levels 2-5: (size, number of buildings, panel outlets allowed, turnable buildings, decoy kinds, locked path tiles,
# locked decoys, fewest cells on the routes, where the panel sits, title, goal)
LEVELS = {
    2: [((4, 4), 1, 1, True, ("I", "L"), 0, 0, 5, "left", "Longer line",
         "Buildings can turn now. Line up each building's socket with the cable."),
        ((4, 4), 1, 1, True, ("I", "L", "E"), 0, 0, 6, "top", "Double bend", "Bend the cable twice to reach {places}."),
        ((4, 4), 1, 1, True, ("I", "L", "E"), 0, 0, 6, "right", "From the other side",
         "The panel has moved. Bring the power to {places} from the other side."),
        ((4, 4), 1, 1, True, ("I", "L", "E"), 0, 2, 6, "bottom", "Locked tiles",
         "Tiles with a lock can't turn. Find a route past them to {places}."),
        ((4, 4), 1, 1, True, ("I", "L", "T"), 0, 1, 8, "left", "Across the quad",
         "A long run across the quad: light {places}."),
        ],
    3: [((4, 4), 2, 1, True, ("I", "L", "E"), 0, 0, 7, "left", "Two buildings",
         "A T-tile splits the power in two. Light both {places}."),
        ((4, 4), 2, 1, True, ("I", "L", "E"), 0, 0, 8, "top", "Split the power", "Split the cable to light {places}."),
        ((5, 5), 2, 1, True, ("I", "L", "E"), 0, 0, 9, "bottom", "Library and hostel",
         "A bigger campus. Light {places}."),
        ((5, 5), 2, 1, True, ("I", "L", "T"), 1, 2, 9, "right", "Fixed junction",
         "Some tiles are locked in place. Use them to light {places}."),
        ((5, 5), 2, 1, True, ("I", "L", "T", "E"), 0, 2, 11, "left", "Both ends of campus",
         "The buildings are far apart. Light {places}."),
        ],
    4: [((5, 5), 2, 2, True, ("I", "L", "T"), 1, 1, 9, "top", "Branch out",
         "The panel has two outlets now. Plan both routes before you turn: light {places}."),
        ((5, 5), 3, 2, True, ("I", "L", "T"), 1, 2, 11, "left", "Three stops", "Three buildings need power: {places}."),
        ((5, 5), 3, 2, True, ("I", "L", "T", "E"), 2, 3, 11, "bottom", "Work around the locks",
         "More locked tiles. Compare routes and pick the one that reaches {places}."),
        ((5, 5), 3, 3, True, ("I", "L", "T", "X"), 1, 2, 12, "right", "Shared cable",
         "Some buildings share one cable. Light {places}."),
        ((6, 6), 3, 2, True, ("I", "L", "T", "E"), 2, 3, 14, "top", "Plan the network",
         "Plan a network that lights {places}."),
        ],
    5: [((6, 6), 3, 2, True, ("I", "L", "T", "E"), 1, 2, 14, "left", "Six by six",
         "The whole board is live. Light {places}."),
        ((6, 6), 4, 2, True, ("I", "L", "T", "X"), 2, 3, 16, "bottom", "Evening rush",
         "Everyone needs power before dark: {places}."),
        ((6, 6), 4, 3, True, ("I", "L", "T", "E"), 2, 4, 16, "right", "Whole campus",
         "Connect four buildings across the campus: {places}."),
        ((6, 6), 4, 3, True, ("I", "L", "T", "X", "E"), 3, 4, 17, "top", "Storm repairs",
         "A storm locked tiles in place. Work around them to light {places}."),
        ((6, 6), 5, 3, True, ("I", "L", "T", "X", "E"), 3, 4, 19, "left", "Campus grid",
         "The final challenge: light all five buildings: {places}."),
        ],
}
ESTIMATE = {1: 45, 2: 60, 3: 90, 4: 150, 5: 240}


def listed(names):
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def explorer(stage):
    title, goal, steps, place, decoys, slack = EXPLORER[stage - 1]
    rnd = rng("campus", VERSION, 1, stage)
    links = path_links(list(steps), 3)
    board, solution, target = assemble(3, 3, links, steps[0], {steps[-1]: place}, rnd, decoys=decoys,
                                       min_wrong=1 if stage == 1 else 2, lock_buildings=True, slack=slack)
    if stage == 1:
        board["cells"][4].update(t="I", r=0)  # the lesson: one straight tile, one tap
        solution["fewest"] = 1
        target = 1
    return Stage("campus", 1, stage, title, goal, board, ESTIMATE[1],
                 {"moves": target, "label": f"Light it in {target} turn{'s' if target != 1 else ''} or fewer"}, solution,
                 explain=f"Power only passes where two tile edges meet. You lined up every tile between the panel and the "
                         f"{place.lower()}, so the power had one joined-up path.",
                 teach={"cell": 4, "text": "Tap this tile to turn it a quarter turn."} if stage == 1 else None,
                 tags=("solar", "power"))


def edge_cell(side, width, height, rnd):
    if side == "left":
        return rnd.randrange(1, height - 1) * width
    if side == "right":
        return rnd.randrange(1, height - 1) * width + width - 1
    if side == "top":
        return rnd.randrange(1, width - 1)
    return (height - 1) * width + rnd.randrange(1, width - 1)


def neighbours(i, width, height):
    x, y = i % width, i // width
    for _bit, dx, dy in STEPS:
        if 0 <= x + dx < width and 0 <= y + dy < height:
            yield (y + dy) * width + x + dx


def route(start, goals, blocked, width, height, rnd):
    """A random shortest route from start to any goal cell, avoiding blocked cells. None when there isn't one."""
    parents, queue = {start: None}, deque([start])
    while queue:
        here = queue.popleft()
        if here in goals and here != start:
            steps = [here]
            while parents[steps[-1]] is not None:
                steps.append(parents[steps[-1]])
            return steps[::-1]
        options = list(neighbours(here, width, height))
        rnd.shuffle(options)
        for there in options:
            if there not in parents and (there not in blocked or there in goals):
                parents[there] = here
                queue.append(there)
    return None


def generated(level, stage):
    (width, height), count, outlets, turnable, decoys, fixed_path, fixed_decoys, fewest_cells, side, title, goal = \
        LEVELS[level][stage - 1]
    for attempt in range(400):
        rnd = rng("campus", VERSION, level, stage, attempt)
        source = edge_cell(side, width, height, rnd)
        sx, sy = source % width, source // width
        free = [i for i in range(width * height) if i != source and abs(i % width - sx) + abs(i // width - sy) >= 3]
        if len(free) < count:
            continue
        place_cells = rnd.sample(free, count)
        locked = set(rnd.sample([i for i in range(width * height) if i != source and i not in place_cells],
                                fixed_decoys))
        links, tree = {}, {source}
        ok = True
        for cell in place_cells:
            attach = {i for i in tree if i not in place_cells and (i != source or bin(links.get(source, 0)).count("1") < outlets)}
            # A waypoint first, sometimes, so routes bend instead of running straight.
            blocked = locked | (set(place_cells) - {cell}) | (tree - attach)
            path = None
            if rnd.random() < 0.6:
                waypoint = rnd.choice([i for i in range(width * height) if i not in blocked and i not in tree and i != cell] or [cell])
                first = route(cell, {waypoint}, blocked | tree, width, height, rnd) if waypoint != cell else [cell]
                if first:
                    second = route(waypoint, attach, blocked | set(first), width, height, rnd)
                    if second and not (set(first[:-1]) & set(second)):
                        path = first[:-1] + second
            path = path or route(cell, attach, blocked, width, height, rnd)
            if not path:
                ok = False
                break
            links = merge(links, path_links(path, width))
            tree |= set(path)
        if not ok:
            continue
        if any(bin(links[i]).count("1") != 1 for i in place_cells) or bin(links[source]).count("1") > outlets:
            continue
        if len(tree) < fewest_cells:
            continue
        names = rng("campus-names", VERSION, level, stage).sample(PLACES, count)
        places = dict(zip(sorted(place_cells), names))
        board, solution, target = assemble(width, height, links, source, places, rnd, decoys=decoys,
                                           fixed_path=fixed_path, fixed_decoys=locked, min_wrong=max(3, len(tree) // 2),
                                           lock_buildings=not turnable, slack=2)
        if won({"board": board}, start({"board": board})):
            continue
        ordered = [places[i] for i in sorted(places)]
        return Stage("campus", level, stage, title, goal.format(places=listed(ordered)), board, ESTIMATE[level],
                     {"moves": target, "label": f"Light it in {target} turns or fewer"}, solution,
                     explain=f"Power follows joined edges from the panel. Your network joined every tile on the way to "
                             f"{listed(ordered)}, {'splitting at a junction ' if count > 1 else ''}without a gap.",
                     tags=("solar", "power"))
    raise RuntimeError(f"campus {level}.{stage}: no board after 400 tries")


def build(level, stage):
    return explorer(stage) if level == 1 else generated(level, stage)
