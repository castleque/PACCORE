"""
agent_pyltsyn.py — Assignment 1, The Pac-Man League.

Pac-Man
  * ghost out of sight: keeps a *belief* — the set of cells where the ghost could be
    (it starts at the ghost's start cell, grows by one step on every tick the ghost
    can move, and loses every cell Pac-Man can currently see). The target is the food
    that is close to Pac-Man and far from that belief; A* plans the route with a step
    cost that grows near cells the ghost could reach soon.
    Dead ends are special: a dot inside one is only worth taking if Pac-Man can get in
    and back out before the ghost could reach the way out.
  * ghost in sight: depth-limited minimax (alpha-beta) over Pac-Man's moves and the
    ghost's replies, leaves scored by evaluate() (food eaten, distance to the next dot,
    distance to the ghost, room to run, trapped in a dead end). A small penalty for
    going back to recently visited cells stops endless circling around one block.
Ghost
  * Pac-Man close and in sight: the same minimax from the ghost's side (it minimises
    evaluate), which drives Pac-Man into dead ends instead of just following it.
  * Pac-Man far but in sight: A* straight at it.
  * out of sight: a belief over Pac-Man's position. Food is the key: Pac-Man eats every
    dot it enters, so a dot that just disappeared tells exactly where it is, and a cell
    that still has food cannot be where it is. The ghost heads (A*) for the nearest
    cell of the belief.

Maze distances between all pairs of cells are computed once per board (BFS) and used
as an exact, admissible heuristic and inside evaluate(). Both searches deepen one round
at a time and stop at TIME_BUDGET, keeping the deepest finished answer, so no move can
break the 100 ms limit even on a slow machine. No randomness anywhere.
"""
import heapq
import time
from collections import deque

# Worst case for us: the league ghosts are chasers that try to catch Pac-Man, and a
# capture halves the score, so we plan against the ghost's best reply.
OPPONENT_MODEL = "minimax"

LOOKAHEAD_DEPTH = 3          # rounds to look ahead; 1 round = your move + the ghost's reply
GHOST_LOOKAHEAD = True       # the ghost uses minimax too when it sees Pac-Man
GHOST_DEPTH = 3              # the ghost's own lookahead depth
GHOST_LOOK_RANGE = 8         # maze distance from which the ghost starts to think ahead
TIME_BUDGET = 0.050          # seconds; past this the deeper search is dropped (limit is 0.100)

STEP = {"N": (-1, 0), "S": (1, 0), "E": (0, 1), "W": (0, -1)}
PAC_ORDER = ("N", "S", "E", "W", "STOP")      # fixed order -> deterministic ties

# evaluation weights
W_FOOD = 10.0                # per dot eaten
W_NEAR_FOOD = 1.0            # per step to the nearest dot
CAUGHT = -100000.0
CLEARED = 100000.0
ADJACENT = -3000.0           # ghost next to Pac-Man at a leaf
W_GHOST_CLOSE = 30.0         # / distance, while the ghost is close
W_SPACE = 1.0                # per cell Pac-Man reaches before the ghost (capped)
SPACE_CAP = 25
TRAPPED = -5000.0            # in a dead end whose way out the ghost reaches first

# out-of-sight planning
DANGER_RADIUS = 5            # cells the ghost could reach within this many steps are costly
DANGER_WEIGHT = 3.0
POCKET_PENALTY = 20.0        # entering a dead end the ghost could close in time
POCKET_MARGIN = 2
MIN_CORE = 0.2               # if the maze is mostly dead ends, ignore the pocket logic
LOOP_PENALTY = 2.0           # per recent visit of the cell a root move leads to
LOOP_MEMORY = 30             # ticks of history kept for that

_INF = 10 ** 6

# ------------------------------------------------------------------ board cache (per board)
BOARD_KEY = None
CELLS = []                   # floor cells
NBRS = {}                    # cell -> tuple of neighbour cells
DIST = {}                    # cell -> {cell: maze distance}
EXIT = {}                    # cell -> the way out of its dead end (the cell itself if none)

# Pac-Man side memory
GHOST_BELIEF = None
HISTORY = deque()            # Pac-Man's recent cells (breaks endless circling)
PAC_LAST_TICK = None
# ghost side memory
PAC_BELIEF = None
PREV_FOOD = None
GHOST_LAST_TICK = None


