#!/usr/bin/env python3
"""arena.py — the Pac-Man League arena: play live (any agent, or YOU, on either side) and
watch replays, in your browser.

  python arena.py                      # opens http://localhost:8000

Play: Pac-Men are listed on the left, ghosts on the right — every agent_*.py in this
folder (shown by surname), the house agents, and "you". Pick one on each side and a board,
press Start. The game runs in real time (default 120 ms per tick): hold an arrow key to
move the side you play, release it to stop; with two humans the arrows take Pac-Man and
W A S D the ghost; P pauses. The rules are the league rules (the ghost sits out every 4th
tick, vision 6, 100 ms per agent move) — except that a game with a human player has no tick
limit: it ends when Pac-Man is caught or the food is gone. Fog shows the board as one side sees
it. Every game can be downloaded as a replay.

Replay: open replay files, or browse a replays folder; pick the Pac-Man owner on the left,
the ghost owner on the right, the board on top, and scrub through the game.

Instructor: run from the kit folder inside the Assignment folder and the arena finds
../Submission (students' files) by itself. The hidden boards and the league replays are
never loaded automatically — on league day pass them explicitly:
  python arena.py --boards ../instructor/boards_hidden --replays ../instructor/league_out/replays
"""
import argparse
import glob
import json
import os
import random
import socket
import string
from collections import deque
import sys
import threading
import time
import traceback
try:
    import webbrowser
except ImportError:      # inside a browser (Pyodide) there is no webbrowser module
    webbrowser = None
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from pacman_engine import Board, Game, load_agent  # noqa: E402
from sandbox import SandBoard, SandGame, sprinkle  # noqa: E402 - arena-only Sandbox mode

HOUSE = {"baseline_pacman": "pacman", "baseline_ghost": "ghost", "random_ghost": "ghost"}


def label_of(name):
    return name[len("agent_"):] if name.startswith("agent_") else name


# ------------------------------------------------------------------ board variety (arena only)
# The league plays its own hidden boards on the official engine; these variants exist only
# so that games in the arena are not all the same. pacman_engine.py is not touched: a
# variant is just another board text, with P and G where the game should start.

VARIANTS = ("none", "mirror", "flip", "rotate")
MAX_BOARD_TEXT = 5000


def variant_text(text, variant):
    lines = text.split("\n")
    if variant in ("mirror", "rotate"):
        lines = [ln[::-1] for ln in lines]
    if variant in ("flip", "rotate"):
        lines = lines[::-1]
    return "\n".join(lines)


