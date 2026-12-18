"""
sandbox.py — extra rules for the arena's Sandbox mode. NOT part of the league.

The league plays with pacman_engine.py exactly as it is, and this file does not change it:
the sandbox only builds on top of it (subclasses of Core and Game), so a sandbox game is
played by the same agents through the same State API — state.legal_moves() and
state.next() simply follow the extra rules. A move always goes to a neighbouring cell, as
in the normal game (agents turn a path into a move from the difference of two cells); a
portal or a booster then carries the player further after the step.

Extra symbols in a sandbox board text (everything else as in normal boards):
  1 2 3      portals: two cells with the same digit form a pair; whoever steps into one is
             carried to the other
  ^ v < >    one-way cells: you may step into such a cell, and out of it, only in the
             direction of the arrow
  ~          mud: whoever steps in loses their next move
  +          booster: whoever steps in slides one more cell the same way, if it is open
  o          power dot: after eating one, Pac-Man is safe for POWER_TICKS ticks; a ghost that
             meets him then is sent back to its start
"""
from __future__ import annotations

import random

from pacman_engine import MAX_TICKS, MOVES, Board, Core, Game, agent_label

POWER_TICKS = 25
PORTALS = "123"
ARROWS = {"^": "N", "v": "S", "<": "W", ">": "E"}
SPECIAL = set(PORTALS) | set(ARROWS) | {"~", "+", "o"}


class SandBoard(Board):
    """A board with sandbox cells. The engine's Board reads the plain part; the extras are
    kept beside it."""

    def __init__(self, text: str, name: str = "sandbox"):
        lines = [ln.rstrip("\n") for ln in text.strip("\n").splitlines() if ln.strip() != ""]
        portals, oneway, mud, boost, power = {}, {}, set(), set(), set()
        plain = []
        for r, ln in enumerate(lines):
            row = []
            for c, ch in enumerate(ln):
                cell = (r, c)
                if ch in PORTALS:
                    portals.setdefault(ch, []).append(cell)
                    row.append(" ")
                elif ch in ARROWS:
                    oneway[cell] = ARROWS[ch]
                    row.append(".")
                elif ch == "~":
                    mud.add(cell)
                    row.append(".")
                elif ch == "+":
                    boost.add(cell)
                    row.append(" ")
                elif ch == "o":
                    power.add(cell)
                    row.append(" ")
                else:
                    row.append(ch)
            plain.append("".join(row))
        super().__init__("\n".join(plain), name)
        self.sand_text = "\n".join(lines)
        self.portal = {}
        for digit, cells in portals.items():
            if len(cells) != 2:
                raise ValueError(f"{name}: portal {digit} needs exactly two cells, found {len(cells)}")
            a, b = cells
            self.portal[a], self.portal[b] = b, a
        self.portal_digit = {cell: d for d, cells in portals.items() for cell in cells}
        self.oneway, self.mud, self.boost = oneway, frozenset(mud), frozenset(boost)
        self.power = frozenset(power)

    def sand_json(self):
        return {"portals": [[list(c), d] for c, d in sorted(self.portal_digit.items())],
                "oneway": [[list(c), m] for c, m in sorted(self.oneway.items())],
                "mud": sorted(list(c) for c in self.mud), "boost": sorted(list(c) for c in self.boost),
                "power": sorted(list(c) for c in self.power), "power_ticks": POWER_TICKS}