# ----------------------------------------------------------------------------- 1. A*

def astar(start, goal, neighbors, cost, heuristic):
    """Return the cheapest path from start to goal as a list of cells
    [start, ..., goal], or None if there is no path."""
    counter = 0                                  # tie-breaker: cells need not be comparable
    frontier = [(heuristic(start), counter, start)]
    g = {start: 0}
    came_from = {start: None}
    closed = set()
    while frontier:
        _, _, cell = heapq.heappop(frontier)
        if cell in closed:
            continue
        if cell == goal:                         # goal test when it comes OUT of the frontier
            path = [cell]
            while came_from[path[-1]] is not None:
                path.append(came_from[path[-1]])
            path.reverse()
            return path
        closed.add(cell)
        for nxt in neighbors(cell):
            new_g = g[cell] + cost(cell, nxt)
            if nxt not in g or new_g < g[nxt]:
                g[nxt] = new_g
                came_from[nxt] = cell
                counter += 1
                heapq.heappush(frontier, (new_g + heuristic(nxt), counter, nxt))
    return None


# --------------------------------------------------------------- 2. helpers you will want

def first_step(path):
    """The move ('N', 'S', 'E' or 'W') that takes you from path[0] to path[1]."""
    (r0, c0), (r1, c1) = path[0], path[1]
    return {v: k for k, v in STEP.items()}[(r1 - r0, c1 - c0)]


def maze_neighbors(state):
    """neighbors() for astar on this board: the cells you can step to."""
    return lambda cell: state.legal_moves(cell).values()


def prepare(state):
    """Build the per-board cache (floor cells, neighbours, all-pairs maze distances)."""
    global BOARD_KEY, CELLS, NBRS, DIST, EXIT
    key = (state.rows, state.cols, state.walls)
    if key == BOARD_KEY:
        return
    cells = [(r, c) for r in range(state.rows) for c in range(state.cols) if (r, c) not in state.walls]
    nbrs = {cell: tuple(state.legal_moves(cell).values()) for cell in cells}
    dist = {}
    for src in cells:
        d = {src: 0}
        q = deque([src])
        while q:
            u = q.popleft()
            du = d[u] + 1
            for v in nbrs[u]:
                if v not in d:
                    d[v] = du
                    q.append(v)
        dist[src] = d
    BOARD_KEY, CELLS, NBRS, DIST, EXIT = key, cells, nbrs, dist, dead_end_exits(cells, nbrs)


def dead_end_exits(cells, nbrs):
    """Peel the maze like an onion: a cell with one open neighbour is a dead end;
    remove it and repeat. Every removed cell lies in a dead-end pocket, and its way out
    is the first cell that was not removed (where the pocket meets the rest of the maze)."""
    deg = {c: len(nbrs[c]) for c in cells}
    removed = set()
    q = deque(sorted(c for c in cells if deg[c] <= 1))
    while q:
        u = q.popleft()
        if u in removed or len(removed) >= len(cells) - 1:
            continue
        removed.add(u)
        for v in nbrs[u]:
            if v not in removed:
                deg[v] -= 1
                if deg[v] == 1:
                    q.append(v)
    exits = {c: c for c in cells if c not in removed}
    q = deque(sorted(exits))
    while q:                                     # flood from the core into the pockets
        u = q.popleft()
        for v in nbrs[u]:
            if v in removed and v not in exits:
                exits[v] = exits[u]
                q.append(v)
    for c in cells:
        exits.setdefault(c, c)
    if len(cells) - len(removed) < MIN_CORE * len(cells):
        return {c: c for c in cells}             # (almost) a tree: no useful notion of pockets
    return exits


def dist(a, b):
    return DIST.get(a, {}).get(b, _INF)


def expand(cells, steps):
    """All cells within `steps` moves of a set of cells."""
    out = set(cells)
    frontier = set(cells)
    for _ in range(steps):
        nxt = set()
        for u in frontier:
            for v in NBRS.get(u, ()):
                if v not in out:
                    nxt.add(v)
        out |= nxt
        frontier = nxt
        if not frontier:
            break
    return out