def random_maze(rng, rows=15, cols=21, loops=0.28):
    """A new maze the size of the league boards: a random spanning tree on the odd cells,
    then some extra openings so that it has loops (a maze with no loops is a trap)."""
    g = [["#"] * cols for _ in range(rows)]
    start = (1, 1)
    g[1][1] = "."
    stack = [start]
    while stack:
        r, c = stack[-1]
        nxt = [(r + dr, c + dc, r + dr // 2, c + dc // 2) for dr, dc in ((2, 0), (-2, 0), (0, 2), (0, -2))
               if 1 <= r + dr < rows - 1 and 1 <= c + dc < cols - 1 and g[r + dr][c + dc] == "#"]
        if not nxt:
            stack.pop()
            continue
        nr, nc, wr, wc = rng.choice(nxt)
        g[wr][wc] = "."
        g[nr][nc] = "."
        stack.append((nr, nc))
    for r in range(1, rows - 1):
        for c in range(1, cols - 1):
            if g[r][c] == "#" and rng.random() < loops:
                if (g[r - 1][c] == "." and g[r + 1][c] == ".") or (g[r][c - 1] == "." and g[r][c + 1] == "."):
                    g[r][c] = "."
    g[1][1] = "P"
    g[rows - 2][cols - 2] = "G"
    return "\n".join("".join(row) for row in g)


def random_start_text(text, rng, min_dist=14):
    """Move P and G to random floor cells, far enough apart (and out of each other's sight)."""
    g = [list(ln) for ln in text.split("\n")]
    floor = [(r, c) for r, row in enumerate(g) for c, ch in enumerate(row) if ch in ".PG "]
    for r, c in floor:
        if g[r][c] in "PG":
            g[r][c] = "."
    floor_set = set(floor)
    p = rng.choice(floor)
    dist = {p: 0}
    q = deque([p])
    while q:
        u = q.popleft()
        for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            v = (u[0] + dr, u[1] + dc)
            if v in floor_set and v not in dist:
                dist[v] = dist[u] + 1
                q.append(v)
    far = [c for c in dist if dist[c] >= min_dist and abs(c[0] - p[0]) + abs(c[1] - p[1]) > 6]
    gh = rng.choice(far) if far else max(dist, key=lambda c: (dist[c], c))
    g[p[0]][p[1]] = "P"
    g[gh[0]][gh[1]] = "G"
    return "\n".join("".join(row) for row in g)


def make_board(arena, name, variant="none", random_start=False, seed=None, sandbox=False):
    """The board the arena shows and plays: a practice board, a turned copy of one, or a new
    random maze; optionally with random start cells."""
    seed = seed if seed is not None else random.randrange(1, 10 ** 6)
    rng = random.Random(seed)
    if name == "random":
        text, label = random_maze(rng), f"random-{seed}"
    else:
        boards = arena.boards()
        if name not in boards:
            raise ValueError(f"unknown board {name}")
        text, label = Board.load(boards[name]).text, name
        if variant in VARIANTS and variant != "none":
            text, label = variant_text(text, variant), f"{name}-{variant}"
    if random_start:
        text, label = random_start_text(text, rng), f"{label}-start{seed}"
    if sandbox:                                     # portals, mud, boosters and power dots on top
        return SandBoard(sprinkle(text, rng), f"{label}-sandbox")
    return Board(text, label)


# ------------------------------------------------------------------ what the agents think (arena only)
# The arena only reads what an agent already computes: the path its own astar returned on
# this move, and its belief sets if it keeps them. Pac-Man's per-move scores are worked out
# here with the agent's own evaluate, by the same minimax/expectimax it uses. Nothing here
# changes how an agent plays.

PAC_ORDER = ("N", "S", "E", "W", "STOP")
THINK_CELLS = 400


def watch_astar(mod, rec):
    real = getattr(mod, "astar", None)
    if not callable(real):
        return
    def astar(*a, **k):
        path = real(*a, **k)
        rec["path"] = path
        return path
    mod.astar = astar


def set_model(mod, model):
    if mod is not None and model in ("minimax", "expectimax") and hasattr(mod, "OPPONENT_MODEL"):
        mod.OPPONENT_MODEL = model


def think_scores(mod, st, depth, model, budget=0.06):
    """Value of each of Pac-Man's moves, scored with the agent's own evaluate."""
    ev = getattr(mod, "evaluate", None)
    if not callable(ev):
        return None
    t_end = time.perf_counter() + budget

    class Late(Exception):
        pass

    def pac_moves(x):
        legal = x.legal_moves(x.pacman)
        return [m for m in PAC_ORDER if m == "STOP" or m in legal]

    def replies(x):
        return sorted(x.legal_moves(x.ghost)) if x.ghost_can_move else [None]

    def value(x, d, a, b):
        if time.perf_counter() > t_end:
            raise Late
        if x.done or d == 0:
            return ev(x, x.pacman, x.ghost, x.food)
        best = -float("inf")
        for m in pac_moves(x):
            v = reply(x, m, d, a, b)
            best = max(best, v)
            a = max(a, best)
            if model == "minimax" and a >= b:
                break
        return best

    def reply(x, m, d, a, b):
        rs = replies(x)
        if model == "minimax":
            worst = float("inf")
            for g in rs:
                v = value(x.next(m, g), d - 1, a, b)
                worst = min(worst, v)
                b = min(b, worst)
                if a >= b:
                    break
            return worst
        return sum(value(x.next(m, g), d - 1, -float("inf"), float("inf")) for g in rs) / len(rs)

    out = {}
    try:
        for d in range(1, depth + 1):
            out = {m: round(reply(st, m, d, -float("inf"), float("inf")), 1) for m in pac_moves(st)}
    except Late:
        pass
    except Exception:  # noqa: BLE001 - an agent's evaluate may fail; then show nothing
        return None
    return out or None


def cells_of(x):
    try:
        return sorted([list(c) for c in x][:THINK_CELLS]) if x else []
    except Exception:  # noqa: BLE001
        return []


# ------------------------------------------------------------------ tournaments (arena only)

class Tournament:
    def __init__(self, tid, count):
        self.id, self.count = tid, count
        self.results, self.replays = [], []
        self.done, self.error, self.stop = False, None, False


def tournament_summary(results):
    n = len(results)
    if not n:
        return {}
    def share(o):
        return round(100.0 * sum(1 for r in results if r["outcome"] == o) / n, 1)
    return {"games": n,
            "pacman_score": round(sum(r["pacman_score"] for r in results) / n, 3),
            "ghost_score": round(sum(r["ghost_score"] for r in results) / n, 3),
            "eaten": round(100.0 * sum(r["eaten"] / r["total"] for r in results) / n, 1),
            "caught": share("caught"), "cleared": share("cleared"), "timeout": share("timeout"),
            "ticks": round(sum(r["ticks"] for r in results) / n, 1),
            "faults": sum(r["faults"]["pacman"] + r["faults"]["ghost"] for r in results)}


def tournament_setup(arena, t, pac_name, ghost_name, boards_mode, random_start, model, sandbox=False):
    base = sorted(arena.boards())
    t.params = {"pac": pac_name, "gho": ghost_name, "mode": boards_mode, "rstart": random_start, "model": model,
                "sandbox": sandbox, "base": base, "combos": [(b, v) for b in base for v in VARIANTS],
                "seed0": random.randrange(1, 10 ** 6)}


def tournament_step(arena, t):
    """Play the next game of a tournament (one game per call)."""
    P, i = t.params, len(t.results)
    if t.stop or i >= t.count:
        t.done = True
        return
    try:
        agents = arena.agents()
        seed = P["seed0"] + i
        if P["mode"] == "random" or not P["base"]:
            board = make_board(arena, "random", "none", P["rstart"], seed, P["sandbox"])
        elif P["mode"] == "variants":
            b, v = P["combos"][i % len(P["combos"])]
            board = make_board(arena, b, v, P["rstart"], seed, P["sandbox"])
        else:
            board = make_board(arena, P["base"][i % len(P["base"])], "none", P["rstart"], seed, P["sandbox"])
        pac = load_agent(agents[P["pac"]]["path"])
        gho = load_agent(agents[P["gho"]]["path"])
        set_model(pac, P["model"])
        game = (SandGame if P["sandbox"] else Game)(board, pac, gho, labels={"pacman": label_of(P["pac"]), "ghost": label_of(P["gho"])},
                                                     meta={"arena": True, "tournament": t.id})
        game.run()
        r = game.result()
        t.results.append({"i": i, "board": r["board"], "outcome": r["outcome"], "pacman_score": r["pacman_score"],
                          "ghost_score": r["ghost_score"], "eaten": r["eaten"], "total": r["total"],
                          "ticks": r["ticks"], "faults": r["faults"]})
        t.replays.append(game.replay())
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        t.error = str(e)
        t.done = True
    if len(t.results) >= t.count:
        t.done = True


def run_tournament(arena, t):
    while not t.done:
        tournament_step(arena, t)


# ------------------------------------------------------------------ lobbies (play on several devices)
# Start the arena with --lan so that phones and laptops on the same network can open it.
# A lobby is a room with a short code. Its host chooses who plays which side (a person in
# the lobby or an agent), the board and the rules, and starts the game. The server plays the
# game in real time; each player sends the direction they hold and reads the position back.

LOBBY_IDLE = 20.0            # seconds without a sign of life before a player is dropped
TICK_CHOICES = (80, 120, 180, 250)


def short_id(n=8):
    return "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(n))


class Lobby:
    def __init__(self, code, host_id, host_name):
        self.code, self.host = code, host_id
        self.players = {host_id: {"name": host_name, "seen": time.time()}}
        self.settings = {"pacman": "p:" + host_id, "ghost": "a:baseline_ghost", "board": "practice1",
                         "variant": "none", "start": "fixed", "rules": "normal", "tick_ms": 120,
                         "board_text": None}
        self.inputs = {"pacman": None, "ghost": None}
        self.game, self.game_id, self.board_seq = None, None, 0
        self.running, self.thread, self.lock = False, None, threading.Lock()
        self.sync, self.next_at = False, 0.0     # sync: no threads (Python in a browser)
        self.roles = {}

    def touch(self, pid):
        if pid in self.players:
            self.players[pid]["seen"] = time.time()

    def prune(self):
        now = time.time()
        for pid in [p for p, v in self.players.items() if now - v["seen"] > LOBBY_IDLE]:
            self.drop(pid)

    def drop(self, pid):
        self.players.pop(pid, None)
        if pid == self.host and self.players:
            self.host = next(iter(self.players))           # the next player becomes the host
        for side in ("pacman", "ghost"):
            if self.settings[side] == "p:" + pid:
                self.settings[side] = "a:baseline_ghost" if side == "ghost" else "a:baseline_pacman"


def human_turn(game, side, move):
    """One turn for a person: an illegal or missing direction means Pac-Man stops and the
    ghost stays (the arena's rule for people; agents must always make a legal move)."""
    legal = game.core.legal_moves(getattr(game.core, side))
    if side == "pacman":
        return game.turn(move if move in legal else "STOP")
    if move in legal:
        return game.turn(move)
    event = {"tick": game.core.tick, "who": "ghost", "from": list(game.core.ghost), "move": "STAY",
             "ms": 0.0, "fault": None, "skipped": False, "ate": False}
    game.core.apply(None)
    event["to"] = list(game.core.ghost)
    event["outcome"] = game.core.outcome
    game.turns.append(event)
    return event


def lobby_tick(arena, lob):
    """One tick of the lobby's game: Pac-Man's turn, then the ghost's."""
    game = lob.game
    for _ in range(2):
        if game.done:
            break
        with arena.lock:
            side = game.turn_side
            if game.needs_human_move():
                human_turn(game, side, lob.inputs.get(side))
            else:
                game.turn()


def lobby_advance(arena, lob):
    """Without threads (Python in a browser) the game moves on whenever someone asks for the
    lobby's state: as many ticks as the clock says are due, at most a few at a time."""
    if not (lob.sync and lob.running and lob.game is not None):
        return
    step = lob.settings["tick_ms"] / 1000.0
    now = time.perf_counter()
    n = 0
    while lob.running and not lob.game.done and now >= lob.next_at and n < 3:
        lobby_tick(arena, lob)
        lob.next_at += step
        n += 1
    if now > lob.next_at + step:
        lob.next_at = now + step            # fell far behind: do not race to catch up
    if lob.game.done:
        lob.running = False


def lobby_loop(arena, lob):
    """Play the lobby's game in real time until it ends or the host stops it."""
    game = lob.game
    try:
        while lob.running and not game.done:
            t0 = time.perf_counter()
            lobby_tick(arena, lob)
            time.sleep(max(0.0, lob.settings["tick_ms"] / 1000.0 - (time.perf_counter() - t0)))
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    finally:
        lob.running = False


def lobby_start(arena, lob):
    st = lob.settings
    if lob.running:
        return
    agents = arena.agents()
    mods, labels = {}, {}
    for side in ("pacman", "ghost"):
        who = st[side]
        if who.startswith("p:") and who[2:] in lob.players:
            mods[side], labels[side] = None, lob.players[who[2:]]["name"]
            lob.roles[side] = who[2:]
        else:
            name = who[2:] if who.startswith("a:") else ("baseline_ghost" if side == "ghost" else "baseline_pacman")
            if name not in agents:
                name = "baseline_ghost" if side == "ghost" else "baseline_pacman"
            mods[side], labels[side] = load_agent(agents[name]["path"]), label_of(name)
            lob.roles[side] = None
    sand = st["rules"] == "sandbox"
    if st["board"] == "custom" and st.get("board_text"):
        board = (SandBoard if sand else Board)(st["board_text"][:MAX_BOARD_TEXT], "custom")
    else:
        board = make_board(arena, st["board"], st["variant"], st["start"] == "random", sandbox=sand)
    human = mods["pacman"] is None or mods["ghost"] is None
    game = (SandGame if isinstance(board, SandBoard) else Game)(
        board, mods["pacman"], mods["ghost"], labels=labels, meta={"arena": True, "lobby": lob.code},
        max_ticks=10 ** 9 if human else None)
    with arena.lock:
        gid = str(arena.next_id)
        arena.next_id += 1
        arena.games[gid] = game
    lob.game, lob.game_id = game, gid
    lob.board_seq += 1
    lob.inputs = {"pacman": None, "ghost": None}
    lob.running = True
    try:
        lob.thread = threading.Thread(target=lobby_loop, args=(arena, lob), daemon=True)
        lob.thread.start()
        lob.sync = False
    except RuntimeError:                    # no threads here: lobby_state plays the ticks
        lob.thread, lob.sync, lob.next_at = None, True, time.perf_counter()


def lobby_state(arena, lob, pid, board_seq, since):
    lob.touch(pid)
    lob.prune()
    lobby_advance(arena, lob)
    out = {"code": lob.code, "host": lob.host, "me": pid, "in": pid in lob.players,
           "players": [{"id": k, "name": v["name"]} for k, v in lob.players.items()],
           "settings": {k: v for k, v in lob.settings.items() if k != "board_text"},
           "custom": bool(lob.settings.get("board_text")), "running": lob.running,
           "roles": dict(lob.roles), "board_seq": lob.board_seq, "game_id": lob.game_id}
    g = lob.game
    if g is not None:
        with arena.lock:
            out["view"] = g.view()
            out["labels"] = g.labels
            out["events"] = g.turns[since:] if since <= len(g.turns) else []
            out["events_total"] = len(g.turns)
            out["result"] = g.result() if g.done else None
            if board_seq != lob.board_seq:
                out["board"] = board_json(g.board)
    return out


def lan_address():
    """This computer's address on the local network (no traffic is sent)."""
    try:
        sk = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sk.connect(("10.255.255.255", 1))
        ip = sk.getsockname()[0]
        sk.close()
        return ip
    except OSError:
        return None


class Arena:
    def __init__(self, agent_dirs, board_dirs, replay_dirs):
        self.agent_dirs = agent_dirs
        self.board_dirs = board_dirs
        self.replay_dirs = replay_dirs
        self.games = {}
        self.think = {}
        self.tournaments = {}
        self.lobbies = {}
        self.lan_url = None
        self.lock = threading.Lock()
        self.next_id = 1

    # -- catalogue
    def agents(self):
        """name -> {path, label, side, kind}"""
        out = {}
        for d in self.agent_dirs:
            for p in sorted(glob.glob(os.path.join(d, "agent_*.py"))):
                name = os.path.splitext(os.path.basename(p))[0]
                if name == "agent_template" or name in out:
                    continue
                out[name] = {"path": p, "label": label_of(name), "side": "both", "kind": "student"}
        for h, side in HOUSE.items():
            p = os.path.join(HERE, h + ".py")
            if os.path.exists(p):
                out[h] = {"path": p, "label": h, "side": side, "kind": "house"}
        return out

    def boards(self):
        out = {}
        for d in self.board_dirs:
            for p in sorted(glob.glob(os.path.join(d, "*.txt"))):
                out.setdefault(os.path.splitext(os.path.basename(p))[0], p)
        return out

    def replays(self):
        items = []
        for d in self.replay_dirs:
            idx = os.path.join(d, "index.json")
            if os.path.exists(idx):
                try:
                    for it in json.load(open(idx, encoding="utf-8")):
                        it = dict(it)
                        it["path"] = os.path.join(d, it["file"])
                        items.append(it)
                    continue
                except Exception:  # noqa: BLE001
                    pass
            for p in sorted(glob.glob(os.path.join(d, "*.json"))):
                try:
                    with open(p, encoding="utf-8") as f:
                        head = json.load(f)
                    m, r = head.get("meta", {}), head.get("result", {})
                    items.append({"file": os.path.basename(p), "path": p, "pacman": m.get("pacman"),
                                  "ghost": m.get("ghost"), "board": m.get("board"), "outcome": r.get("outcome"),
                                  "pacman_score": r.get("pacman_score"), "ghost_score": r.get("ghost_score")})
                except Exception:  # noqa: BLE001
                    continue
        return items

    # -- games
    def new_game(self, pac_name, ghost_name, board_name, time_limit=0.1, board_text=None, board_label=None, model=None, sandbox=False):
        agents, boards = self.agents(), self.boards()
        if board_text:
            if len(board_text) > MAX_BOARD_TEXT:
                raise ValueError("board too large")
            board = (SandBoard if sandbox else Board)(board_text, str(board_label or "custom")[:60])
        else:
            if board_name not in boards:
                raise ValueError(f"unknown board {board_name}")
            board = Board.load(boards[board_name])
        pac = None if pac_name == "human" else load_agent(agents[pac_name]["path"])
        gho = None if ghost_name == "human" else load_agent(agents[ghost_name]["path"])
        set_model(pac, model)
        rec = {"pacman": {"path": None}, "ghost": {"path": None}}
        for side, mod in (("pacman", pac), ("ghost", gho)):
            if mod is not None:
                watch_astar(mod, rec[side])
        labels = {"pacman": "you" if pac_name == "human" else label_of(pac_name),
                  "ghost": "you" if ghost_name == "human" else label_of(ghost_name)}
        human = pac is None or gho is None
        # with a human playing there is no tick limit: the game ends by capture or when the food is gone
        game = (SandGame if isinstance(board, SandBoard) else Game)(board, pac, gho, time_limit=time_limit, labels=labels, meta={"arena": True},
                    max_ticks=10 ** 9 if human else None)
        with self.lock:
            gid = str(self.next_id)
            self.next_id += 1
            self.games[gid] = game
            self.think[gid] = {"rec": rec, "mods": {"pacman": pac, "ghost": gho}}
        return gid, game

    def payload(self, game, event=None):
        return {"view": game.view(), "event": event, "done": game.done,
                "needs": game.turn_side if game.needs_human_move() else None,
                "result": game.result() if game.done else None,
                "result_line": game.result_line() if game.done else None}


def board_json(board):
    out = {"name": board.name, "rows": board.rows, "cols": board.cols, "text": getattr(board, "sand_text", board.text),
            "walls": sorted(list(x) for x in board.walls if 0 <= x[0] < board.rows and 0 <= x[1] < board.cols),
            "food": sorted(list(x) for x in board.food),
            "pacman": list(board.pacman_start), "ghost": list(board.ghost_start)}
    if isinstance(board, SandBoard):
        out["sand"] = board.sand_json()
    return out


def lobby_post(arena, action, body):
    name = str(body.get("name") or "player").strip()[:20] or "player"
    if action == "create":
        code = "".join(random.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(4))
        while code in arena.lobbies:
            code = "".join(random.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(4))
        pid = short_id()
        arena.lobbies[code] = Lobby(code, pid, name)
        return {"code": code, "player": pid}
    lob = arena.lobbies.get(str(body.get("code", "")).upper())
    if lob is None:
        return {"error": "no such lobby"}
    pid = str(body.get("player", ""))
    if action == "join":
        pid = short_id()
        lob.players[pid] = {"name": name, "seen": time.time()}
        return {"code": lob.code, "player": pid}
    if pid not in lob.players:
        return {"error": "not in this lobby"}
    lob.touch(pid)
    if action == "leave":
        lob.drop(pid)
        if not lob.players:
            lob.running = False
            arena.lobbies.pop(lob.code, None)
        return {"ok": True}
    if action == "input":
        d = body.get("dir")
        for side, who in lob.roles.items():
            if who == pid:
                lob.inputs[side] = d if d in ("N", "S", "E", "W") else None
        return {"ok": True}
    if pid != lob.host:
        return {"error": "only the host can do that"}
    if action == "settings":
        new = body.get("settings") or {}
        st = lob.settings
        for side in ("pacman", "ghost"):
            v = str(new.get(side, st[side]))
            if (v.startswith("p:") and v[2:] in lob.players) or (v.startswith("a:") and v[2:] in arena.agents()):
                st[side] = v
        if new.get("board") in list(arena.boards()) + ["random", "custom"]:
            st["board"] = new["board"]
        if new.get("variant") in VARIANTS:
            st["variant"] = new["variant"]
        if new.get("start") in ("fixed", "random"):
            st["start"] = new["start"]
        if new.get("rules") in ("normal", "sandbox"):
            st["rules"] = new["rules"]
        if new.get("tick_ms") in TICK_CHOICES:
            st["tick_ms"] = new["tick_ms"]
        if "board_text" in new and (new["board_text"] is None or isinstance(new["board_text"], str)):
            st["board_text"] = new["board_text"][:MAX_BOARD_TEXT] if new["board_text"] else None
        return {"ok": True}
    if action == "start":
        lob.running = False
        if lob.thread is not None:
            lob.thread.join(timeout=1.0)
        try:
            lobby_start(arena, lob)
        except Exception as e:  # noqa: BLE001
            return {"error": str(e)}
        return {"ok": True}
    if action == "stop":
        lob.running = False
        return {"ok": True}
    return {"error": "unknown action"}


def make_handler(arena: Arena):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text") else ""))
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            try:
                if u.path in ("/", "/arena.html", "/index.html"):
                    with open(os.path.join(HERE, "arena.html"), "rb") as f:
                        return self._send(200, f.read(), "text/html")
                if u.path == "/api/list":
                    ag = arena.agents()
                    return self._send(200, {"agents": [{"name": n, "label": v["label"], "side": v["side"], "kind": v["kind"]}
                                                       for n, v in sorted(ag.items(), key=lambda kv: (kv[1]["kind"] != "student", kv[1]["label"]))],
                                            "boards": sorted(arena.boards()), "server": True, "lan": arena.lan_url})
                if u.path == "/api/board":
                    name = q.get("name", [""])[0]
                    variant = q.get("variant", ["none"])[0]
                    rstart = q.get("random_start", ["0"])[0] == "1"
                    if name != "random" and name not in arena.boards():
                        return self._send(404, {"error": "no such board"})
                    sand = q.get("sandbox", ["0"])[0] == "1"
                    return self._send(200, board_json(make_board(arena, name, variant, rstart, sandbox=sand)))
                if u.path == "/api/lobby/state":
                    lob = arena.lobbies.get(q.get("code", [""])[0].upper())
                    if lob is None:
                        return self._send(200, {"error": "no such lobby", "gone": True})
                    return self._send(200, lobby_state(arena, lob, q.get("player", [""])[0],
                                                       int(q.get("board_seq", ["-1"])[0]), int(q.get("since", ["0"])[0])))
                if u.path == "/api/lobby/list":
                    for code in [c for c, l in arena.lobbies.items() if (l.prune() or True) and not l.players]:
                        arena.lobbies.pop(code, None)
                    return self._send(200, [{"code": c, "host": l.players.get(l.host, {}).get("name", ""),
                                             "players": len(l.players), "running": l.running}
                                            for c, l in sorted(arena.lobbies.items())])
                if u.path == "/api/tournament":
                    t = arena.tournaments.get(q.get("id", [""])[0])
                    if t is None:
                        return self._send(404, {"error": "no such tournament"})
                    if getattr(t, "sync", False) and not t.done:
                        tournament_step(arena, t)
                    res = list(t.results)
                    return self._send(200, {"id": t.id, "count": t.count, "done": t.done, "error": t.error,
                                            "results": res, "summary": tournament_summary(res)})
                if u.path == "/api/tournament/replay":
                    t = arena.tournaments.get(q.get("id", [""])[0])
                    i = int(q.get("i", ["-1"])[0])
                    if t is None or not (0 <= i < len(t.replays)):
                        return self._send(404, {"error": "no such game"})
                    return self._send(200, t.replays[i])
                if u.path == "/api/replays":
                    return self._send(200, [{k: v for k, v in it.items() if k != "path"} for it in arena.replays()])
                if u.path == "/api/replayfile":
                    name = q.get("file", [""])[0]
                    for it in arena.replays():
                        if it["file"] == name:
                            with open(it["path"], "rb") as f:
                                return self._send(200, f.read())
                    return self._send(404, {"error": "no such replay"})
                if u.path == "/api/replay":
                    game = arena.games.get(q.get("id", [""])[0])
                    if game is None:
                        return self._send(404, {"error": "no such game"})
                    return self._send(200, game.replay())
                return self._send(404, {"error": "not found"})
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                return self._send(500, {"error": str(e)})

        def do_POST(self):
            u = urlparse(self.path)
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            try:
                if u.path == "/api/new":
                    gid, game = arena.new_game(body.get("pacman", "human"), body.get("ghost", "human"),
                                               body.get("board"), float(body.get("time_limit", 0.1)),
                                               body.get("board_text"), body.get("board_label"), body.get("model"),
                                               bool(body.get("sandbox")))
                    out = arena.payload(game)
                    out.update({"id": gid, "board": board_json(game.board), "labels": game.labels,
                                "rules": game.replay()["rules"]})
                    return self._send(200, out)
                if u.path == "/api/tournament":
                    ag = arena.agents()
                    pac, gho = body.get("pacman"), body.get("ghost")
                    if pac not in ag or gho not in ag:
                        return self._send(200, {"error": "pick an agent on both sides (not you)"})
                    count = max(1, min(200, int(body.get("count", 10))))
                    with arena.lock:
                        tid = str(arena.next_id)
                        arena.next_id += 1
                        t = Tournament(tid, count)
                        arena.tournaments[tid] = t
                    tournament_setup(arena, t, pac, gho, body.get("boards", "random"),
                                     bool(body.get("random_start")), body.get("model"), bool(body.get("sandbox")))
                    try:
                        threading.Thread(target=run_tournament, args=(arena, t), daemon=True).start()
                    except RuntimeError:          # no threads (the arena running inside a browser):
                        t.sync = True             # each status request plays the next game
                    return self._send(200, {"id": tid, "count": count})
                if u.path.startswith("/api/lobby/"):
                    return self._send(200, lobby_post(arena, u.path[len("/api/lobby/"):], body))
                if u.path == "/api/tournament/stop":
                    t = arena.tournaments.get(str(body.get("id")))
                    if t is not None:
                        t.stop = True
                    return self._send(200, {"ok": True})
                if u.path == "/api/turn":
                    game = arena.games.get(str(body.get("id")))
                    if game is None:
                        return self._send(404, {"error": "no such game"})
                    with arena.lock:
                        if game.done:
                            return self._send(200, arena.payload(game))
                        move = body.get("move")
                        if game.needs_human_move():
                            if move is None:
                                return self._send(200, arena.payload(game))
                            side = game.turn_side
                            legal = game.core.legal_moves(getattr(game.core, side))
                            if side == "ghost" and move == "STOP":
                                # a human ghost holding no key stands still (agents must move; humans may rest)
                                event = {"tick": game.core.tick, "who": "ghost", "from": list(game.core.ghost),
                                         "move": "STAY", "ms": 0.0, "fault": None, "skipped": False, "ate": False}
                                game.core.apply(None)
                                event["to"] = list(game.core.ghost)
                                event["outcome"] = game.core.outcome
                                game.turns.append(event)
                                return self._send(200, arena.payload(game, event))
                            if not (move in legal or (move == "STOP" and side == "pacman")):
                                out = arena.payload(game)
                                out["error"] = "illegal move"
                                return self._send(200, out)
                            event = game.turn(move)
                        else:
                            side = game.turn_side
                            info = arena.think.get(str(body.get("id")))
                            want = body.get("think") and info is not None and info["mods"].get(side) is not None
                            pre = None
                            if want:
                                info["rec"][side]["path"] = None
                                if side == "pacman" and game.side_can_move():
                                    st = game.state_for("pacman")
                                    if st.ghost is not None:
                                        pre = st
                            event = game.turn()
                            if want:
                                mod = info["mods"][side]
                                think = {"side": side, "path": [list(c) for c in (info["rec"][side]["path"] or [])][:THINK_CELLS],
                                         "belief": cells_of(getattr(mod, "GHOST_BELIEF" if side == "pacman" else "PAC_BELIEF", None))}
                                if pre is not None:
                                    model = getattr(mod, "OPPONENT_MODEL", "minimax")
                                    depth = min(3, int(getattr(mod, "LOOKAHEAD_DEPTH", 2) or 2))
                                    think["scores"] = think_scores(mod, pre, depth, model)
                                    think["model"] = model
                                    think["from"] = list(pre.pacman)
                                out = arena.payload(game, event)
                                out["think"] = think
                                return self._send(200, out)
                    return self._send(200, arena.payload(game, event))
                return self._send(404, {"error": "not found"})
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                return self._send(500, {"error": str(e)})
    return Handler


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--agents", action="append", default=[], help="extra folder with agent files (repeatable)")
    ap.add_argument("--boards", action="append", default=[], help="extra folder with boards (repeatable)")
    ap.add_argument("--replays", action="append", default=[], help="folder with replay JSON files (repeatable)")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--lan", action="store_true",
                    help="let other devices on your local network open the arena (for lobbies)")
    args = ap.parse_args(argv)
    up = os.path.normpath(os.path.join(HERE, ".."))
    auto_agents = [p for p in (os.path.join(up, "Submission"), os.path.join(up, "submission")) if os.path.isdir(p)]
    arena = Arena(agent_dirs=[HERE, os.getcwd()] + auto_agents + args.agents,
                  board_dirs=[os.path.join(HERE, "boards"), os.path.join(os.getcwd(), "boards")] + args.boards,
                  replay_dirs=args.replays + [os.path.join(os.getcwd(), "replays")])
    port = args.port
    for _ in range(20):
        try:
            httpd = ThreadingHTTPServer(("0.0.0.0" if args.lan else "127.0.0.1", port), make_handler(arena))
            break
        except OSError:
            port += 1
    else:
        print("no free port"); return 1
    url = f"http://127.0.0.1:{port}/"
    print(f"PACCORE at {url}  (Ctrl+C to stop)")
    if args.lan:
        ip = lan_address()
        arena.lan_url = f"http://{ip}:{port}/" if ip else None
        print(f"on your network: {arena.lan_url or 'address not found'}  - other devices open this, then the Lobby tab")
        print("(if Windows asks, allow Python on private networks)")
    ag = arena.agents()
    print("agents:", ", ".join(v["label"] for v in ag.values()) or "none found")
    print("boards:", ", ".join(sorted(arena.boards())) or "none found")
    if auto_agents:
        print("students' folder:", auto_agents[0])
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")
    return 0


if __name__ == "__main__":
    sys.exit(main())