class SandCore(Core):
    """The engine's rules plus the sandbox cells."""

    __slots__ = ("power_left", "power_dots", "stuck", "ghost_reset")

    def __init__(self, board: SandBoard, max_ticks: int = MAX_TICKS):
        super().__init__(board, max_ticks)
        self.power_left = 0
        self.power_dots = board.power
        self.stuck = frozenset()          # sides that lose their next move (mud)
        self.ghost_reset = None           # set for one turn when a powered Pac-Man sends the ghost home

    def copy(self) -> "SandCore":
        c = SandCore.__new__(SandCore)
        for k in Core.__slots__ + SandCore.__slots__:
            setattr(c, k, getattr(self, k))
        return c

    def legal_moves(self, cell):
        """The engine's moves (no walls), minus those a one-way cell forbids."""
        out = {}
        b = self.board
        for m, nxt in super().legal_moves(cell).items():
            if b.oneway.get(cell, m) == m and b.oneway.get(nxt, m) == m:
                out[m] = nxt
        return out

    def _carry(self, side, move):
        """After a step: a booster slides the player one more cell, a portal carries it to
        its pair. Returns True if the player was moved."""
        if move in (None, "STOP"):
            return False
        b = self.board
        pos = start = getattr(self, side)
        if pos in b.boost:
            dr, dc = MOVES[move]
            nxt = (pos[0] + dr, pos[1] + dc)
            if nxt not in b.walls and b.oneway.get(pos, move) == move and b.oneway.get(nxt, move) == move:
                pos = nxt
        if pos in b.portal:
            pos = b.portal[pos]
        if pos == start:
            return False
        setattr(self, side, pos)
        if side == "pacman" and pos in self.food:
            self.food = self.food - {pos}
            self.eaten += 1
        saved, self.outcome = self.outcome, None
        if not self.caught:
            self._check_end_after_move()
        if self.outcome is None:
            self.outcome = saved
        return True

    def _check_end_after_move(self):
        if self.pacman == self.ghost and self.power_left > 0:
            self.ghost = self.board.ghost_start              # the powered Pac-Man sends the ghost home
            self.ghost_reset = self.ghost
            if self.ghost == self.pacman:                     # standing on the ghost's start: no escape
                self.caught, self.outcome = True, "caught"
            elif not self.food:
                self.outcome = "cleared"
            return
        super()._check_end_after_move()

    def apply(self, move):
        if self.done:
            return
        self.ghost_reset = None
        side = self.turn
        if side in self.stuck and (side == "pacman" or self.ghost_can_move()):
            self.stuck = self.stuck - {side}
            move = None                                       # stuck in mud: this move is lost
        if side == "pacman":
            super().apply(move)
            if not self.done:
                self._carry("pacman", move)
            if self.pacman in self.power_dots:
                self.power_dots = self.power_dots - {self.pacman}
                self.power_left = POWER_TICKS
            if move not in (None, "STOP") and self.pacman in self.board.mud:
                self.stuck = self.stuck | {"pacman"}
        else:
            if move is not None and self.ghost_can_move() and move not in self.legal_moves(self.ghost):
                move = None        # in a simulated round the ghost may have been sent home meanwhile: it stays
            could = self.ghost_can_move() and move is not None
            super().apply(move)
            if could and not self.caught:
                self._carry("ghost", move)
            if could and self.ghost in self.board.mud:
                self.stuck = self.stuck | {"ghost"}
            if self.power_left > 0:
                self.power_left -= 1


class SandGame(Game):
    """A Game on a SandBoard. The same as the engine's Game, except that it plays by the
    sandbox rules and notes in each turn when the ghost was sent home."""

    def __init__(self, board: SandBoard, pacman_agent=None, ghost_agent=None,
                 time_limit: float = 0.100, labels=None, meta=None, max_ticks: int | None = None):
        self.board = board
        self.agents = {"pacman": pacman_agent, "ghost": ghost_agent}
        self.labels = labels or {"pacman": agent_label(pacman_agent), "ghost": agent_label(ghost_agent)}
        self.time_limit = time_limit
        self.core = SandCore(board, max_ticks or MAX_TICKS)
        self.last_seen = {}
        self.faults = {"pacman": 0, "ghost": 0}
        self.fault_log = {"pacman": [], "ghost": []}
        self.turns = []
        self.meta = dict(meta or {}, sandbox=True)
        for side, ag in self.agents.items():
            if ag is not None and hasattr(ag, "new_game"):
                try:
                    ag.new_game(self.state_for(side))
                except Exception:  # noqa: BLE001
                    pass

    def turn(self, move=None):
        event = super().turn(move)
        if isinstance(event, dict) and self.core.ghost_reset is not None:
            event["ghost_to"] = list(self.core.ghost_reset)
        if isinstance(event, dict):
            event["power"] = self.core.power_left
        return event

    def view(self):
        v = super().view()
        v["power"] = self.core.power_left
        v["power_dots"] = sorted(list(c) for c in self.core.power_dots)
        return v

    def replay(self):
        r = super().replay()
        r["board"]["text"] = self.board.sand_text
        r["board"]["sand"] = self.board.sand_json()
        return r


def sprinkle(text: str, rng: random.Random) -> str:
    """Add sandbox cells to a normal board: two portal pairs far apart, a few mud cells,
    boosters and two power dots, on floor cells away from both starts."""
    g = [list(ln) for ln in text.split("\n")]
    floor = [(r, c) for r, row in enumerate(g) for c, ch in enumerate(row) if ch in ". "]
    start = [(r, c) for r, row in enumerate(g) for c, ch in enumerate(row) if ch in "PG"]
    far = [cell for cell in floor if all(abs(cell[0] - s[0]) + abs(cell[1] - s[1]) > 3 for s in start)]
    rng.shuffle(far)
    used = set()

    def take(pred=lambda cell: True):
        for cell in far:
            if cell not in used and pred(cell) and all(abs(cell[0] - u[0]) + abs(cell[1] - u[1]) > 1 for u in used):
                used.add(cell)
                return cell
        return None

    for digit in "12":
        a = take()
        b = take(lambda cell, a=a: a is not None and abs(cell[0] - a[0]) + abs(cell[1] - a[1]) >= 12)
        if a and b:
            g[a[0]][a[1]] = g[b[0]][b[1]] = digit
        elif a:
            g[a[0]][a[1]] = "."
    for ch, n in (("~", 4), ("+", 3), ("o", 2)):
        for _ in range(n):
            cell = take()
            if cell:
                g[cell[0]][cell[1]] = ch
    return "\n".join("".join(row) for row in g)