def multi_source_dist(sources):
    """Maze distance from every cell to the nearest cell of `sources`."""
    d = {s: 0 for s in sources}
    q = deque(sources)
    while q:
        u = q.popleft()
        du = d[u] + 1
        for v in NBRS[u]:
            if v not in d:
                d[v] = du
                q.append(v)
    return d


def out_of_sight(cell, viewer, vision):
    return abs(cell[0] - viewer[0]) + abs(cell[1] - viewer[1]) > vision


def new_game(state):
    """Called by the engine once at the start of every game."""
    global GHOST_BELIEF, PAC_LAST_TICK, PAC_BELIEF, PREV_FOOD, GHOST_LAST_TICK
    prepare(state)
    GHOST_BELIEF = PAC_BELIEF = PREV_FOOD = None
    HISTORY.clear()
    PAC_LAST_TICK = GHOST_LAST_TICK = None


# ------------------------------------------------------------------ 3. evaluation function

def nearest_food_dist(pacman, food):
    """Maze distance to the closest dot (BFS that stops at the first dot)."""
    if not food:
        return 0
    if pacman in food:
        return 0
    seen = {pacman}
    q = deque([(pacman, 0)])
    while q:
        u, d = q.popleft()
        for v in NBRS[u]:
            if v not in seen:
                if v in food:
                    return d + 1
                seen.add(v)
                q.append((v, d + 1))
    return 0


def evaluate(state, pacman, ghost, food):
    """How good this position is for Pac-Man: a number, larger = better."""
    if not DIST:
        prepare(state)
    eaten = state.food_total - len(food)
    if pacman == ghost or state.caught:
        return CAUGHT + eaten                    # caught later, with more food, is less bad
    if not food or state.outcome == "cleared":
        return CLEARED
    value = W_FOOD * eaten - W_NEAR_FOOD * nearest_food_dist(pacman, food)
    if ghost is None:
        return value
    dp, dg = DIST[pacman], DIST[ghost]
    gd = dp.get(ghost, _INF)
    if gd <= 1:
        value += ADJACENT
    way_out = EXIT[pacman]
    if way_out != pacman and dg.get(way_out, _INF) <= dp[way_out]:
        value += TRAPPED                         # the ghost closes the dead end first
    elif gd <= 6:
        value -= W_GHOST_CLOSE / gd
    if gd <= 8:
        # room to run: cells Pac-Man reaches strictly before the ghost (dead ends score low)
        space = 0
        for cell in CELLS:
            if dp[cell] < dg.get(cell, _INF):
                space += 1
                if space >= SPACE_CAP:
                    break
        value += W_SPACE * space
    return value


# ------------------------------------------------------------------------ 4. lookahead

def ghost_replies(state):
    if not state.ghost_can_move:
        return [None]                            # the ghost sits out this tick
    return sorted(state.legal_moves(state.ghost))


def pac_moves(state):
    legal = state.legal_moves(state.pacman)
    return [m for m in PAC_ORDER if m == "STOP" or m in legal]


class OutOfTime(Exception):
    pass


DEADLINE = None


def check_clock():
    if DEADLINE is not None and time.perf_counter() > DEADLINE:
        raise OutOfTime


def _value(state, depth, alpha, beta):
    """Value of a position at Pac-Man's turn, `depth` rounds still to look at."""
    check_clock()
    if state.done or depth == 0:
        return evaluate(state, state.pacman, state.ghost, state.food)
    best = -float("inf")
    for pm in pac_moves(state):
        v = _reply_value(state, pm, depth, alpha, beta)
        if v > best:
            best = v
        if best > alpha:
            alpha = best
        if OPPONENT_MODEL == "minimax" and alpha >= beta:
            break
    return best


def _reply_value(state, pm, depth, alpha, beta):
    """Value of Pac-Man playing pm, combined over the ghost's replies."""
    replies = ghost_replies(state)
    if OPPONENT_MODEL == "minimax":
        worst = float("inf")
        for gm in replies:
            v = _value(state.next(pm, gm), depth - 1, alpha, beta)
            if v < worst:
                worst = v
            if worst < beta:
                beta = worst
            if alpha >= beta:
                break
        return worst
    total = 0.0                                  # expectimax: uniform over the ghost's moves
    for gm in replies:
        total += _value(state.next(pm, gm), depth - 1, -float("inf"), float("inf"))
    return total / len(replies)


def _best_pac_move(state, depth):
    best_move, best_val = "STOP", -float("inf")
    alpha = -float("inf")
    legal = state.legal_moves(state.pacman)
    for pm in pac_moves(state):
        v = _reply_value(state, pm, depth, alpha - LOOP_PENALTY * LOOP_MEMORY, float("inf"))
        v -= LOOP_PENALTY * HISTORY.count(legal.get(pm, state.pacman))
        if v > best_val:
            best_move, best_val = pm, v
        if v > alpha:
            alpha = v
    return best_move


def lookahead(state, depth):
    """Pac-Man's best move when the ghost is in sight, by looking `depth` rounds ahead.

    Searches depth 1, 2, ... up to `depth` and keeps the deepest finished answer, so a
    slow machine can never turn a move into a fault (the 100 ms limit)."""
    global DEADLINE
    prepare(state)
    DEADLINE = None
    move = _best_pac_move(state, 1)                    # always finishes: a safe answer
    DEADLINE = time.perf_counter() + TIME_BUDGET
    try:
        for d in range(2, depth + 1):
            move = _best_pac_move(state, d)
    except OutOfTime:
        pass
    finally:
        DEADLINE = None
    return move


# ---------------------------------------------------- the ghost's lookahead (same evaluate)

def _ghost_value(state, depth, alpha, beta):
    """Value (for Pac-Man) of a position at the ghost's turn; the ghost minimises."""
    check_clock()
    if state.done or depth == 0:
        return evaluate(state, state.pacman, state.ghost, state.food)
    moves = sorted(state.legal_moves(state.ghost)) if state.ghost_can_move else [None]
    best = float("inf")
    for gm in moves:
        v = _ghost_reply(state, gm, depth, alpha, beta)
        if v < best:
            best = v
        if best < beta:
            beta = best
        if alpha >= beta:
            break
    return best


def _ghost_reply(state, gm, depth, alpha, beta):
    """The ghost plays gm, Pac-Man answers with its best move (worst case for the ghost)."""
    legal = state.legal_moves(state.pacman)
    best = -float("inf")
    for pm in [m for m in PAC_ORDER if m == "STOP" or m in legal]:
        v = _ghost_value(state.next(pm, gm), depth - 1, alpha, beta)
        if v > best:
            best = v
        if best > alpha:
            alpha = best
        if alpha >= beta:
            break
    return best


def _best_ghost_move(state, depth):
    best_move, best_val = None, float("inf")
    beta = float("inf")
    for gm in sorted(state.legal_moves(state.ghost)):
        v = _ghost_reply(state, gm, depth, -float("inf"), beta)
        if v < best_val:
            best_move, best_val = gm, v
        if v < beta:
            beta = v
    return best_move


def ghost_lookahead(state, depth):
    global DEADLINE
    DEADLINE = None
    move = _best_ghost_move(state, 1)
    DEADLINE = time.perf_counter() + TIME_BUDGET
    try:
        for d in range(2, depth + 1):
            move = _best_ghost_move(state, d)
    except OutOfTime:
        pass
    finally:
        DEADLINE = None
    return move


# ---------------------------------------------------------------------- 5. the two movers

def update_ghost_belief(state):
    """Pac-Man's model of where the ghost could be."""
    global GHOST_BELIEF, PAC_LAST_TICK
    me = state.pacman
    if state.ghost is not None:
        GHOST_BELIEF = {state.ghost}
    else:
        if GHOST_BELIEF is None:
            if state.ghost_last_seen is not None:
                GHOST_BELIEF = {state.ghost_last_seen[0]}
            else:                                # never seen: the ghost start has no food
                GHOST_BELIEF = {c for c in CELLS if c not in state.food and c != me}
        last = PAC_LAST_TICK if PAC_LAST_TICK is not None else state.tick - 1
        moves = sum(1 for t in range(max(last, 1), state.tick) if t % 4 != 0)
        GHOST_BELIEF = expand(GHOST_BELIEF, moves)
        GHOST_BELIEF = {c for c in GHOST_BELIEF if out_of_sight(c, me, state.vision)}
        if not GHOST_BELIEF:                     # inconsistent model: anywhere unseen
            GHOST_BELIEF = {c for c in CELLS if out_of_sight(c, me, state.vision)}
    PAC_LAST_TICK = state.tick


def pacman_move(state):
    """Return 'N', 'S', 'E', 'W' or 'STOP'."""
    prepare(state)
    update_ghost_belief(state)
    me = state.pacman
    HISTORY.append(me)
    while len(HISTORY) > LOOP_MEMORY:
        HISTORY.popleft()

    if state.ghost is not None:                        # the ghost is in sight
        return lookahead(state, LOOKAHEAD_DEPTH)

    if not state.food:
        return "STOP"

    # how soon the ghost could be at each cell (from every cell it could be in)
    gdist = multi_source_dist(GHOST_BELIEF) if GHOST_BELIEF else {}
    dme = DIST[me]

    def danger(cell):
        d = DANGER_WEIGHT * max(0, DANGER_RADIUS - gdist.get(cell, _INF))
        way_out = EXIT[cell]
        if way_out != cell:
            # going in and coming back out must beat the ghost to the way out
            back_out = dme.get(cell, _INF) + DIST[cell][way_out]
            if gdist.get(way_out, _INF) <= back_out + POCKET_MARGIN:
                d += POCKET_PENALTY
        return d

    # nearest dot, pushed away from places the ghost could reach first
    target = min(state.food, key=lambda f: (dme.get(f, _INF) + 2 * danger(f), f))

    def cost(a, b):
        return 1 + danger(b)

    def heuristic(cell):
        return DIST[cell].get(target, _INF)           # exact maze distance: admissible (cost >= 1)

    path = astar(me, target, maze_neighbors(state), cost, heuristic)
    if path is None or len(path) < 2:
        return "STOP"
    return first_step(path)


def update_pac_belief(state):
    """The ghost's model of where Pac-Man could be, read from the food it eats."""
    global PAC_BELIEF, PREV_FOOD, GHOST_LAST_TICK
    me = state.ghost
    food = state.food
    steps = state.tick - GHOST_LAST_TICK if GHOST_LAST_TICK is not None else 1
    if state.pacman is not None:
        PAC_BELIEF = {state.pacman}
    else:
        eaten = (PREV_FOOD - food) if PREV_FOOD is not None else set()
        if eaten:
            # Pac-Man was on one of these cells at most steps-1 moves ago
            belief = expand(eaten, max(steps - 1, 0))
        else:
            if PAC_BELIEF is None:
                if state.pacman_last_seen is not None:
                    PAC_BELIEF = {state.pacman_last_seen[0]}
                else:                            # the Pac-Man start cell has no food
                    PAC_BELIEF = {c for c in CELLS if c not in food and c != me}
            belief = expand(PAC_BELIEF, steps)
        belief = {c for c in belief if c not in food and out_of_sight(c, me, state.vision)}
        if not belief:
            belief = {c for c in CELLS if c not in food and out_of_sight(c, me, state.vision)}
        PAC_BELIEF = belief
    PREV_FOOD = food
    GHOST_LAST_TICK = state.tick


def ghost_move(state):
    """Return 'N', 'S', 'E' or 'W' (the ghost must move)."""
    prepare(state)
    update_pac_belief(state)
    me = state.ghost
    legal = state.legal_moves(me)
    dme = DIST[me]

    if (state.pacman is not None and GHOST_LOOKAHEAD
            and dist(me, state.pacman) <= GHOST_LOOK_RANGE):   # close: think ahead, corner it
        move = ghost_lookahead(state, GHOST_DEPTH)
        if move in legal:
            return move

    if state.pacman is not None:                       # Pac-Man is in sight: chase
        target = state.pacman
    elif PAC_BELIEF:                                   # nearest cell where it could be
        target = min(PAC_BELIEF, key=lambda c: (dme.get(c, _INF), c))
    elif state.food:
        target = min(state.food, key=lambda f: (dme.get(f, _INF), f))
    else:
        target = me

    if target == me:
        return sorted(legal)[0]

    def cost(a, b):
        return 1

    def heuristic(cell):
        return DIST[cell].get(target, _INF)

    path = astar(me, target, maze_neighbors(state), cost, heuristic)
    if path is None or len(path) < 2:
        return sorted(legal)[0]
    return first_step(path)
